"""Run the application on Windows; Linux is used only to collect captures.

Downloads, replay copies, temporary files and logs stay inside the selected runtime directory.
The original capture is verified and is never opened by Prometheus for writing.
Only child processes recorded with their Windows creation identity can be stopped.
"""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VERSION = "3.5.0"
ARCHIVE = "prometheus-3.5.0.windows-amd64.zip"
ARCHIVE_SHA256 = "b3c2607d1e80a277735fd3cde86432eb1b6843897cb82fb04fbf4c7ffb1d1c36"
EXECUTABLE_SHA256 = "972d8b0085b18226c8438cd6c577dabc3311b6196114a561723d8148e92436a1"
RELEASE_URL = "https://github.com/prometheus/prometheus/releases/download/v" + VERSION + "/" + ARCHIVE
DEFAULT_CAPTURE = ROOT / "nl_lab/runtime/datasetfnl"
DEFAULT_RUNTIME = ROOT / "nl_lab/runtime/windows"
DEFAULT_MODEL = "qwen2.5:3b-instruct-q4_k_m"
APPLICATION_MODULE = "nl2promql_v4.web"
APPLICATION_VERSION_PREFIX = "4."


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def api(base, path, timeout=15):
    with urlopen(base.rstrip("/") + path, timeout=timeout) as response:
        return json.load(response)


def runtime_paths(runtime, capture=None):
    runtime = Path(runtime).expanduser().resolve()
    if capture is not None:
        capture = Path(capture).expanduser().resolve()
        if runtime == capture or runtime.is_relative_to(capture):
            raise ValueError("Runtime must be outside the original capture directory")
    for name in ("downloads", "temp", "logs", "replay"):
        (runtime / name).mkdir(parents=True, exist_ok=True)
    return runtime


def child_environment(runtime):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env.update(TEMP=str(runtime / "temp"), TMP=str(runtime / "temp"), TMPDIR=str(runtime / "temp"))
    env["OLLAMA_HOST"] = "127.0.0.1:11434"
    return env


def verify_capture(capture):
    from nl2promql.capture import load_capture
    capture = Path(capture).expanduser().resolve()
    registry, manifest = load_capture(capture)
    if manifest.get("capture_format", 1) < 2 or not manifest.get("one_hour_history_available"):
        raise ValueError("A complete format-2 capture with certified one-hour history is required")
    hashes = manifest.get("files_sha256", {})
    if not hashes or not any(name.startswith("snapshot/") for name in hashes):
        raise ValueError("Capture has no checksummed snapshot")
    for relative, expected in hashes.items():
        path = (capture / relative).resolve()
        if not path.is_relative_to(capture) or not path.is_file() or file_hash(path) != expected:
            raise ValueError("Missing or changed capture file: " + relative)
    if not list((capture / "snapshot").glob("*/meta.json")):
        raise ValueError("Capture contains no TSDB blocks")
    snapshot_files = {p.relative_to(capture).as_posix() for p in (capture / "snapshot").rglob("*") if p.is_file()}
    if snapshot_files != {name for name in hashes if name.startswith("snapshot/")}:
        raise ValueError("Snapshot contains files outside its verified inventory")
    if any(p.is_symlink() for p in (capture / "snapshot").rglob("*")):
        raise ValueError("Snapshot must contain regular files, not symbolic links")
    return registry, manifest, {"capture_id": manifest["capture_id"], "eval_time": manifest["eval_time"],
                                "verified_files": len(hashes), "manifest_sha256": file_hash(capture / "manifest.json"),
                                "capture_dir": str(capture)}


def install_prometheus(runtime):
    if os.name != "nt":
        raise RuntimeError("The application launcher requires Windows")
    if os.environ.get("PROCESSOR_ARCHITECTURE", "AMD64").upper() not in {"AMD64", "X86_64"}:
        raise RuntimeError("This pinned Prometheus package requires Windows x64")
    # Reuse the already verified installation from the first experiment.
    binary = ROOT / "nl_lab/runtime/tools/prometheus-3.5.0.windows-amd64/prometheus.exe"
    installed = runtime / "tools/prometheus-3.5.0.windows-amd64/prometheus.exe"
    for candidate in (binary, installed):
        if candidate.is_file() and file_hash(candidate) == EXECUTABLE_SHA256:
            return candidate
    archive = runtime / "downloads" / ARCHIVE
    if not archive.is_file() or file_hash(archive) != ARCHIVE_SHA256:
        partial = archive.with_suffix(".zip.part")
        try:
            with urlopen(RELEASE_URL, timeout=90) as response, partial.open("wb") as output:
                shutil.copyfileobj(response, output)
            if file_hash(partial) != ARCHIVE_SHA256:
                raise ValueError("Official Prometheus archive checksum mismatch")
            partial.replace(archive)
        finally:
            partial.unlink(missing_ok=True)
    installed.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        member = "prometheus-3.5.0.windows-amd64/prometheus.exe"
        with source.open(member) as input_stream, installed.open("wb") as output:
            shutil.copyfileobj(input_stream, output)
    if file_hash(installed) != EXECUTABLE_SHA256:
        raise ValueError("Extracted Prometheus executable checksum mismatch")
    write_json(installed.parent / "installation.json", {"version": VERSION, "source": RELEASE_URL,
               "archive_sha256": ARCHIVE_SHA256, "executable_sha256": EXECUTABLE_SHA256})
    return installed


