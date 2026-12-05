"""Load a few related development candidates; never claim these are reviewed gold."""
from pathlib import Path

from .common import read_json
from .schema import SYNONYMS
from .validation import validate_query


def select_examples(path, metric_names, limit=3, registry=None):
    document = read_json(path)
    questions = document.get("questions", [])
    if document.get("status") != "development_candidates_not_reviewed_gold":
        raise ValueError("Expected explicitly marked unreviewed development candidates")
    chosen = []
    for item in questions:
        metrics = [name for name in metric_names if name in item.get("promql", "")]
        if not metrics or (registry is not None and validate_query(item.get("promql", ""), registry)):
            continue
        chosen.append(({"question": item["question"], "query": item["promql"], "unit": item.get("unit", "unknown"),
                        "review_status": document["status"]}, len(metrics)))
    chosen.sort(key=lambda pair: (-pair[1], pair[0]["question"]))
    return [item for item, _ in chosen[:limit]]
