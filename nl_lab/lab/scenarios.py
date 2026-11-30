"""Finite, logged scenarios; only this lab's interfaces/processes are touched."""
import copy
from pathlib import Path
import re
import subprocess
import threading
import time

from .common import event, save_json


PROFILES = {
    "smoke": [(name, 30) for name in ("warmup", "normal", "high_load", "packet_loss", "delay", "interface_down", "recovery", "backup")],
    "dataset": [("warmup", 600), ("normal", 600), ("high_load", 900), ("packet_loss", 600),
                ("delay", 600), ("interface_down", 300), ("recovery", 600), ("backup", 600)],
}
SCENARIOS = {"normal", "high_load", "packet_loss", "delay", "interface_down", "backup", "recovery"}


def validate_request(request):
    run_id = request.get("run_id", "")
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run_id):
        raise ValueError("run_id must contain 1-64 letters, digits, underscores or hyphens")
    if "profile" in request:
        if request["profile"] not in PROFILES:
            raise ValueError("Unknown profile")
        return run_id, list(PROFILES[request["profile"]])
    if request.get("scenario") not in SCENARIOS:
        raise ValueError("Unknown scenario")
    duration = request.get("duration", 120)
    if isinstance(duration, bool) or not isinstance(duration, int) or not 15 <= duration <= 86400:
        raise ValueError("duration must be an integer from 15 to 86400 seconds")
    return run_id, [(request["scenario"], duration)]


class ScenarioManager:
    def __init__(self, network, network_lock, data_dir, logger):
        self.network, self.network_lock = network, network_lock
        self.data_dir, self.logger = Path(data_dir), logger
        self.lock = threading.Lock()
        self.cancelled = threading.Event()
        self.thread = None
        self.state = {"status": "idle"}
        self.process = None

    def status(self):
        with self.lock:
            return copy.deepcopy(self.state)

    def _update(self, **fields):
        with self.lock:
            self.state.update(fields)
            value = copy.deepcopy(self.state)
        save_json(self.data_dir / "runs" / value["run_id"] / "run.json", value)

    def submit(self, request):
        run_id, phases = validate_request(request)
        with self.lock:
            if self.thread is not None and self.thread.is_alive():
                raise RuntimeError("Another run is active; cancel it or wait")
            folder = self.data_dir / "runs" / run_id
            folder.mkdir(parents=True, exist_ok=False)
            self.cancelled.clear()
            self.state = {"run_id": run_id, "status": "running", "started_at": time.time(),
                          "request": request, "planned_duration_seconds": sum(d for _, d in phases),
                          "phases": [], "quality_warnings": []}
            save_json(folder / "run.json", self.state)
            self.thread = threading.Thread(target=self._worker, args=(run_id, phases), daemon=True)
            self.thread.start()
        return self.status()

    def cancel(self):
        self.cancelled.set()

    def _stop_process(self):
        process, self.process = self.process, None
        if process is not None:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            return process.returncode
        return None

    def _phase(self, run_id, index, name, duration):
        with self.network_lock:
            self.network.reset()
            if name == "packet_loss":
                self.network.set_qdisc("R2", "eth2", loss=10)
            elif name == "delay":
                self.network.set_qdisc("R2", "eth2", delay_ms=120)
                self.network.set_qdisc("R3", "eth1", delay_ms=120)
            elif name == "interface_down":
                self.network.execute("R3", "ip", "link", "set", "eth1", "down")
            elif name == "backup":
                self.network.routes(backup=True)
                self.network.execute("R3", "ip", "link", "set", "eth1", "down")
        started = time.time()
        self._update(current_phase=name, phase_started_at=started, phase_duration_seconds=duration)
        event(self.logger, "phase_started", run_id=run_id, phase=name, duration_seconds=duration)
        output = self.data_dir / "runs" / run_id / ("%02d_%s.iperf.json" % (index, name))
        with output.open("w", encoding="utf-8") as stream:
            self.process = self.network.spawn("H1", [
                "iperf3", "-4", "-c", "10.10.2.2", "-u", "-b", "35M" if name == "high_load" else "2M",
                "-l", "1200", "-t", str(duration), "--connect-timeout", "3000", "-J",
            ], stdout=stream, stderr=subprocess.STDOUT)
            interrupted = self.cancelled.wait(duration)
            # Let iperf finalize JSON, but never allow an orphaned load generator.
            if not interrupted:
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            code = self._stop_process()
        ended = time.time()
        phase = {"name": name, "started_at": started, "ended_at": ended,
                 "duration_seconds": duration, "iperf_returncode": code,
                 "interrupted": interrupted, "expected_disconnect": name == "interface_down"}
        if not interrupted:
            # Leave two scrape intervals before restoration / phase transitions.
            phase["eval_time"] = started + duration - min(10, duration / 3)
        event(self.logger, "phase_finished", run_id=run_id, **phase)
        return phase

    def _worker(self, run_id, phases):
        status, failure = "completed", None
        completed, warnings = [], []
        event(self.logger, "run_started", run_id=run_id, phases=phases)
        try:
            for index, (name, duration) in enumerate(phases):
                if self.cancelled.is_set():
                    break
                phase = self._phase(run_id, index, name, duration)
                completed.append(phase)
                if phase["iperf_returncode"] != 0 and not phase["expected_disconnect"] and not phase["interrupted"]:
                    warnings.append("iperf failed in phase " + name)
                self._update(phases=completed, quality_warnings=warnings)
            if self.cancelled.is_set():
                status = "cancelled"
            elif warnings:
                status = "completed_with_warnings"
        except Exception as exc:
            status, failure = "failed", str(exc)
        finally:
            try:
                self._stop_process()
                with self.network_lock:
                    self.network.reset()
            except Exception as exc:
                status, failure = "failed", "Restoration failed: " + str(exc)
            values = {"status": status, "ended_at": time.time(), "current_phase": None, "error": failure}
            checkpoints = [p["eval_time"] for p in completed if "eval_time" in p]
            if checkpoints:
                values["eval_time"] = checkpoints[-1]
            self._update(**values)
            event(self.logger, "run_finished", run_id=run_id, **values)