def _windows_process(pid, terminate=False, expected=None):
    """Check and terminate through the same handle to avoid PID reuse races."""
    if os.name != "nt":
        raise RuntimeError("Windows process identities are required")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x1000 | (0x0001 if terminate else 0), False, int(pid))
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None
        created, exited, system, user = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
            raise OSError("Could not read Windows process creation time")
        buffer, length = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            raise OSError("Could not read Windows process executable")
        identity = {"pid": int(pid), "created_ticks": created.dwLowDateTime | created.dwHighDateTime << 32,
                    "executable": os.path.normcase(str(Path(buffer.value).resolve()))}
        if terminate:
            if identity != expected:
                raise RuntimeError("Refusing to stop a process whose recorded identity changed")
            if not kernel.TerminateProcess(handle, 0):
                raise OSError("Could not stop managed process")
        return identity
    finally:
        kernel.CloseHandle(handle)


def process_identity(pid):
    return _windows_process(pid)


def managed_alive(record):
    return bool(record and process_identity(record["identity"]["pid"]) == record["identity"])


def launch(runtime, name, command, env):
    logs = runtime / "logs"
    with (logs / (name + ".stdout.log")).open("ab") as output, (logs / (name + ".stderr.log")).open("ab") as error:
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=error,
                                 creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
    identity = process_identity(child.pid)
    if not identity:
        raise RuntimeError(name + " exited immediately; inspect " + str(logs))
    return {"identity": identity, "command": [str(value) for value in command],
            "started_at": datetime.now(timezone.utc).isoformat()}


def wait_ready(function, seconds, description):
    deadline = time.monotonic() + seconds
    failure = None
    while time.monotonic() < deadline:
        try:
            return function()
        except (OSError, ValueError, RuntimeError) as exc:
            failure = exc
            time.sleep(0.4)
    raise RuntimeError(description + " did not become ready: " + str(failure))


def port_in_use(port):
    with socket.socket() as stream:
        stream.settimeout(1)
        return stream.connect_ex(("127.0.0.1", port)) == 0


def verify_replay(capture, base):
    from nl2promql.executor import PrometheusClient
    from nl2promql.verification import verify_replay as verify
    version = api(base, "/api/v1/status/buildinfo")["data"]["version"]
    if version != VERSION:
        raise ValueError("Replay requires the pinned Prometheus " + VERSION + "; found " + version)
    if api(base, "/api/v1/targets")["data"].get("activeTargets"):
        raise ValueError("Replay has active scrape targets; original historical values must remain frozen")
    _, manifest, evidence = verify(capture, PrometheusClient(base))
    return {"capture_id": manifest["capture_id"], "eval_time": manifest["eval_time"],
            "prometheus_url": base, "scraping_disabled": True, "verification": evidence}


def start_replay(args, runtime, state, binary):
    base = "http://127.0.0.1:" + str(args.replay_port)
    if port_in_use(args.replay_port):
        result = verify_replay(args.capture_dir, base)
        result["reused_existing_service"] = True
        return result
    _, manifest, _ = verify_capture(args.capture_dir)
    snapshot = Path(args.capture_dir).resolve() / "snapshot"
    size = sum(path.stat().st_size for path in snapshot.rglob("*") if path.is_file())
    if shutil.disk_usage(runtime).free < size + 512 * 1024 * 1024:
        raise RuntimeError("Insufficient space for an isolated replay copy on the runtime drive")
    destination = runtime / "replay" / ("capture_" + uuid.uuid4().hex)
    shutil.copytree(snapshot, destination)
    config = runtime / "replay.yml"
    config.write_text("global:\n  scrape_interval: 5s\nscrape_configs: []\n", encoding="utf-8", newline="\n")
    command = [str(binary), "--config.file=" + str(config), "--storage.tsdb.path=" + str(destination),
               "--storage.tsdb.retention.time=3650d", "--web.listen-address=127.0.0.1:" + str(args.replay_port)]
    state["replay"] = launch(runtime, "replay", command, child_environment(runtime))
    state["replay"].update(data_dir=str(destination), capture_id=manifest["capture_id"])
    write_json(runtime / "services.json", state)
    result = wait_ready(lambda: verify_replay(args.capture_dir, base), 90, "Prometheus replay")
    result["data_dir"] = str(destination)
    return result


