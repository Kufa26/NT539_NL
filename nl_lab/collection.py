"""Fail-fast Linux collection; network identity is resolved from local IP addresses."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace

PROFILES = {
    "smoke": (30, 30, 30, 30, 30, 30, 30, 30),
    "dataset": (600, 600, 900, 600, 600, 300, 600, 600),
}
PHASES = ("warmup", "normal", "high_load", "loss", "delay", "link_down", "recovery", "backup")
# Local IPs, not Docker's ethN attachment order.
LINKS = {
    "R1": (("10.10.1.1", 100, 1), ("10.0.12.1", 10, 5), ("10.0.14.1", 20, 5)),
    "R2": (("10.0.12.2", 10, 5), ("10.0.23.1", 10, 5)),
    "R3": (("10.0.23.2", 10, 5), ("10.0.34.2", 20, 5), ("10.10.2.1", 100, 1)),
    "R4": (("10.0.14.2", 20, 5), ("10.0.34.1", 20, 5)),
}


def docker(ctl, *args, **kwargs):
    return subprocess.run(ctl.COMPOSE + list(args), cwd=ctl.ROOT, check=True,
                          timeout=kwargs.pop("timeout", 60), **kwargs)


class Network:
    def __init__(self, ctl):
        self.ctl, self.interfaces = ctl, {}
        for device, links in LINKS.items():
            result = docker(ctl, "exec", "-T", "router-" + device.lower(), "ip", "-j", "-4", "addr", "show",
                            capture_output=True, text=True)
            addresses = json.loads(result.stdout)
            for local_ip, _, _ in links:
                names = [r["ifname"].split("@")[0] for r in addresses
                         if any(a.get("local") == local_ip for a in r.get("addr_info", []))]
                if len(names) != 1:
                    raise RuntimeError("Expected one interface on %s for %s" % (device, local_ip))
                self.interfaces[(device, local_ip)] = names[0]

    def command(self, device, *args):
        return docker(self.ctl, "exec", "-T", "router-" + device.lower(), *args, capture_output=True, text=True)

    def link(self, state):
        return self.command("R3", "ip", "link", "set", "dev", self.interfaces[("R3", "10.0.23.2")], state)

    def qdisc(self, device, local_ip, rate, delay, loss=0):
        return self.command(device, "tc", "qdisc", "replace", "dev", self.interfaces[(device, local_ip)],
                            "root", "handle", "1:", "netem", "rate", str(rate) + "mbit", "delay", str(delay) + "ms",
                            "loss", str(loss) + "%", "limit", "1000")

    def route(self, backup=False):
        self.command("R1", "ip", "route", "replace", "10.10.2.0/24", "via", "10.0.14.2" if backup else "10.0.12.2")
        self.command("R3", "ip", "route", "replace", "10.10.1.0/24", "via", "10.0.34.1" if backup else "10.0.23.1")

    def restore(self):
        errors = []
        # The connected primary route must exist before its gateway is installed.
        operations = [lambda: self.link("up"), lambda: self.route(False)]
        operations.extend(lambda d=d, ip=ip, rate=rate, delay=delay: self.qdisc(d, ip, rate, delay)
                          for d, links in LINKS.items() for ip, rate, delay in links)
        for operation in operations:
            try:
                operation()
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError("Network restoration failed: " + "; ".join(errors))
        print("[cleanup] primary link, routes and qdiscs restored", flush=True)


@contextmanager
def collection_lock(ctl):
    ctl.RUNTIME.mkdir(exist_ok=True)
    path = ctl.RUNTIME / ".collection.lock"
    try:
        stream = path.open("x", encoding="utf-8")
    except FileExistsError as exc:
        raise RuntimeError("Another collection/preflight may be running. Inspect runtime/.collection.lock; "
                           "remove that lock only after confirming the old process has stopped.") from exc
    with stream:
        stream.write(str(os.getpid()) + "\n")
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


@contextmanager
def restore_on_exit(network):
    previous = signal.getsignal(signal.SIGTERM)
    def terminate(signum, frame):
        raise KeyboardInterrupt("Received SIGTERM")
    signal.signal(signal.SIGTERM, terminate)
    failure = None
    try:
        yield
    except BaseException as exc:
        failure = exc
        raise
    finally:
        try:
            network.restore()
        except Exception as exc:
            if failure is None:
                raise
            print("WARNING:", exc, flush=True)
        finally:
            signal.signal(signal.SIGTERM, previous)


def traffic(ctl, folder, phase, duration, rate, expected_outage=False):
    path = Path(folder) / (phase + ".iperf.json")
    started, timer = time.time(), time.monotonic()
    print("[traffic] %s: %ss at %s" % (phase, duration, rate), flush=True)
    with path.open("w", encoding="utf-8") as output, path.with_suffix(".stderr.log").open("w", encoding="utf-8") as errors:
        result = subprocess.run(ctl.COMPOSE + ["exec", "-T", "host-h1", "iperf3", "-4", "-c", "10.10.2.2",
                                "--connect-timeout", "3000", "-u", "-b", rate, "-t", str(duration), "-J"],
                                cwd=ctl.ROOT, stdout=output, stderr=errors, timeout=duration + 20)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        report = {}
    summary = report.get("end", {})
    sent, received = summary.get("sum_sent", {}), summary.get("sum_received", {})
    successful = (result.returncode == 0 and not report.get("error") and sent.get("bytes", 0) > 0
                  and received.get("bytes", 0) > 0 and sent.get("seconds", 0) >= 0.9 * duration)
    if not successful and not expected_outage:
        detail = report.get("error") or "sent_bytes=%s, received_bytes=%s, sent_seconds=%s, required_seconds=%s" % (
            sent.get("bytes", 0), received.get("bytes", 0), sent.get("seconds", 0), 0.9 * duration)
        raise RuntimeError("Traffic failed during %s (exit=%s): %s; inspect %s and its stderr log" %
                           (phase, result.returncode, detail, path))
    elapsed = time.monotonic() - timer
    # A failed connection during an intentional outage must not skip the observation interval.
    if elapsed < duration:
        time.sleep(duration - elapsed)
    return {"phase": phase, "start_time": started, "end_time": time.time(), "requested_duration": duration,
            "rate": rate, "returncode": result.returncode, "traffic_success": successful,
            "expected_outage": expected_outage, "file": path.name}


def preflight_checks(ctl, network, folder):
    if shutil.disk_usage(ctl.RUNTIME).free < 512 * 1024 * 1024:
        raise RuntimeError("Less than 512 MiB free for captures; free disk space before collection")
    docker(ctl, "config", "--quiet")
    docker(ctl, "exec", "-T", "prometheus", "promtool", "check", "config", "/etc/prometheus/prometheus.yml",
           capture_output=True, text=True)
    network.restore()
    checks = ctl.query_checks()
    if not checks["passed"]:
        raise RuntimeError("SNMP checks failed: " + json.dumps(checks["failures"]))
    traffic_checks = [traffic(ctl, folder, "preflight_primary", 3, "2M")]
    network.qdisc("R2", "10.0.23.1", 10, 5, 10)
    traffic_checks.append(traffic(ctl, folder, "preflight_loss", 3, "2M"))
    network.qdisc("R2", "10.0.23.1", 10, 120)
    traffic_checks.append(traffic(ctl, folder, "preflight_delay", 3, "2M"))
    network.qdisc("R2", "10.0.23.1", 10, 5)
    # Exercise recovery of the primary path, not only failover to the backup.
    # Administrative link-down can remove R3's static route back to H1.
    network.link("down")
    network.link("up")
    network.route(False)
    traffic_checks.append(traffic(ctl, folder, "preflight_recovery", 3, "2M"))
    network.route(True)
    network.link("down")
    traffic_checks.append(traffic(ctl, folder, "preflight_backup", 3, "2M"))
    # Leave enough scrapes to observe the down event and catch SNMP target/address errors early.
    time.sleep(10)
    checks = ctl.query_checks()
    if not checks["passed"]:
        raise RuntimeError("SNMP became unavailable with the primary link down: " + str(checks["failures"]))
    iface = network.interfaces[("R3", "10.0.23.2")]
    def observed_down():
        down = ctl.query('ifAdminStatus{job="nl_lab",device="R3",ifName=' + json.dumps(iface) + '}')
        return len(down.get("result", [])) == 1 and float(down["result"][0]["value"][1]) == 2
    ctl.wait_for(observed_down, 45, "SNMP administrative link-down event")
    network.restore()
    ctl.copy_snapshot(Path(folder) / "snapshot")
    size_bytes = sum(path.stat().st_size for path in Path(folder, "snapshot").rglob("*") if path.is_file())
    free = shutil.disk_usage(ctl.RUNTIME).free
    required = max(512 * 1024 * 1024, 2 * size_bytes + 512 * 1024 * 1024)
    # The temporary local preflight snapshot is deleted when this function's caller exits
    # the temp-directory context; estimate the space that will remain after that cleanup.
    free_after_cleanup = free + size_bytes
    if free_after_cleanup < required:
        raise RuntimeError("Insufficient disk for final capture/replay: need at least %s MiB free after preflight; has %s MiB" %
                           (required // (1024 * 1024), free_after_cleanup // (1024 * 1024)))
    raw = ctl.export_raw(ctl.Prometheus(ctl.PROM_URL), '{job="nl_lab"}', time.time() - 60,
                         time.time() - 5, Path(folder) / "probe.jsonl")
    if raw["sample_count"] == 0:
        raise RuntimeError("Raw sample export returned no data")
    return {"passed": True, "checked_at": time.time(), "interfaces": [
        {"device": device, "local_ip": ip, "ifName": name} for (device, ip), name in sorted(network.interfaces.items())],
        "checks": checks, "traffic_checks": traffic_checks, "snapshot_copy_passed": True,
        "snapshot_size_bytes": size_bytes,
        "minimum_free_bytes_after_preflight": required, "estimated_free_bytes_after_preflight_cleanup": free_after_cleanup,
        "raw_export_passed": True}


def preflight(ctl):
    with collection_lock(ctl):
        network = Network(ctl)
        with restore_on_exit(network), tempfile.TemporaryDirectory(prefix=".preflight-", dir=ctl.RUNTIME) as temp:
            result = preflight_checks(ctl, network, temp)
            ctl.write_json(ctl.RUNTIME / "last_preflight.json", result)
    print(json.dumps(result, indent=2))


def collect(args, ctl):
    name = ctl.valid_name(args.name or os.environ.get("CAPTURE_NAME") or datetime.now(timezone.utc).strftime("snmp_%Y%m%dT%H%M%SZ"))
    with collection_lock(ctl):
        folder = ctl.RUNTIME / (name + ".run")
        if folder.exists() or (ctl.RUNTIME / name).exists():
            raise RuntimeError("Capture/run name already exists; choose a NEW name before collection: " + name)
        folder.mkdir()
        record = {"capture_id": name, "mode": args.mode, "status": "preflight", "start_time": None,
                  "end_time": None, "phases": [], "source_sha256": ctl.source_hashes()}
        ctl.write_json(folder / "run.json", record)
        network = Network(ctl)
        try:
            with restore_on_exit(network):
                with tempfile.TemporaryDirectory(prefix="probe-", dir=folder) as temp:
                    report = preflight_checks(ctl, network, temp)
                ctl.write_json(folder / "preflight.json", report)
                record.update(status="collecting", start_time=time.time() - 10)
                ctl.write_json(folder / "run.json", record)
                for phase, duration in zip(PHASES, PROFILES[args.mode]):
                    if phase == "loss":
                        network.qdisc("R2", "10.0.23.1", 10, 5, 10)
                    elif phase == "delay":
                        network.qdisc("R2", "10.0.23.1", 10, 120)
                        network.qdisc("R3", "10.0.23.2", 10, 120)
                    elif phase == "link_down":
                        network.link("down")
                    elif phase == "recovery":
                        network.link("up")
                        # Link-up restores the connected subnet, but Linux can
                        # have deleted the static route through this next hop.
                        network.route(False)
                    elif phase == "backup":
                        network.route(True)
                        network.link("down")
                    with (folder / "events.jsonl").open("a", encoding="utf-8") as events:
                        events.write(json.dumps({"event": "phase_start", "phase": phase, "time": time.time()}) + "\n")
                        if phase in {"loss", "delay", "link_down", "recovery", "backup"}:
                            scenario = {"event": "scenario_applied", "phase": phase, "time": time.time()}
                            if phase == "loss":
                                scenario.update(router="R2", local_ip="10.0.23.1", loss_percent=10)
                            elif phase == "delay":
                                scenario.update(router="R2/R3", link="R2-R3", delay_ms_each_direction=120)
                            elif phase in {"link_down", "backup"}:
                                scenario.update(router="R3", local_ip="10.0.23.2",
                                                ifName=network.interfaces[("R3", "10.0.23.2")], interface_up=False)
                            elif phase == "recovery":
                                scenario.update(router="R3", local_ip="10.0.23.2", interface_up=True)
                            if phase == "backup":
                                scenario["routes"] = "R1 via R4 and R3 via R4"
                            events.write(json.dumps(scenario) + "\n")
                    row = traffic(ctl, folder, phase, duration, "35M" if phase == "high_load" else "2M", phase == "link_down")
                    record["phases"].append(row)
                    record["end_time"] = row["end_time"]
                    ctl.write_json(folder / "run.json", record)
                    with (folder / "events.jsonl").open("a", encoding="utf-8") as events:
                        events.write(json.dumps({"event": "phase_end", **row}) + "\n")
                    if phase in {"loss", "delay"}:
                        network.qdisc("R2", "10.0.23.1", 10, 5)
                        network.qdisc("R3", "10.0.23.2", 10, 5)
                        with (folder / "events.jsonl").open("a", encoding="utf-8") as events:
                            events.write(json.dumps({"event": "scenario_reset", "phase": phase, "time": time.time()}) + "\n")
                    # Check collector health at every phase, not just at the end of 80 minutes.
                    checks = ctl.query_checks()
                    if not checks["passed"]:
                        raise RuntimeError("SNMP failed after phase %s: %s" % (phase, checks["failures"]))
                record.update(status="collected", end_time=record["phases"][-1]["end_time"])
                ctl.write_json(folder / "run.json", record)
                time.sleep(10)
                ctl.capture(SimpleNamespace(name=name, from_run=name, history=3660, start=None, end=None,
                                            no_snapshot=False, require_one_hour=args.mode == "dataset"))
                record["status"] = "complete"
                ctl.write_json(folder / "run.json", record)
        except BaseException as exc:
            fully_collected = record["status"] == "collected"
            record.update(status="export_failed" if fully_collected else "interrupted",
                          error=str(exc) or type(exc).__name__)
            ctl.write_json(folder / "run.json", record)
            if fully_collected:
                print("Data retained. Retry export WITHOUT rerunning traffic:\n"
                      "  ./run_lab.sh capture --from-run %s --name %s_recovered%s" %
                      (name, name, " --require-one-hour" if args.mode == "dataset" else ""), flush=True)
            raise
    print("Capture created under runtime/" + name, flush=True)
