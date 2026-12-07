"""Check the 100-question contract against the versioned frozen schema, without a TSDB."""
from collections import Counter
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.benchmark import load_cases
from nl2promql.common import ROOT, file_hash, normalize, read_json
from nl2promql.generator import UNITS
from nl2promql.schema import SchemaRegistry
from nl2promql.validation import validate_query


def check():
    reference = read_json(ROOT / "data/capture_reference.json")
    question_lock = read_json(ROOT / "data/questions/lock.json")
    if file_hash(ROOT / "data/capture_reference.json") != question_lock["capture_reference_sha256"]:
        raise ValueError("Capture reference changed since the question freeze")
    path = ROOT / "data/schema.datasetfnl.json"
    if file_hash(path) != reference["schema_file_sha256"]:
        raise ValueError("Versioned schema differs from the original capture schema")
    registry = SchemaRegistry.load(path)
    if registry.digest != reference["schema_semantic_sha256"]:
        raise ValueError("Schema semantic digest differs from capture reference")
    seen_ids, seen_questions, total = set(), set(), 0
    counts = {}
    for split, expected in (("development", 4), ("test", 16)):
        question_path = ROOT / "data/questions" / (split + ".jsonl")
        if file_hash(question_path) != question_lock[split + "_sha256"]:
            raise ValueError("Questions changed since their freeze: " + split)
        cases = load_cases(question_path)
        levels = Counter(r["level"] for r in cases)
        if any(levels[level] != expected for level in ("L1", "L2", "L3", "L4", "L5")):
            raise ValueError("Wrong level distribution in " + split)
        for row in cases:
            if row["id"] in seen_ids or normalize(row["question"]) in seen_questions:
                raise ValueError("Duplicate question or ID: " + row["id"])
            seen_ids.add(row["id"])
            seen_questions.add(normalize(row["question"]))
            if row.get("split") != split or row.get("eval_time") != reference["eval_time"]:
                raise ValueError("Split or fixed evaluation time differs: " + row["id"])
            if row.get("capture_id") != reference["capture_id"] or row.get("schema_version") != reference["schema_version"]:
                raise ValueError("Capture ID or schema version differs: " + row["id"])
            if row.get("schema_sha256") != registry.digest or row.get("expected_unit") not in UNITS:
                raise ValueError("Question schema/unit differs: " + row["id"])
            if row.get("review_status") not in {"technically_reviewed_gold", "reviewed_gold"}:
                raise ValueError("Unreviewed technical candidate: " + row["id"])
            issues = validate_query(row["gold_query"], registry)
            if issues:
                raise ValueError(row["id"] + ": " + str([i.as_json() for i in issues]))
        total += len(cases)
        counts[split] = dict(sorted(levels.items()))
    return {"offline_contract_passed": True, "questions": total, "counts": counts,
            "observed_metrics": len(registry.available()), "observed_series": len(registry.series),
            "scope": "schema, labels, types and metadata; Prometheus execution and human review are separate checks"}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