def _ensure_ollama_model(base, model_name):
    models = api(base, "/api/tags").get("models", [])
    normalized_model = model_name.casefold()
    if ":" not in normalized_model:
        normalized_model += ":latest"
    installed_models = {str(row.get("name", "")).casefold() for row in models}
    if normalized_model not in installed_models:
        if model_name.casefold() != DEFAULT_MODEL.casefold():
            raise RuntimeError("Ollama model '" + model_name + "' is not imported. For a fine-tuned model, place its GGUF beside the Modelfile and run: ollama create " + model_name + " -f finetune/output/gguf/Modelfile. The launcher does not pull custom models.")
        print("Ollama: downloading " + model_name + " if it is not already cached...", flush=True)
        request = Request(base + "/api/pull", data=json.dumps({"model": model_name, "stream": True}).encode("utf-8"),
                          headers={"Content-Type": "application/json"}, method="POST")
        pull_succeeded = False
        with urlopen(request, timeout=120) as response:
            for line in response:
                if not line.strip():
                    continue
                event = json.loads(line.decode("utf-8"))
                if event.get("error"):
                    raise RuntimeError("Ollama model download failed: " + str(event["error"]))
                status = str(event.get("status", ""))
                total, completed = event.get("total"), event.get("completed")
                if isinstance(total, int) and total > 0 and isinstance(completed, int):
                    print("\rOllama: " + status + " (" + str(min(100, completed * 100 // total)) + "%)", end="", flush=True)
                elif status:
                    print("Ollama: " + status, flush=True)
                if status.casefold() == "success":
                    pull_succeeded = True
        if pull_succeeded:
            print("Ollama model is ready: " + model_name, flush=True)
        models = api(base, "/api/tags").get("models", [])
        installed_models = {str(row.get("name", "")).casefold() for row in models}
        if normalized_model not in installed_models:
            raise RuntimeError("Ollama did not report the model after download: " + model_name)


def start_ollama(args, runtime, state):
    base = "http://127.0.0.1:11434"
    if not port_in_use(11434):
        candidates = [args.ollama_exe, shutil.which("ollama")]
        binary = next((Path(p).resolve() for p in candidates if p and Path(p).is_file()), None)
        if binary is None:
            raise RuntimeError("Ollama is not running and its executable was not found. Install or start Ollama, or pass --ollama-exe. The launcher does not install Ollama.")
        state["ollama"] = launch(runtime, "ollama", [str(binary), "serve"], child_environment(runtime))
        write_json(runtime / "services.json", state)
    version = wait_ready(lambda: api(base, "/api/version"), 30, "Ollama")
    _ensure_ollama_model(base, args.model)
    model_ft = getattr(args, "model_ft", None)
    if model_ft and model_ft.casefold() != args.model.casefold():
        _ensure_ollama_model(base, model_ft)
    result = {"url": base, "version": version.get("version"), "model": args.model}
    if model_ft:
        result["model_ft"] = model_ft
    return result


def start_web(args, runtime, state):
    base = "http://127.0.0.1:" + str(args.port)
    model_ft = getattr(args, "model_ft", None)
    settings = {"capture_dir": str(Path(args.capture_dir).resolve()), "port": args.port,
                "replay_port": args.replay_port, "model": None if args.no_model else args.model,
                "model_ft": None if args.no_model else model_ft,
                "application_module": APPLICATION_MODULE}
    if port_in_use(args.port):
        record = state.get("web")
        if not managed_alive(record):
            raise RuntimeError("Web port is occupied by an unmanaged process. Stop that specific application or select --port; no process was stopped")
        previous_module = record.get("settings", {}).get("application_module")
        if previous_module != APPLICATION_MODULE:
            raise RuntimeError("Web port is managed by a different application version. Stop the previous service before starting " + APPLICATION_MODULE + "; no process was stopped")
        if record.get("settings") == settings:
            status = api(base, "/api/status")
            return {"url": base, "status": status, "reused_existing_service": True}
        # The recorded process belongs to this launcher, so it is safe to
        # replace it when settings change. Never stop an unrecorded process.
        _windows_process(record["identity"]["pid"], terminate=True, expected=record["identity"])
        deadline = time.monotonic() + 10
        while port_in_use(args.port) and time.monotonic() < deadline:
            time.sleep(0.1)
        if port_in_use(args.port):
            raise RuntimeError("Stopped the managed web service, but its port is still occupied; no other process was stopped")
        state.pop("web", None)
        write_json(runtime / "services.json", state)
    command = [sys.executable, "-B", "-X", "utf8", "-m", APPLICATION_MODULE, "--capture-dir", str(Path(args.capture_dir).resolve()),
               "--port", str(args.port), "--prometheus-url", "http://127.0.0.1:" + str(args.replay_port)]
    if not args.no_model:
        command += ["--model", args.model]
        if model_ft:
            command += ["--model-ft", model_ft]
    state["web"] = launch(runtime, "web", command, child_environment(runtime))
    state["web"]["settings"] = settings
    write_json(runtime / "services.json", state)
    status = wait_ready(lambda: api(base, "/api/status"), 30, "Windows application")
    return {"url": base, "status": status}


def stop_managed(runtime, state):
    stopped, skipped = [], []
    for name in ("web", "ollama", "replay"):
        record = state.get(name)
        if not record:
            continue
        if managed_alive(record):
            _windows_process(record["identity"]["pid"], terminate=True, expected=record["identity"])
            stopped.append(name)
        else:
            skipped.append(name)
        state.pop(name, None)
        write_json(runtime / "services.json", state)
    return {"stopped_managed_services": stopped, "already_stopped_or_identity_changed": skipped,
            "unmanaged_services_preserved": True, "replay_copies_preserved": True}


def status_services(args, runtime, state):
    services = {}
    for name, port, path in (("replay", args.replay_port, "/api/v1/status/buildinfo"),
                             ("web", args.port, "/api/status"), ("ollama", 11434, "/api/version")):
        value = {"url": "http://127.0.0.1:" + str(port), "managed": managed_alive(state.get(name))}
        try:
            value.update(available=True, response=api(value["url"], path, timeout=3))
        except (OSError, ValueError):
            value["available"] = False
        services[name] = value
    return {"services": services, "runtime_dir": str(runtime)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "replay", "start", "status", "stop", "check"))
    parser.add_argument("--capture-dir", type=Path, default=DEFAULT_CAPTURE)
    parser.add_argument("--runtime-dir", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--replay-port", type=int, default=9091)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--model-ft", help="Optional separate fine-tuned Ollama model for hybrid_ft mode")
    model_options = parser.add_mutually_exclusive_group()
    model_options.add_argument("--with-model", action="store_true", help="Enable optional Ollama hybrid fallback; default semantic mode needs no model")
    model_options.add_argument("--no-model", action="store_true", help="Explicit alias for the default semantic mode")
    parser.add_argument("--ollama-exe")
    args = parser.parse_args(argv)
    args.no_model = not args.with_model
    try:
        if os.name != "nt":
            raise RuntimeError("Use this application launcher on Windows; Linux scripts only collect the dataset")
        if not all(1 <= p <= 65535 for p in (args.port, args.replay_port)) or args.port == args.replay_port:
            raise ValueError("Choose distinct web/replay ports between 1 and 65535")
        runtime = runtime_paths(args.runtime_dir, args.capture_dir)
        state_path = runtime / "services.json"
        state = read_json(state_path) if state_path.exists() else {}
        if args.action == "stop":
            result = stop_managed(runtime, state)
        elif args.action == "status":
            result = status_services(args, runtime, state)
        else:
            _, _, capture = verify_capture(args.capture_dir)
            if args.action == "check":
                replay = verify_replay(args.capture_dir, "http://127.0.0.1:" + str(args.replay_port))
                web = api("http://127.0.0.1:" + str(args.port), "/api/status")
                if web.get("eval_time") != capture["eval_time"] or web.get("schema_status") != "capture_verified":
                    raise ValueError("Web application is not using this verified capture/evaluation time")
                if not str(web.get("engine_version", "")).startswith(APPLICATION_VERSION_PREFIX):
                    raise ValueError("Web port is serving a legacy application; start the v4 Windows application")
                result = {"passed": True, "capture": capture, "replay": replay, "web": web}
            else:
                binary = install_prometheus(runtime)
                result = {"capture": capture, "prometheus_executable": str(binary), "runtime_dir": str(runtime)}
                if args.action in {"start", "replay"}:
                    result["replay"] = start_replay(args, runtime, state, binary)
                if args.action == "start":
                    if not args.no_model:
                        result["ollama"] = start_ollama(args, runtime, state)
                    result["web"] = start_web(args, runtime, state)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
