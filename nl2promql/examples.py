"""Development-only few-shot selection with leave-one-question-out evaluation."""
import json
from pathlib import Path
import re

from .common import normalize, read_json
from .validation import validate_query


def load_examples(path, registry=None):
    path = Path(path)
    if path.suffix == ".jsonl":
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    else:
        doc = read_json(path)
        rows = [{**r, "split": "development", "gold_query": r.get("promql"),
                 "expected_unit": r.get("unit"), "review_status": doc.get("status")} for r in doc.get("questions", [])]
    examples = []
    for row in rows:
        if row.get("split") != "development":
            raise ValueError("Few-shot source must contain development questions only")
        if row.get("review_status") not in {"technically_reviewed_gold", "reviewed_gold"}:
            raise ValueError("Few-shot requires technically reviewed development gold")
        query = row.get("gold_query", "")
        if registry is not None and validate_query(query, registry):
            raise ValueError("Development example conflicts with schema: " + str(row.get("id")))
        examples.append({"id": row.get("id"), "question": row["question"], "query": query,
                         "unit": row.get("expected_unit", "unknown"), "review_status": row["review_status"],
                         "split": "development", "family": row.get("family")})
    return examples


def rank_examples(examples, metric_names, question="", limit=3, exclude_id=None):
    scored = []
    words = set(re.findall(r"\w+", normalize(question)))
    for row in examples:
        if row.get("split", "development") != "development":
            raise ValueError("Test questions cannot be few-shot examples")
        if (exclude_id is not None and row.get("id") == exclude_id) or normalize(row["question"]) == normalize(question):
            continue
        matches = sum(name in row["query"] for name in metric_names)
        if not matches:
            continue
        overlap = len(words & set(re.findall(r"\w+", normalize(row["question"]))))
        # Lexical question relevance comes first; counting metrics alone favors complex,
        # unrelated utilization examples for every simple rate question.
        scored.append((overlap, matches, row))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]["question"]))
    return [r for _, _, r in scored[:limit]]


def select_examples(path, metric_names, limit=3, registry=None, question="", exclude_id=None):
    return rank_examples(load_examples(path, registry), metric_names, question, limit, exclude_id)
