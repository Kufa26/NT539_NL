"""Describe failed predictions and structural differences; these are review signals, not diagnoses."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import file_hash, read_json
from nl2promql.validation import GROUPS, TOKEN, selectors


def features(query):
    tokens = [t for t in TOKEN.findall(query) if not t.isspace()]
    # Mask literals so quoted metric/function words cannot be mistaken for syntax.
    text = " ".join('"literal"' if t[0] in {'"', "'", "`"} else t for t in tokens)
    try:
        parsed = selectors(query)
        metrics = sorted({name for name, _ in parsed})
        selected = sorted({(name, tuple(sorted(matchers))) for name, matchers in parsed})
        selector_error = None
    except ValueError as exc:
        metrics, selected, selector_error = None, None, str(exc)
    calls = sorted(set(re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", text)) - GROUPS)
    aggregates = sorted(set(tokens) & {"sum", "avg", "min", "max", "count", "stddev", "stdvar",
                                       "topk", "bottomk", "count_values", "quantile", "group"})
    groups = sorted((kind, tuple(sorted(label.strip() for label in labels.split(",") if label.strip())))
                    for kind, labels in re.findall(r"\b(by|without|on|ignoring|group_left|group_right)\s*\(([^)]*)\)", text))
    return {"metrics": metrics, "selectors": selected, "windows": sorted(set(re.findall(r"\[([^]]+)\]", text))),
            "calls": calls, "aggregations": aggregates, "groups": groups, "selector_extraction_error": selector_error}


def analyze(bundle, output):
    bundle = Path(bundle)
    index = read_json(bundle / "bundle.json")
    for name, expected in index["files_sha256"].items():
        if file_hash(bundle / name) != expected:
            raise ValueError("Changed evidence: " + name)
    records, modes = [], {}
    for line in (bundle / "results.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        stats = modes.setdefault(row["mode"], {"total": 0, "failed_ex": 0, "successful_execution_wrong_ex": 0,
                                              "matched_ex_wrong_unit": 0, "failed_status": Counter(),
                                              "pipeline_error_categories": Counter(), "structural_signals": Counter()})
        stats["total"] += 1
        stats["matched_ex_wrong_unit"] += row["matched"] and not row["unit_match"]
        if row["matched"]:
            continue
        stats["failed_ex"] += 1
        stats["successful_execution_wrong_ex"] += row["status"] == "success"
        stats["failed_status"][row["status"]] += 1
        error = (row.get("error") or {}).get("category")
        if error:
            stats["pipeline_error_categories"][error] += 1
        signals = []
        expected, actual = features(row["gold_query"]), features(row["predicted_query"])
        if not row["predicted_query"]:
            signals.append("no_final_query")
        elif actual["selector_extraction_error"]:
            signals.append("selector_extraction_failed")
        else:
            for key in ("metrics", "selectors", "windows", "calls", "aggregations", "groups"):
                if expected[key] != actual[key]:
                    signals.append("different_" + key)
        if not row["unit_match"]:
            signals.append("different_unit")
        if not signals:
            signals.append("other_difference_requires_review")
        stats["structural_signals"].update(signals)
        records.append({"id": row["id"], "mode": row["mode"], "status": row["status"],
                        "pipeline_error_category": error, "signals": signals,
                        "gold_features": expected, "prediction_features": actual,
                        "interpretation": "candidate structural differences; manual semantic diagnosis pending"})
    report = {"kind": "posthoc_structural_review_signals_not_human_error_labels", "modes": modes,
              "evidence_results_sha256": file_hash(bundle / "results.jsonl"), "records": records,
              "limits": "Different structure is not proof of semantic error; equivalent PromQL can differ. "
                        "Counts overlap, cover failed EX cases, and are not causal attributions. "
                        "No generator, prompts or benchmark scores are changed."}
    Path(output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    return {"modes": modes, "review_records": len(records), "kind": report["kind"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.bundle, args.output), indent=2))
