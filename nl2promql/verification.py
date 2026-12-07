"""Fail early against immutable capture hashes and a scrape-free replay API."""
from pathlib import Path

from .capture import load_capture
from .common import file_hash, read_json


def verify_capture(directory):
    root = Path(directory).resolve()
    registry, manifest = load_capture(root)
    files = manifest.get("files_sha256", {})
    if not files:
        raise ValueError("Capture has no file inventory")
    for name, expected in files.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing or unsafe capture file: " + name)
        if file_hash(path) != expected:
            raise ValueError("Capture hash mismatch: " + name)
    return registry, manifest, {"verified_files": len(files), "manifest_sha256": file_hash(root / "manifest.json"),
                                "schema_file_sha256": file_hash(root / "schema.json")}


def verify_replay(directory, prometheus):
    registry, manifest, report = verify_capture(directory)
    build = prometheus.build_info()
    expected_version = manifest.get("prometheus_build", {}).get("version")
    if expected_version and build.get("version") != expected_version:
        raise ValueError("Replay Prometheus version differs from capture: " + str(expected_version))
    targets = prometheus._request("/api/v1/targets")
    if not isinstance(targets, dict) or targets.get("activeTargets") or targets.get("droppedTargets"):
        raise ValueError("Replay must have scraping disabled and no targets")
    # Compare every interface value, label, and timestamp against collection's frozen reference.
    reference = read_json(Path(directory) / "reference_result.json")
    names = sorted({row["metric"]["__name__"] for row in reference["result"]})
    expression = '{__name__=~"%s",job="nl_lab"}' % "|".join(names)
    observed = prometheus.query(expression, manifest["eval_time"])
    def canonical(data):
        if data.get("resultType") != "vector":
            raise ValueError("Replay reference must be an instant vector")
        return sorted((tuple(sorted(r["metric"].items())), tuple(r["value"])) for r in data["result"])
    if not reference.get("result") or canonical(reference) != canonical(observed):
        raise ValueError("Replay differs from frozen reference at manifest.eval_time")
    history_minimum = {}
    if not manifest.get("one_hour_history_available"):
        raise ValueError("Capture does not certify one-hour history")
    for name in registry.available():
        # Match the frozen inventory at t_eval as well as the IF-MIB reference.
        latest = prometheus.query(name, manifest["eval_time"])
        identities = {tuple(sorted(row["metric"].items())) for row in latest["result"]}
        expected = {tuple(sorted(row.items())) for row in registry.series if row.get("__name__") == name}
        if identities != expected:
            raise ValueError("Replay inventory differs from frozen schema for " + name)
        counts = prometheus.query("count_over_time(%s[1h])" % name, manifest["eval_time"])
        if len(counts["result"]) != len(expected):
            raise ValueError("Replay is missing hour-window series for " + name)
        history_minimum[name] = min(float(row["value"][1]) for row in counts["result"])
        if history_minimum[name] < 2:
            raise ValueError("Replay has too few samples for rate/increase: " + name)
    report.update(capture_id=manifest["capture_id"], eval_time=manifest["eval_time"], prometheus_build=build,
                  scraping_disabled=True, verified_interface_series=len(observed["result"]),
                  schema_sha256=registry.digest, samples_last_hour_minimum=history_minimum)
    return registry, manifest, report
