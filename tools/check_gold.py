"""Execute and archive gold answers on the verified replay; never runs lab traffic."""
import argparse
from collections import Counter
import json
import math
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.benchmark import load_cases
from nl2promql.common import file_hash, fingerprint, write_json
from nl2promql.executor import PrometheusClient
from nl2promql.generator import UNITS
from nl2promql.validation import validate_query
from nl2promql.verification import verify_replay


def check_gold(capture, inputs, output, prometheus_url):
    client = PrometheusClient(prometheus_url)
    registry, manifest, preflight = verify_replay(capture, client)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    rows, failures, seen = [], [], set()
    for source in inputs:
        for case in load_cases(source):
            try:
                if case["id"] in seen:
                    raise ValueError("Duplicate ID across splits")
                seen.add(case["id"])
                if case.get("eval_time") != manifest["eval_time"]:
                    raise ValueError("Main experiment requires the fixed manifest.eval_time")
                if case.get("schema_sha256") != registry.digest:
                    raise ValueError("Question schema digest differs from capture")
                if case.get("expected_unit") not in UNITS:
                    raise ValueError("Unknown expected unit")
                issues = validate_query(case["gold_query"], registry)
                if issues:
                    raise ValueError(str([i.as_json() for i in issues]))
                result = client.query(case["gold_query"], manifest["eval_time"])
                warnings = list(client.last_api_warnings)
                infos = list(client.last_infos)
                # SNMP uses standard MIB names rather than Prometheus _total suffixes.
                # Accept only this naming heuristic when the frozen schema proves counter type.
                unexpected_infos = []
                for info in infos:
                    match = re.search(r'metric might not be a counter, name does not end in .*: "([A-Za-z0-9_]+)"', info)
                    if not match or registry.metrics.get(match.group(1), {}).get("type") != "counter":
                        unexpected_infos.append(info)
                if warnings or unexpected_infos:
                    raise ValueError("Gold has Prometheus warnings: " + str(warnings))
                repeated = client.query(case["gold_query"], manifest["eval_time"])
                if result != repeated:
                    raise ValueError("Gold is not deterministic at fixed time")
                count = len(result["result"]) if result["resultType"] == "vector" else 1
                values = [r["value"][1] for r in result["result"]] if result["resultType"] == "vector" else [result["result"][1]]
                if any(not math.isfinite(float(v)) for v in values):
                    raise ValueError("Non-finite gold answer requires explicit case review")
                bounds = case.get("expected_result_count")
                if bounds and not bounds[0] <= count <= bounds[1]:
                    raise ValueError("Gold result count outside declared bounds")
                rows.append({"id": case["id"], "level": case["level"], "split": case["split"],
                             "query": case["gold_query"], "eval_time": manifest["eval_time"],
                             "unit": case["expected_unit"], "result": result, "result_count": count,
                             "empty": count == 0, "all_zero": bool(values) and all(float(v) == 0 for v in values),
                             "result_sha256": fingerprint(result), "repeat_identical": True})
                rows[-1]["infos"] = infos
            except (ValueError, RuntimeError) as exc:
                failures.append({"id": case["id"], "error": str(exc)})
    with (output / "answers.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    summary = {"preflight": preflight, "inputs": {Path(p).name: file_hash(p) for p in inputs},
               "executed": len(rows), "failures": failures, "passed": not failures,
               "empty": sum(r["empty"] for r in rows), "all_zero": sum(r["all_zero"] for r in rows),
               "by_split_level": dict(Counter(r["split"] + "/" + r["level"] for r in rows)),
               "human_dual_review": "pending; execution verification is not independent human review"}
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path, nargs="+")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    args = parser.parse_args()
    try:
        result = check_gold(args.capture_dir, args.input, args.output_dir, args.prometheus_url)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["passed"] else 2
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
