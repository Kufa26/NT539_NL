#!/usr/bin/env python3
"""Host CLI. Python standard library only; run from any directory on Linux."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
TERMINAL = {"completed", "completed_with_warnings", "cancelled", "failed"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_id(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("Identifier must contain 1-64 letters, digits, underscores or hyphens")
    return value


def new_id():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_") + uuid.uuid4().hex[:6]


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def request_json(base, path, params=None, body=None, method=None):
    url = base.rstrip("/") + path
    if params:
        url += "?" + urlencode(params, doseq=True)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        exc.close()
        raise RuntimeError("HTTP %s: %s" % (exc.code, detail)) from exc
    if isinstance(result, dict) and result.get("status") == "error":
        raise RuntimeError("Prometheus: " + result.get("error", str(result)))
    return result


class Prometheus:
    def __init__(self, url):
        self.url = url

    def api(self, path, params=None, method=None):
        return request_json(self.url, "/api/v1/" + path, params, method=method)

    def query(self, query, timestamp):
        return self.api("query", {"query": query, "time": timestamp, "timeout": "60s"})["data"]


def compose(*args, replay=None, env=None):
    cmd = ["docker", "compose"]
    if replay:
        project = "nl-replay-" + safe_id(replay).lower()[:32] + "-" + hashlib.sha256(replay.encode()).hexdigest()[:8]
        cmd += ["--project-name", project, "-f", "compose.replay.yml"]
    else:
        cmd += ["-f", "compose.yml"]
    return subprocess.run(cmd + list(args), cwd=ROOT, env=env, check=True)


def wait_for(predicate, timeout, label):
    deadline, last = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except (RuntimeError, URLError, OSError) as exc:
            last = exc
        time.sleep(2)
    raise RuntimeError("Timed out waiting for " + label + (": " + str(last) if last else ""))


def prepare_runtime():
    for folder in (RUNTIME / "live", RUNTIME / "runs"):
        folder.mkdir(parents=True, exist_ok=True)


def query_checks(prometheus, timestamp):
    queries = {
        "target_up": 'up{job="nl_lab"}',
        "router_collection": 'lab_device_collection_success{job="nl_lab"}',
        "interface_count": 'count(ifInfo{job="nl_lab"})',
        "sample_age_seconds": 'time() - lab_sample_timestamp_seconds{job="nl_lab"}',
    }
    results = {name: prometheus.query(query, timestamp) for name, query in queries.items()}
    values = lambda name: [float(row["value"][1]) for row in results[name]["result"]]
    okay = (values("target_up") == [1.0]
            and len(values("router_collection")) == 4 and all(v == 1 for v in values("router_collection"))
            and values("interface_count") == [10.0]
            and len(values("sample_age_seconds")) == 1 and 0 <= values("sample_age_seconds")[0] < 20)
    return {"passed": okay, "timestamp": timestamp, "queries": queries, "results": results}


def fingerprint_sources():
    files = [ROOT / "Dockerfile", ROOT / "compose.yml", ROOT / "compose.replay.yml", ROOT / "labctl.py"]
    for folder in ("lab", "config", "catalog"):
        files.extend(p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def export_raw(prometheus, selector, start, end, destination, chunk_seconds=1800):
    """Instant range-vector queries preserve native scrape timestamps (not query_range resampling)."""
    if not end > start:
        raise ValueError("Capture end must be after start")
    cursor, series_count, sample_count = start, 0, 0
    first, last, coverage = None, None, {}
    with Path(destination).open("w", encoding="utf-8") as stream:
        while cursor < end:
            stop = min(cursor + chunk_seconds, end)
            # A millisecond range gives deterministic contiguous, left-open chunks.
            milliseconds = max(1, round((stop - cursor) * 1000))
            data = prometheus.query(selector + "[" + str(milliseconds) + "ms]", stop)
            if data["resultType"] != "matrix":
                raise RuntimeError("Expected a range-vector matrix")
            for row in data["result"]:
                points = [[timestamp, value] for timestamp, value in row["values"] if start <= timestamp <= end]
                if not points:
                    continue
                record = {"labels": row["metric"], "values": points}
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                series_count += 1
                sample_count += len(points)
                low, high = points[0][0], points[-1][0]
                first = low if first is None else min(first, low)
                last = high if last is None else max(last, high)
                key = tuple(sorted(row["metric"].items()))
                detail = coverage.setdefault(key, {"labels": row["metric"], "first_sample_at": low,
                                                    "last_sample_at": high, "sample_count": 0,
                                                    "samples_in_last_hour": 0})
                detail["first_sample_at"] = min(detail["first_sample_at"], low)
                detail["last_sample_at"] = max(detail["last_sample_at"], high)
                detail["sample_count"] += len(points)
                detail["samples_in_last_hour"] += sum(t >= end - 3600 for t, _ in points)
            cursor = stop
    return {"series_chunks": series_count, "sample_count": sample_count,
            "first_sample_at": first, "last_sample_at": last, "series_coverage": list(coverage.values())}


def freeze_schema(schema, series):
    values, per_metric = {}, {}
    for labels in series:
        name = labels["__name__"]
        for key, value in labels.items():
            if key != "__name__":
                values.setdefault(key, set()).add(value)
                per_metric.setdefault(name, {}).setdefault(key, set()).add(value)
    schema["label_values"] = {k: sorted(v) for k, v in sorted(values.items())}
    for item in schema["metrics"]:
        item["observed_in_capture"] = item["name"] in per_metric
        item["label_values"] = {k: sorted(v) for k, v in sorted(per_metric.get(item["name"], {}).items())}
    schema["series"] = series
    return schema


def capture(args):
    prepare_runtime()
    run_id = safe_id(args.run_id)
    run_file = RUNTIME / "live" / "runs" / run_id / "run.json"
    if not run_file.exists():
        raise ValueError("Run manifest not found. Copy/use the complete nl_lab folder on the Linux host.")
    run = read_json(run_file)
    if run["status"] not in {"completed", "completed_with_warnings"}:
        raise ValueError("Capture requires a finished run; status is " + run["status"])
    output_id = safe_id(args.name or run_id)
    target, staging = RUNTIME / "runs" / output_id, RUNTIME / "runs" / (output_id + ".partial")
    if target.exists() or staging.exists():
        raise ValueError("Capture already exists or is partial; use --name with a new identifier")
    staging.mkdir()
    start, end = float(run["started_at"]), float(run["eval_time"])
    manifest = {"capture_id": output_id, "run_id": run_id, "status": "capturing", "created_at": utc(time.time()),
                "start_time": start, "eval_time": end, "eval_time_utc": utc(end),
                "history_seconds": end - start, "run": run, "source_sha256": fingerprint_sources(),
                "prometheus_url_at_capture": args.prometheus_url}
    write_json(staging / "manifest.json", manifest)
    try:
        prometheus = Prometheus(args.prometheus_url)
        schema = request_json(args.lab_url, "/schema")
        names = [item["name"] for item in schema["metrics"]] + ["up"]
        selector = '{job="nl_lab",__name__=~"' + "|".join(names) + '"}'
        series = prometheus.api("series", {"match[]": selector, "start": start, "end": end})["data"]
        if not series:
            raise RuntimeError("No matching series in the selected time interval")
        schema = freeze_schema(schema, series)
        write_json(staging / "schema.json", schema)
        write_json(staging / "prometheus_metadata.json", prometheus.api("metadata"))
        write_json(staging / "prometheus_build.json", prometheus.api("status/buildinfo"))
        write_json(staging / "checks.json", query_checks(prometheus, end))
        raw = export_raw(prometheus, selector, start, end, staging / "series.jsonl")
        if not raw["sample_count"]:
            raise RuntimeError("No native samples were exported")
        # /series may include series with no samples inside the requested window.
        # Freeze the final NL context from the samples actually exported.
        schema = freeze_schema(schema, [row["labels"] for row in raw["series_coverage"]])
        write_json(staging / "schema.json", schema)
        manifest["native_samples"] = raw
        interfaces = [row for row in raw["series_coverage"] if row["labels"].get("__name__") == "ifHCInOctets"]
        manifest["one_hour_history_available"] = len(interfaces) == 10 and all(
            row["first_sample_at"] <= end - 3660 and row["last_sample_at"] >= end - 15
            and row["samples_in_last_hour"] >= 0.9 * 3600 / 5 for row in interfaces
        )
        # Rotate-safe copy: the container can continue collecting while this bundle is exported.
        log_dir = staging / "logs"
        log_dir.mkdir()
        for prefix in ("events.jsonl", "samples.jsonl"):
            for source in (RUNTIME / "live").glob(prefix + "*"):
                shutil.copy2(source, log_dir / source.name)
        shutil.copytree(run_file.parent, staging / "scenario")
        examples = read_json(ROOT / "catalog" / "questions.examples.json")
        with (staging / "example_results.jsonl").open("w", encoding="utf-8") as stream:
            for question in examples["questions"]:
                value = {**question, "eval_time": end}
                try:
                    value["execution"] = prometheus.query(question["promql"], end)
                except RuntimeError as exc:
                    value["error"] = str(exc)
                stream.write(json.dumps(value, ensure_ascii=False) + "\n")
        if not args.no_snapshot:
            result = prometheus.api("admin/tsdb/snapshot", {"skip_head": "false"}, method="POST")
            name = result["data"]["name"]
            if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                raise RuntimeError("Unexpected snapshot directory name")
            (staging / "snapshot").mkdir()
            compose("cp", "prometheus:/prometheus/snapshots/" + name + "/.", str(staging / "snapshot"))
            manifest["snapshot"] = {"name": name, "directory": "snapshot", "includes_head": True}
        manifest["status"] = "complete"
        manifest["checks_passed"] = read_json(staging / "checks.json")["passed"]
        manifest["files_sha256"] = {
            p.relative_to(staging).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(staging.rglob("*")) if p.is_file() and p.name != "manifest.json"
        }
        write_json(staging / "manifest.json", manifest)
        staging.rename(target)
    except Exception as exc:
        manifest.update(status="failed", error=str(exc))
        write_json(staging / "manifest.json", manifest)
        raise
    print("Capture:", target)
    print("t_eval UTC:", manifest["eval_time_utc"])
    print("Native samples:", raw["sample_count"], "| one-hour history:", manifest["one_hour_history_available"])
    print("Checks passed:", manifest["checks_passed"], "| run quality:", run["status"])


def replay_env(run_id):
    run_id = safe_id(run_id)
    folder = RUNTIME / "runs" / run_id
    manifest = read_json(folder / "manifest.json")
    if manifest.get("status") != "complete" or not (folder / "snapshot").is_dir():
        raise ValueError("This capture has no complete TSDB snapshot")
    env = os.environ.copy()
    env["SNAPSHOT_DIR"] = str((folder / "snapshot").resolve())
    return env, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab-url", default="http://127.0.0.1:" + os.getenv("LAB_PORT", "8000"))
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:" + os.getenv("PROMETHEUS_PORT", "9090"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("up")
    commands.add_parser("down")
    commands.add_parser("status")
    commands.add_parser("verify")
    commands.add_parser("cancel")
    commands.add_parser("schema")
    commands.add_parser("logs")
    run = commands.add_parser("run")
    run.add_argument("--profile", choices=("smoke", "dataset"), default="smoke")
    run.add_argument("--run-id")
    run.add_argument("--wait", action="store_true")
    scenario = commands.add_parser("scenario")
    scenario.add_argument("name", choices=("normal", "high_load", "packet_loss", "delay", "interface_down", "backup", "recovery"))
    scenario.add_argument("--duration", type=int, default=120)
    scenario.add_argument("--run-id")
    scenario.add_argument("--wait", action="store_true")
    export = commands.add_parser("capture")
    export.add_argument("--run-id", required=True)
    export.add_argument("--name")
    export.add_argument("--no-snapshot", action="store_true")
    for command in ("replay", "replay-down"):
        child = commands.add_parser(command)
        child.add_argument("--run-id", required=True, help="Capture ID (folder under runtime/runs)")
    args = parser.parse_args()
    if args.command == "up":
        if sys.platform != "linux":
            raise RuntimeError("Run this lab on Linux with Docker Engine, not Docker Desktop on Windows")
        prepare_runtime()
        compose("up", "-d", "--build")
        wait_for(lambda: request_json(args.lab_url, "/health"), 120, "lab readiness")
        wait_for(lambda: query_checks(Prometheus(args.prometheus_url), time.time())["passed"], 90, "Prometheus scrape")
        print("Lab ready:", args.lab_url, "| Prometheus:", args.prometheus_url)
    elif args.command == "down":
        compose("down")
        print("Stopped. Telemetry files and Prometheus volume are preserved.")
    elif args.command == "logs":
        compose("logs", "--tail", "100")
    elif args.command in ("status", "schema"):
        print(json.dumps(request_json(args.lab_url, "/" + args.command), ensure_ascii=False, indent=2))
    elif args.command == "verify":
        result = query_checks(Prometheus(args.prometheus_url), time.time())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["passed"] else 1
    elif args.command == "cancel":
        print(request_json(args.lab_url, "/cancel", body={}))
    elif args.command in ("run", "scenario"):
        payload = {"run_id": safe_id(args.run_id or new_id())}
        if args.command == "run":
            payload["profile"] = args.profile
        else:
            payload.update(scenario=args.name, duration=args.duration)
        state = request_json(args.lab_url, "/run", body=payload)
        print("Run ID:", state["run_id"], "| planned seconds:", state["planned_duration_seconds"], flush=True)
        if args.wait:
            previous = None
            while state["status"] not in TERMINAL:
                phase = state.get("current_phase")
                if phase != previous:
                    print("Phase:", phase, flush=True)
                    previous = phase
                time.sleep(5)
                state = request_json(args.lab_url, "/status")
                if state.get("run_id") != payload["run_id"]:
                    state = read_json(RUNTIME / "live" / "runs" / payload["run_id"] / "run.json")
            print(json.dumps(state, ensure_ascii=False, indent=2))
            return 0 if state["status"] == "completed" else 1
    elif args.command == "capture":
        capture(args)
    elif args.command in ("replay", "replay-down"):
        env, manifest = replay_env(args.run_id)
        if args.command == "replay-down":
            compose("down", replay=args.run_id, env=env)
        else:
            compose("up", "-d", replay=args.run_id, env=env)
            url = "http://127.0.0.1:" + env.get("REPLAY_PORT", "9091")
            wait_for(lambda: Prometheus(url).api("status/buildinfo"), 60, "replay Prometheus")
            print("Replay:", url, "| query at t_eval:", manifest["eval_time_utc"])
            print("Scrape disabled. Query with the time parameter from manifest.json.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("CLI interrupted. The lab run continues; use: python3 labctl.py cancel", file=sys.stderr)
        sys.exit(130)
