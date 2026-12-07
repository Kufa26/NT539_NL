#!/usr/bin/env python3
"""Linux control utility for the proposal-faithful SNMP/Prometheus lab."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
PROM_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:" + os.getenv("PROMETHEUS_PORT", "9090"))
COMPOSE = ["docker", "compose", "-f", str(ROOT / "compose.yml")]
OFFICIAL = {"ifHCInOctets", "ifHCOutOctets", "ifInErrors", "ifOutErrors", "ifInDiscards", "ifOutDiscards",
            "ifOperStatus", "ifAdminStatus", "ifHighSpeed", "hrProcessorLoad", "hrStorageSize", "hrStorageUsed"}
REQUIRED_INTERFACE_METRICS = ("ifHCInOctets", "ifHCOutOctets", "ifInErrors", "ifOutErrors",
                              "ifInDiscards", "ifOutDiscards", "ifOperStatus", "ifAdminStatus", "ifHighSpeed")
HISTORY_METRICS = REQUIRED_INTERFACE_METRICS
HISTORY_DEVICES = ("R1", "R2", "R3", "R4")
EXPECTED_INTERFACES = {"R1": 3, "R2": 2, "R3": 3, "R4": 2}
MIN_HISTORY_SECONDS = 3600
SCRAPE_SECONDS = 5


def request_json(base, path, params=None, body=None, method=None):
    """Small compatibility client used by offline capture tests and scripts."""
    url = base.rstrip("/") + path
    if params:
        url += ("&" if "?" in url else "?") + urlencode(params, doseq=True)
    request = Request(url, data=json.dumps(body).encode() if body is not None else None,
                      method=method or ("POST" if body is not None else "GET"),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=120) as response:
        value = json.load(response)
    if not isinstance(value, dict) or value.get("status") != "success":
        raise RuntimeError("Prometheus: " + str(value.get("error", "API error") if isinstance(value, dict) else "invalid response"))
    if value.get("warnings"):
        raise RuntimeError("Prometheus returned warnings; refusing an incomplete capture: " + str(value["warnings"]))
    return value


class Prometheus:
    def __init__(self, url):
        self.url = url

    def api(self, path, params=None, method=None):
        return request_json(self.url, "/api/v1/" + path, params=params, method=method)

    def query(self, expression, timestamp):
        return self.api("query", {"query": expression, "time": timestamp, "timeout": "60s"})["data"]


def export_raw(prometheus, selector, start, end, destination, chunk_seconds=1800):
    """Export native samples, including every phase; never append to an old export."""
    if not all(math.isfinite(v) for v in (start, end, chunk_seconds)) or end <= start or chunk_seconds <= 0:
        raise ValueError("end must be after start and chunk_seconds must be positive")
    coverage, sample_count, chunks = {}, 0, 0
    cursor = start
    with Path(destination).open("w", encoding="utf-8", newline="\n") as stream:
        while cursor < end:
            stop = min(end, cursor + chunk_seconds)
            expression = selector + "[" + str(max(1, math.ceil((stop - cursor) * 1000))) + "ms]"
            data = prometheus.query(expression, stop)
            if data.get("resultType") != "matrix":
                raise RuntimeError("Raw sample export requires a Prometheus matrix result")
            for row in data.get("result", []):
                # Range vectors are left-open/right-closed; also filter any rounding overlap.
                points = sorted([[float(t), value] for t, value in row.get("values", []) if cursor < float(t) <= stop])
                if not points:
                    continue
                labels = row["metric"]
                stream.write(json.dumps({"labels": labels, "values": points}, allow_nan=False) + "\n")
                key = tuple(sorted(labels.items()))
                item = coverage.setdefault(key, {"labels": labels, "_times": []})
                item["_times"].extend(t for t, value in points if math.isfinite(float(value)))
                sample_count += len(points)
                chunks += 1
            cursor = stop
    rows = []
    for item in coverage.values():
        times = sorted(set(item.pop("_times")))
        if not times:
            continue
        hour = [t for t in times if t > end - MIN_HISTORY_SECONDS]
        boundaries = [end - MIN_HISTORY_SECONDS, *hour, end]
        item.update(first_sample_at=times[0], last_sample_at=times[-1], sample_count=len(times),
                    samples_in_last_hour=len(hour),
                    max_gap_last_hour_seconds=max(b - a for a, b in zip(boundaries, boundaries[1:])))
        rows.append(item)
    return {"sample_count": sample_count, "series_chunks": chunks, "series_coverage": rows}


def freeze_schema(schema, series):
    """Freeze observed labels into a schema; retained for offline tooling."""
    values, per_metric = {}, {}
    for labels in series:
        name = labels.get("__name__")
        if not name:
            continue
        for key, value in labels.items():
            if key != "__name__":
                values.setdefault(key, set()).add(value)
                per_metric.setdefault(name, {}).setdefault(key, set()).add(value)
    schema = json.loads(json.dumps(schema))
    schema["label_values"] = {key: sorted(value) for key, value in sorted(values.items())}
    for item in schema.get("metrics", []):
        item["observed_in_capture"] = item.get("name") in per_metric
        item["label_values"] = {key: sorted(value) for key, value in sorted(per_metric.get(item.get("name"), {}).items())}
    schema["series"] = series
    return schema


def http_json(url, params=None, method="GET"):
    if params:
        url += ("&" if "?" in url else "?") + urlencode(params, doseq=True)
    request = Request(url, method=method)
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
    if not isinstance(data, dict) or data.get("status") != "success":
        raise RuntimeError("Prometheus API: " + str(data.get("error", "invalid response") if isinstance(data, dict) else "invalid response"))
    if data.get("warnings"):
        raise RuntimeError("Prometheus API returned warnings: " + str(data["warnings"]))
    return data


def prom(path, params=None, method="GET"):
    return http_json(PROM_URL.rstrip("/") + "/api/v1/" + path, params, method)


def compose(*args):
    return subprocess.run(COMPOSE + list(args), cwd=ROOT, check=True)


def wait_for(fn, seconds, label):
    end = time.monotonic() + seconds
    error = None
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except Exception as exc:  # connection may be unavailable while images start
            error = exc
        time.sleep(2)
    raise RuntimeError("Timed out waiting for %s%s" % (label, ": " + str(error) if error else ""))


def query(expression, timestamp=None):
    params = {"query": expression}
    if timestamp is not None:
        params["time"] = timestamp
    return prom("query", params)["data"]


def query_checks(timestamp=None):
    # Prometheus evaluates timestamps at millisecond precision. Flooring keeps
    # the requested instant inside the caller's window, including old captures.
    timestamp = math.floor((time.time() if timestamp is None else timestamp) * 1000) / 1000
    targets = query('up{job="nl_lab"}', timestamp)
    # Instant-vector value[0] is the evaluation time, not the source sample
    # time. A short range returns native timestamps for a real freshness check.
    rows = query('{job="nl_lab",__name__=~"' + "|".join(REQUIRED_INTERFACE_METRICS) + '"}[30s]', timestamp)
    if rows.get("resultType") != "matrix":
        raise RuntimeError("Interface freshness check requires native sample timestamps (matrix result)")
    failures, inventory = [], {metric: {device: set() for device in HISTORY_DEVICES} for metric in REQUIRED_INTERFACE_METRICS}
    up = targets.get("result", [])
    ages = query('time() - timestamp(up{job="nl_lab"})', timestamp).get("result", [])
    if (len(up) != 4 or {r.get("metric", {}).get("device") for r in up} != set(HISTORY_DEVICES)
            or any(float(r["value"][1]) != 1 for r in up)):
        failures.append("Expected four distinct SNMP targets R1-R4 with up=1")
    if len(ages) != 4 or any(not 0 <= float(row["value"][1]) <= 15 for row in ages):
        failures.append("SNMP target samples are stale or future-dated (expected age 0-15 seconds)")
    seen = set()
    for row in rows.get("result", []):
        labels = row.get("metric", {})
        metric, device = labels.get("__name__"), labels.get("device")
        identity = (metric, device, labels.get("ifName"))
        if metric not in inventory or device not in EXPECTED_INTERFACES:
            failures.append("Unexpected metric/device: " + str(identity)); continue
        if not labels.get("ifName") or labels["ifName"] == "lo" or not labels.get("ifIndex") or identity in seen:
            failures.append("Missing or duplicate interface identity: " + str(identity)); continue
        seen.add(identity)
        samples = row.get("values", [])
        if not samples:
            failures.append("Missing interface sample: " + str(identity)); continue
        sample_at, raw_value = samples[-1]
        value = float(raw_value)
        sample_age = timestamp - float(sample_at)
        if not math.isfinite(value) or value < 0:
            failures.append("Invalid numeric value: %s (value=%r)" % (identity, raw_value))
        if not 0 <= sample_age <= 15:
            failures.append("Stale or future-dated interface sample: %s (age_seconds=%.6f)" % (identity, sample_age))
        if metric == "ifOperStatus" and (not value.is_integer() or not 1 <= value <= 7):
            failures.append("Invalid IF-MIB operational status: " + str(identity))
        if metric == "ifAdminStatus" and (not value.is_integer() or not 1 <= value <= 3):
            failures.append("Invalid IF-MIB administrative status: " + str(identity))
        inventory[metric][device].add((labels["ifName"], labels["ifIndex"]))
    counts = {metric: {device: len(values) for device, values in devices.items()} for metric, devices in inventory.items()}
    for metric, devices in inventory.items():
        for device, values in devices.items():
            if len(values) != EXPECTED_INTERFACES[device] or values != inventory["ifHCInOctets"][device]:
                failures.append("Incomplete/misaligned interfaces: %s on %s" % (metric, device))
    return {"target_up": targets, "required_interface_counts_by_device": counts,
            "expected_interfaces": EXPECTED_INTERFACES, "failures": failures, "passed": not failures}


def source_hashes():
    paths = [p for p in ROOT.rglob("*") if p.is_file() and not ({"runtime", ".test-tmp", ".git", "__pycache__"} & set(p.parts))]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def catalog():
    return json.loads((ROOT / "catalog" / "metrics.json").read_text(encoding="utf-8"))


def make_schema(series, metadata, start, end):
    base = catalog()
    by_name = {item["name"]: item for item in base["metrics"] if item.get("allowed_for_nl")}
    observed = {}
    label_values = {}
    for row in series:
        name = row.get("__name__")
        if name not in by_name:
            continue
        observed.setdefault(name, {"labels": {}, "series_count": 0})["series_count"] += 1
        for key, value in row.items():
            if key == "__name__":
                continue
            observed[name]["labels"].setdefault(key, set()).add(value)
            label_values.setdefault(key, set()).add(value)
    output = {k: v for k, v in base.items() if k not in {"metrics", "source"}}
    output.update({"schema_version": "capture-snmp-1.0", "source": "Observed Prometheus SNMP Exporter series",
                   "observed_start": start, "observed_end": end,
                   "prometheus_metric_metadata": metadata, "label_values": {k: sorted(v) for k, v in label_values.items()},
                   "metrics": []})
    for item in by_name.values():
        value = dict(item)
        info = observed.get(item["name"])
        value["observed_in_capture"] = bool(info)
        value["series_count"] = info["series_count"] if info else 0
        value["label_values"] = {k: sorted(v) for k, v in (info["labels"].items() if info else [])}
        output["metrics"].append(value)
    output["series_inventory"] = [row for row in series if row.get("__name__") in by_name]
    return output


def assess_history_coverage(series_coverage, end):
    """Check distinct interfaces, sample span, freshness, density and gaps for all nine IF-MIB metrics."""
    result, minimums, passed = {}, [], True
    for metric in HISTORY_METRICS:
        devices, seen, rejected = {d: [] for d in HISTORY_DEVICES}, set(), []
        for item in series_coverage:
            labels = item.get("labels", {})
            if labels.get("__name__") != metric or labels.get("job") != "nl_lab":
                continue
            device, iface = labels.get("device"), labels.get("ifName")
            identity = (device, iface)
            span = float(item.get("last_sample_at", end)) - float(item["first_sample_at"])
            good = (device in devices and bool(iface) and iface != "lo" and bool(labels.get("ifIndex"))
                    and identity not in seen and span >= MIN_HISTORY_SECONDS
                    and 0 <= end - float(item.get("last_sample_at", 0)) <= 3 * SCRAPE_SECONDS
                    and item.get("samples_in_last_hour", 0) >= math.ceil(0.95 * 3600 / SCRAPE_SECONDS)
                    and item.get("max_gap_last_hour_seconds", math.inf) <= 6 * SCRAPE_SECONDS)
            seen.add(identity)
            minimums.append(max(0, span))
            if good:
                devices[device].append(iface)
            else:
                rejected.append({"device": device, "ifName": iface, "span_seconds": round(span, 3),
                                 "last_sample_at": item.get("last_sample_at"),
                                 "samples_in_last_hour": item.get("samples_in_last_hour", 0),
                                 "max_gap_last_hour_seconds": item.get("max_gap_last_hour_seconds")})
        metric_passed = not rejected and all(len(devices[d]) == EXPECTED_INTERFACES[d] for d in devices)
        result[metric] = {"passed": metric_passed, "interfaces_with_one_hour": devices, "rejected": rejected}
        passed = passed and metric_passed
    return passed, round(min(minimums, default=0.0), 3), result


def valid_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", value):
        raise ValueError("Capture name must be 1-100 ASCII letters/digits/._-, starting with a letter or digit")
    return value


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def hash_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_snapshot(destination):
    snapshot = prom("admin/tsdb/snapshot", {"skip_head": "false"}, method="POST")["data"]["name"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", snapshot):
        raise RuntimeError("Unexpected snapshot name from Prometheus")
    destination = Path(destination)
    destination.mkdir()
    source = "/prometheus/snapshots/" + snapshot
    operation_error = None
    try:
        compose("cp", "prometheus:" + source + "/.", str(destination))
        blocks = list(destination.glob("*/meta.json"))
        if not blocks:
            raise RuntimeError("Snapshot copy contains no TSDB blocks")
        size_bytes = sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
        return {"name": snapshot, "includes_head": True, "copied_size_bytes": size_bytes}
    except BaseException as exc:
        operation_error = exc
        raise
    finally:
        try:
            # Remove only this validated, generated full TSDB snapshot from the persistent volume.
            compose("exec", "-T", "prometheus", "rm", "-rf", "--", source)
        except Exception as exc:
            if operation_error is None:
                raise RuntimeError("Capture copied, but temporary TSDB snapshot could not be removed: " + str(exc)) from exc
            print("WARNING: could not remove temporary TSDB snapshot %s: %s" % (snapshot, exc), file=sys.stderr)


def capture(args):
    RUNTIME.mkdir(exist_ok=True)
    name = valid_name(args.name or datetime.now(timezone.utc).strftime("capture_%Y%m%dT%H%M%SZ"))
    destination = RUNTIME / name
    if destination.exists():
        raise RuntimeError("Capture already exists: " + str(destination))
    run_dir, run = None, None
    if getattr(args, "from_run", None):
        run_dir = RUNTIME / (valid_name(args.from_run) + ".run")
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        if run.get("end_time") is None or run.get("start_time") is None:
            raise ValueError("Run has no completed collection time window")
    end = run["end_time"] if run else getattr(args, "end", None)
    if end is None:
        end = time.time() - 10
    start = run["start_time"] if run else getattr(args, "start", None)
    start = end - args.history if start is None else start
    if not all(math.isfinite(v) for v in (start, end)) or start < 0 or end <= start or end > time.time():
        raise ValueError("Capture requires finite 0 <= start < end <= now")
    selector = '{job=~"nl_lab|nl_lab_resources"}'
    destination.mkdir()
    manifest = {"capture_id": name, "capture_format": 2, "status": "collecting", "checks_passed": False,
                "created_at": datetime.now(timezone.utc).isoformat(), "start_time": start, "end_time": end,
                "eval_time": end, "history_seconds": end - start, "one_hour_history_available": False,
                "source_sha256": source_hashes(), "notes": "Review schema and gold queries against the frozen snapshot."}
    write_json(destination / "manifest.json", manifest)
    try:
        if run_dir:
            shutil.copytree(run_dir, destination / "collection")
        shutil.copytree(ROOT / "config", destination / "config")
        metadata = prom("metadata", {"limit": 1000})["data"]
        write_json(destination / "prometheus_metadata.json", metadata)
        raw_info = export_raw(Prometheus(PROM_URL), selector, start, end, destination / "series.jsonl")
        write_json(destination / "coverage.json", raw_info)
        # /series can list stale entries; only labels with real finite samples form the frozen inventory.
        series = [row["labels"] for row in raw_info["series_coverage"]]
        schema = make_schema(series, metadata, start, end)
        write_json(destination / "schema.json", schema)
        hour, seconds, coverage = assess_history_coverage(raw_info["series_coverage"], end)
        checks = query_checks(end)
        write_json(destination / "checks.json", checks)
        reference = query('{job="nl_lab",__name__=~"' + "|".join(REQUIRED_INTERFACE_METRICS) + '"}', end)
        write_json(destination / "reference_result.json", reference)
        manifest.update(checks_passed=checks["passed"], one_hour_history_available=hour,
                        history_coverage_seconds=seconds, history_metric_coverage=coverage,
                        sample_count=raw_info["sample_count"], series_count=len(schema["series_inventory"]),
                        official_metric_count=sum(x["observed_in_capture"] for x in schema["metrics"]),
                        schema_source="Exported native samples + Prometheus /metadata",
                        prometheus_build=prom("status/buildinfo")["data"])
        # Even rejected captures retain raw samples, diagnostics and a snapshot for recovery.
        if not args.no_snapshot:
            manifest["snapshot"] = copy_snapshot(destination / "snapshot")
        manifest["status"] = "complete" if checks["passed"] and (not args.require_one_hour or hour) else "quality_failed"
    except BaseException as exc:
        manifest.update(status="failed", error=str(exc) or type(exc).__name__)
        raise
    finally:
        manifest["files_sha256"] = {p.relative_to(destination).as_posix(): hash_file(p)
                                    for p in sorted(destination.rglob("*"))
                                    if p.is_file() and p.name != "manifest.json"}
        write_json(destination / "manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    if manifest["status"] != "complete":
        raise RuntimeError("Capture quality gate failed. ALL exported files were kept in " + str(destination)
                           + "; inspect checks.json and coverage.json. Do not delete the Prometheus volume.")
    return manifest


def run_traffic(args):
    if args.duration <= 0 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?[KMG]?", args.rate):
        raise ValueError("Traffic duration must be positive and rate must be e.g. 2M")
    duration = str(args.duration)
    command = ["exec", "-T", "host-h1", "iperf3", "-4", "-c", "10.10.2.2", "-u", "-b", args.rate,
               "-t", duration, "-J"]
    subprocess.run(COMPOSE + command, cwd=ROOT, check=True)


def replay(args):
    """Restore a COPY, disable scraping, then compare frozen samples before declaring readiness."""
    capture_dir = Path(args.capture_dir).expanduser().resolve()
    manifest = json.loads((capture_dir / "manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("capture_format", 1) < 2 or manifest.get("status") != "complete"
            or not manifest.get("checks_passed")):
        raise ValueError("Replay requires a complete capture-format-2 snapshot with successful checks")
    snapshot = capture_dir / "snapshot"
    if not list(snapshot.glob("*/meta.json")):
        raise ValueError("Capture has no usable snapshot directory")
    if not 1 <= args.port <= 65535:
        raise ValueError("Replay port must be 1-65535")
    for relative, expected in manifest.get("files_sha256", {}).items():
        candidate = (capture_dir / relative).resolve()
        if not candidate.is_relative_to(capture_dir) or not candidate.is_file() or hash_file(candidate) != expected:
            raise ValueError("Capture file is missing or changed: " + relative)
    snapshot_bytes = sum(path.stat().st_size for path in snapshot.rglob("*") if path.is_file())
    if shutil.disk_usage(RUNTIME).free < snapshot_bytes + 512 * 1024 * 1024:
        raise RuntimeError("Not enough disk for an isolated replay copy; free space or choose another storage volume")
    root = RUNTIME / "replay"
    root.mkdir(exist_ok=True, parents=True)
    destination = root / (valid_name(manifest["capture_id"]) + "_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    shutil.copytree(snapshot, destination)
    env = dict(os.environ, REPLAY_DATA_DIR=str(destination), REPLAY_PORT=str(args.port))
    command = ["docker", "compose", "-f", str(ROOT / "compose.replay.yml")]
    subprocess.run(command + ["up", "-d", "--force-recreate"], cwd=ROOT, env=env, check=True)
    base = "http://127.0.0.1:" + str(args.port)
    wait_for(lambda: request_json(base, "/api/v1/status/buildinfo"), 90, "replay Prometheus")
    # Compare frozen labels AND values, rather than declaring readiness from an HTTP health check.
    client = Prometheus(base)
    active_targets = client.api("targets").get("data", {}).get("activeTargets", [])
    if active_targets:
        raise RuntimeError("Replay Prometheus unexpectedly has active scrape targets")
    expected_rows = json.loads((capture_dir / "coverage.json").read_text(encoding="utf-8"))["series_coverage"] if (capture_dir / "coverage.json").exists() else []
    if len(expected_rows) < 90:
        raise ValueError("Replay needs capture-format-2 coverage with 90 distinct interface-metric series")
    verified = 0
    for metric in REQUIRED_INTERFACE_METRICS:
        expected = [r for r in expected_rows if r["labels"].get("__name__") == metric]
        actual = client.query(metric + '{job="nl_lab"}', manifest["eval_time"])
        found = {tuple(sorted(r["metric"].items())) for r in actual.get("result", [])}
        fresh = [r for r in expected if manifest["eval_time"] - r["last_sample_at"] <= 15]
        if fresh and not all(tuple(sorted(r["labels"].items())) in found for r in fresh):
            raise RuntimeError("Replay is missing frozen samples for " + metric)
        verified += len(fresh)
    if verified != 90:
        raise RuntimeError("Replay verified %s interface series; expected exactly 90" % verified)
    reference_file = capture_dir / "reference_result.json"
    if reference_file.exists():
        expected = json.loads(reference_file.read_text(encoding="utf-8"))
        actual = client.query('{job="nl_lab",__name__=~"' + "|".join(REQUIRED_INTERFACE_METRICS) + '"}', manifest["eval_time"])
        def values(data):
            return {tuple(sorted(row["metric"].items())): row["value"][1] for row in data.get("result", [])}
        if values(expected) != values(actual):
            raise RuntimeError("Replay values differ from the frozen capture reference")
    info = {"capture_id": manifest["capture_id"], "prometheus_url": base, "eval_time": manifest["eval_time"],
            "data_dir": str(destination), "verified_interface_series": verified, "scraping_disabled": True}
    write_json(root / "current.json", info)
    print(json.dumps(info, indent=2))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up"); sub.add_parser("down"); sub.add_parser("verify"); sub.add_parser("status")
    sub.add_parser("targets")
    sub.add_parser("preflight")
    collect_parser = sub.add_parser("collect")
    collect_parser.add_argument("--mode", choices=("smoke", "dataset"), default="dataset")
    collect_parser.add_argument("--name")
    rep = sub.add_parser("replay"); rep.add_argument("--capture-dir", required=True); rep.add_argument("--port", type=int, default=9091)
    run = sub.add_parser("traffic"); run.add_argument("--duration", type=int, default=60); run.add_argument("--rate", default="2M")
    cap = sub.add_parser("capture"); cap.add_argument("--history", type=int, default=3660); cap.add_argument("--name"); cap.add_argument("--no-snapshot", action="store_true"); cap.add_argument("--require-one-hour", action="store_true")
    cap.add_argument("--start", type=float); cap.add_argument("--end", type=float)
    cap.add_argument("--from-run", help="Reuse timestamps and logs from runtime/NAME.run; do not rerun traffic")
    args = parser.parse_args()
    if args.command == "up":
        if sys.platform != "linux":
            raise RuntimeError("Run the SNMP lab on Linux, not Windows Docker Desktop")
        compose("up", "-d", "--build", "--force-recreate")
        wait_for(lambda: query_checks()["passed"], 180, "four SNMP targets and all 90 interface series")
        print("Lab ready. Prometheus:", PROM_URL)
    elif args.command == "down":
        compose("down")
    elif args.command in {"verify", "status"}:
        result = query_checks()
        print(json.dumps(result, ensure_ascii=False, indent=2)); return 0 if result["passed"] else 1
    elif args.command == "targets":
        print(json.dumps(prom("targets"), ensure_ascii=False, indent=2))
    elif args.command == "traffic":
        run_traffic(args)
    elif args.command == "capture":
        capture(args)
    elif args.command == "replay":
        replay(args)
    elif args.command in {"collect", "preflight"}:
        if sys.platform != "linux":
            raise RuntimeError("Run preflight/collection on Linux with Docker Engine")
        try:
            from . import collection
        except ImportError:
            import collection
        if args.command == "collect":
            collection.collect(args, sys.modules[__name__])
        else:
            collection.preflight(sys.modules[__name__])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted. Inspect runtime logs and verify the lab before continuing.", file=sys.stderr); raise SystemExit(130)
    except (RuntimeError, OSError, subprocess.SubprocessError, KeyError, ValueError) as exc:
        print("ERROR:", exc, file=sys.stderr); raise SystemExit(1)
