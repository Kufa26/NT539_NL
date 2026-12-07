"""Export small benchmark evidence for Git; full model traces stay in runtime."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import file_hash, read_json, write_json


def export(source, output):
    source, output = Path(source), Path(output)
    manifest = read_json(source / "run_manifest.json")
    if manifest["status"] != "complete" or not read_json(source / "audit.json")["passed"]:
        raise ValueError("Only completed audited runs can be exported")
    output.mkdir(parents=True, exist_ok=False)
    compact = []
    for mode in manifest["config"]["modes"]:
        path = source / (mode + ".jsonl")
        if file_hash(path) != manifest["outputs_sha256"][path.name]:
            raise ValueError("Changed source output: " + mode)
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            prediction = row["prediction"]
            attempts = prediction.get("attempts", [])
            first, last = (attempts[0], attempts[-1]) if attempts else ({}, {})
            record = {k: row.get(k) for k in ("id", "level", "mode", "eval_time", "question", "gold_query",
                                              "predicted_query", "epsilon_abs", "initial_match", "matched", "unit_match", "expected_unit")}
            record.update(initial_query=first.get("generation", {}).get("query", ""),
                          initial_executed="result" in first, final_executed="result" in last,
                          status=prediction["status"], error=prediction.get("error"), unit=prediction.get("unit"),
                          attempts=len(attempts), repairs=prediction.get("repairs", 0),
                          source_record_sha256=row["record_sha256"])
            compact.append(record)
    with (output / "results.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for record in compact:
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    for name in ("summary.json", "run_manifest.json", "audit.json", "REPORT.md"):
        # Git must preserve the same bytes on Linux and Windows for bundle checksums.
        (output / name).write_text((source / name).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    with (output / "error_review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ["id", "level", "mode", "question", "gold_query", "predicted_query", "category", "human_annotation"]
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in compact:
            if not row["matched"]:
                writer.writerow({**{key: row[key] for key in fields if key in row},
                                 "category": (row.get("error") or {}).get("category") or
                                     ("unsupported_question" if row["status"] == "needs_clarification" else "semantic_review_pending"),
                                 "human_annotation": ""})
    write_json(output / "bundle.json", {"kind": "compact_benchmark_evidence", "rows": len(compact),
               "files_sha256": {p.name: file_hash(p) for p in output.iterdir() if p.is_file()},
               "raw_trace_policy": "Full model responses, token timings, attempts and query results remain in original runtime run",
               "capture_policy": "Original capture unchanged; not bundled"})
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(export(args.source, args.output))
