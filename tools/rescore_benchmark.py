"""Recheck exported predictions against the replay API without invoking any model."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.exact_match import compare_results
from nl2promql.common import file_hash, fingerprint, read_json, write_json
from nl2promql.executor import PrometheusClient
from nl2promql.verification import verify_replay


def rescore(bundle, capture, prometheus_url, output):
    bundle = Path(bundle)
    index = read_json(bundle / "bundle.json")
    for name, expected in index["files_sha256"].items():
        if file_hash(bundle / name) != expected:
            raise ValueError("Evidence file hash differs: " + name)
    summary = read_json(bundle / "summary.json")
    client = PrometheusClient(prometheus_url)
    _, manifest, preflight = verify_replay(capture, client)
    if summary["eval_time"] != manifest["eval_time"]:
        raise ValueError("Evidence and capture use different eval_time")
    if summary["capture_manifest_sha256"] != fingerprint(manifest):
        raise ValueError("Evidence and capture have different provenance")
    cache, differences, count = {}, [], 0
    def query(expression):
        if expression not in cache:
            cache[expression] = client.query(expression, manifest["eval_time"])
        return cache[expression]
    for line in (bundle / "results.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        gold = query(row["gold_query"])
        for stage, query_key, executed_key, match_key in (
                ("initial", "initial_query", "initial_executed", "initial_match"),
                ("final", "predicted_query", "final_executed", "matched")):
            # A rejected/failed generation had no executed result in the original pipeline.
            matched = row[executed_key] and compare_results(gold, query(row[query_key]), row["epsilon_abs"]).matched
            if bool(matched) != row[match_key]:
                differences.append({"id": row["id"], "mode": row["mode"], "stage": stage})
        count += 1
    if count != index["rows"]:
        raise ValueError("Evidence row count differs from bundle")
    report = {"passed": not differences, "rows": count, "differences": differences,
              "model_calls": 0, "unique_queries": len(cache), "preflight": preflight}
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = rescore(args.bundle, args.capture_dir, args.prometheus_url, args.output)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] else 2)
