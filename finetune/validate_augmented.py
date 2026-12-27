"""Validate augmented intent JSONL without invoking the semantic parser."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nl2promql.schema import SchemaRegistry
from nl2promql.validation import validate_query
from nl2promql_v4.compiler import compile_intent
from nl2promql_v4.intent import INTENT_SCHEMA, Intent


REGISTRY = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")


def validate(path: Path) -> dict:
    errors = []
    count = 0
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        count += 1
        try:
            row = json.loads(line)
            messages = row["messages"]
            if [message.get("role") for message in messages] != ["system", "user", "assistant"]:
                raise ValueError("expected system/user/assistant messages")
            value = json.loads(messages[2]["content"])
            intent = Intent.from_json(value)
            if set(value) != set(INTENT_SCHEMA["required"]):
                raise ValueError("intent fields differ from frozen intent schema")
            if intent.needs_clarification:
                if not intent.message.strip():
                    raise ValueError("refusal intent needs a message")
            else:
                generation = compile_intent(intent, REGISTRY)
                if generation.needs_clarification:
                    raise ValueError("compiler requested clarification")
                issues = validate_query(generation.query, REGISTRY)
                if issues:
                    raise ValueError("validator rejected query: " + issues[0].message)
        except Exception as exc:
            errors.append({"line": line_number, "error": str(exc)})
    return {"file": str(path), "count": count, "valid": not errors, "errors": errors[:100]}


if __name__ == "__main__":
    paths = [Path(value) for value in sys.argv[1:]] or [
        ROOT / "finetune/data/train.jsonl",
        ROOT / "finetune/data/val.jsonl",
    ]
    results = [validate(path) for path in paths]
    print(json.dumps({"schema_sha256": REGISTRY.digest, "results": results}, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(result["valid"] for result in results) else 1)
