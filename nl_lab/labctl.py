#!/usr/bin/env python3
"""Linux control utility for the proposal-faithful SNMP/Prometheus lab."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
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
    if value.get("status") == "error":
        raise RuntimeError("Prometheus: " + value.get("error", "API error"))
    return value


class Prometheus:
    def __init__(self, url):
        self.url = url

    def api(self, path, params=None, method=None):
        return request_json(self.url, "/api/v1/" + path, params=params, method=method)

    def query(self, expression, timestamp):
        return self.api("query", {"query": expression, "time": timestamp, "timeout": "60s"})["data"]


def export_raw(prometheus, selector, start, end, destination, chunk_seconds=1800):
    """Export native Prometheus samples for compatibility with the NL capture API."""
    if end <= start:
        raise ValueError("end must be after start")
    rows, coverage, sample_count = [], {}, 0
    cursor = start
    while cursor < end:
        stop = min(end, cursor + chunk_seconds)
        query = selector + "[" + str(max(1, round((stop - cursor) * 1000))) + "ms]"
        data = prometheus.query(query, stop)
        for row in data.get("result", []):
            points = [[t, value] for t, value in row.get("values", []) if start <= t <= end]
            if not points:
                continue
            labels = row["metric"]
            Path(destination).open("a", encoding="utf-8").close() if not Path(destination).exists() else None
            with Path(destination).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"labels": labels, "values": points}) + "\n")
            key = tuple(sorted(labels.items()))
            item = coverage.setdefault(key, {"labels": labels, "first_sample_at": points[0][0],
                                             "last_sample_at": points[-1][0], "sample_count": 0,
                                             "samples_in_last_hour": 0})
            item["first_sample_at"] = min(item["first_sample_at"], points[0][0])
            item["last_sample_at"] = max(item["last_sample_at"], points[-1][0])
            item["sample_count"] += len(points)
            item["samples_in_last_hour"] += sum(t >= end - 3600 for t, _ in points)
            sample_count += len(points)
        cursor = stop
    return {"sample_count": sample_count, "series_chunks": len(coverage),
            "series_coverage": list(coverage.values())}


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
    if data.get("status") == "error":
        raise RuntimeError(data.get("error", "Prometheus API error"))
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


def query_checks():
    targets = query('up{job="nl_lab"}')
    interfaces = query('count(ifHCInOctets{job="nl_lab"})')
    by_metric = query('count by (__name__) ({job="nl_lab"})')
    metric_counts = {row.get("metric", {}).get("__name__"): int(float(row["value"][1]))
                     for row in by_metric.get("result", []) if row.get("metric", {}).get("__name__")}
    required_counts = {name: metric_counts.get(name, 0) for name in REQUIRED_INTERFACE_METRICS}
    return {
        "target_up": targets,
        "interface_series": interfaces,
        "required_interface_metric_counts": required_counts,
        "passed": targets["resultType"] == "vector" and len(targets["result"]) == 4
        and all(float(row["value"][1]) == 1 for row in targets["result"])
        and interfaces["resultType"] == "vector" and len(interfaces["result"]) == 1
        and float(interfaces["result"][0]["value"][1]) >= 8
        and all(count >= 8 for count in required_counts.values()),
    }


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


def capture(args):
    RUNTIME.mkdir(exist_ok=True)
    name = args.name or datetime.now(timezone.utc).strftime("capture_%Y%m%dT%H%M%SZ")
    destination = RUNTIME / name
    if destination.exists():
        raise RuntimeError("Capture already exists: " + str(destination))
    end = time.time()
    start = end - args.history
    selector = '{job=~"nl_lab|nl_lab_resources"}'
    series = prom("series", {"match[]": selector, "start": start, "end": end})["data"]
    metadata = prom("metadata", {"limit": 1000})["data"]
    schema = make_schema(series, metadata, start, end)
    destination.mkdir()
    (destination / "schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "prometheus_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raw_info = export_raw(Prometheus(PROM_URL), selector, start, end, destination / "series.jsonl")
    # A smoke capture may be marked complete while still containing less than
    # one hour of history. Keep that quality claim separate from collection
    # success so the evaluator can reject smoke data safely.
    latest_first_sample = max((item["first_sample_at"] for item in raw_info["series_coverage"]), default=start)
    history_coverage_seconds = max(0.0, end - latest_first_sample)
    one_hour_history_available = history_coverage_seconds >= 3600
    checks = query_checks()
    (destination / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.require_one_hour and (not checks["passed"] or not one_hour_history_available):
        shutil.rmtree(destination, ignore_errors=True)
        raise RuntimeError("Capture quality gate failed: checks_passed=%s, one_hour_history_available=%s"
                           % (checks["passed"], one_hour_history_available))
    manifest = {"capture_id": name, "status": "complete", "checks_passed": checks["passed"],
                "created_at": datetime.now(timezone.utc).isoformat(), "start_time": start, "end_time": end,
                "eval_time": end, "history_coverage_seconds": round(history_coverage_seconds, 3),
                "one_hour_history_available": one_hour_history_available,
                "history_seconds": args.history, "schema_source": "Prometheus /api/v1/series + /metadata",
                "source_sha256": source_hashes(), "official_metric_count": sum(x["observed_in_capture"] for x in schema["metrics"]),
                "series_count": len(schema["series_inventory"]), "notes": "Inspect schema.json before writing gold queries."}
    if not args.no_snapshot:
        snapshot = prom("admin/tsdb/snapshot", {"skip_head": "false"}, method="POST")["data"]["name"]
        snapshot_dir = destination / "snapshot"
        snapshot_dir.mkdir()
        compose("cp", "prometheus:/prometheus/snapshots/" + snapshot + "/.", str(snapshot_dir))
        manifest["snapshot"] = {"name": snapshot, "includes_head": True}
    manifest["files_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.iterdir() if p.is_file()}
    (destination / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def run_traffic(args):
    duration = str(args.duration)
    command = ["exec", "-T", "host-h1", "iperf3", "-4", "-c", "10.10.2.2", "-u", "-b", args.rate,
               "-t", duration, "-J"]
    subprocess.run(COMPOSE + command, cwd=ROOT, check=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up"); sub.add_parser("down"); sub.add_parser("verify"); sub.add_parser("status")
    sub.add_parser("targets")
    run = sub.add_parser("traffic"); run.add_argument("--duration", type=int, default=60); run.add_argument("--rate", default="2M")
    cap = sub.add_parser("capture"); cap.add_argument("--history", type=int, default=3600); cap.add_argument("--name"); cap.add_argument("--no-snapshot", action="store_true"); cap.add_argument("--require-one-hour", action="store_true")
    args = parser.parse_args()
    if args.command == "up":
        if sys.platform != "linux":
            raise RuntimeError("Run the SNMP lab on Linux, not Windows Docker Desktop")
        compose("up", "-d", "--build")
        wait_for(lambda: prom("targets") if False else query_checks()["passed"], 180, "four SNMP targets")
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


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError, KeyError, ValueError) as exc:
        print("ERROR:", exc, file=sys.stderr); raise SystemExit(1)
