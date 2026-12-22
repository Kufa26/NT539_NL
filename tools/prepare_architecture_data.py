"""Export development gold to matched causal and encoder-decoder SFT records."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import ROOT, file_hash, fingerprint, read_json
from nl2promql.schema import SchemaRegistry
from nl2promql.validation import validate_query


SYSTEM_INSTRUCTION = (
    "Translate the monitoring question into exactly one PromQL query. Use only metrics "
    "and labels allowed by the supplied observed schema. Preserve every requested entity, "
    "direction, time window, unit, condition, aggregation and grouping. Do not broaden or "
    "change the question. Do not substitute generic interface errors for CRC, interface "
    "discards for end-to-end packet loss, or nominal speed for shaped throughput. Output "
    "only the PromQL expression, without explanation, Markdown fences or JSON. The "
    "evaluator supplies a fixed snapshot timestamp separately."
)


def build_schema_context(document):
    """Create one deterministic, observed-only schema prompt shared by both models."""
    registry = SchemaRegistry(document)
    metrics = registry.available()
    if not metrics:
        raise ValueError("Schema has no observed metrics allowed for natural-language queries")
    lines = ["Observed schema version " + registry.version + ". Only the following metrics and labels may be used."]
    status_codes = document.get("status_codes", {})
    if status_codes:
        lines.append("IF-MIB operational states: " + ", ".join(
            str(code) + "=" + str(name) for code, name in sorted(status_codes.items(), key=lambda item: int(item[0]))))
    for name in sorted(metrics):
        metric = metrics[name]
        labels = set(metric.get("labels", []))
        label_values = metric.get("label_values", {})
        if "job" in label_values:
            labels.add("job")
        if "instance" in labels:
            labels.remove("instance")
        label_text = []
        for label in sorted(labels):
            values = label_values.get(label)
            if isinstance(values, list):
                allowed = ", ".join(json.dumps(value, ensure_ascii=False) for value in sorted(values, key=str))
                label_text.append(label + " in [" + allowed + "]")
            else:
                label_text.append(label)
        detail = "%s (%s, unit %s; labels: %s)" % (
            name, metric.get("type", "unknown"), metric.get("unit", "unknown"), "; ".join(label_text) or "none")
        aliases = metric.get("aliases_vi", [])
        description = metric.get("description_vi", metric.get("description", ""))
        if aliases:
            detail += "; Vietnamese aliases: " + ", ".join(str(alias) for alias in aliases)
        if description:
            detail += "; " + str(description)
        scope = metric.get("scope")
        if scope:
            detail += "; scope: " + str(scope)
        lines.append("- " + detail)
    limitations = document.get("limitations", [])
    if limitations:
        lines.append("Schema limitations: " + " ".join(str(item) for item in limitations))
    return "\n".join(lines), registry


def _review_state(rows, allow_provisional):
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Every development question must be a JSON object")
    states = {row.get("review_status") for row in rows}
    if states == {"reviewed_gold"}:
        for row in rows:
            reviewers = row.get("human_reviewers")
            names = ({name.strip() for name in reviewers if isinstance(name, str) and name.strip()}
                     if isinstance(reviewers, list) else set())
            if len(names) < 2:
                raise ValueError("reviewed_gold rows require at least two distinct named human reviewers")
        return {"status": "reviewed_gold", "provisional_override_used": False}
    if states == {"technically_reviewed_gold"}:
        if not allow_provisional:
            raise ValueError("Gold is not independently reviewed; pass --allow-provisional-gold only for a pilot")
        return {"status": "technically_reviewed_gold", "provisional_override_used": True}
    raise ValueError("Input must contain only technically_reviewed_gold or independently reviewed_gold rows")


def prepare_records(rows, registry, schema_context, allow_provisional=False):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Development input must contain at least one question")
    review = _review_state(rows, allow_provisional)
    ids, chat_rows, text_rows = set(), [], []
    evaluation_times = set()
    capture_ids = set()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError("Question row %d must be a JSON object" % index)
        question_id = row.get("id")
        question = row.get("question")
        query = row.get("gold_query")
        if not isinstance(question_id, str) or not question_id.strip() or question_id in ids:
            raise ValueError("Question row %d has a missing or duplicate id" % index)
        ids.add(question_id)
        if row.get("split") != "development":
            raise ValueError("Only split=development may be exported for training")
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question %s has no natural-language question" % question_id)
        if not isinstance(query, str) or not query.strip() or "\n" in query or "\r" in query:
            raise ValueError("Question %s must have one single-line gold PromQL target" % question_id)
        if row.get("schema_version") != registry.version or row.get("schema_sha256") != registry.digest:
            raise ValueError("Question %s uses a different schema version or digest" % question_id)
        eval_time = row.get("eval_time")
        if isinstance(eval_time, bool) or not isinstance(eval_time, (int, float)):
            raise ValueError("Question %s has an invalid evaluation timestamp" % question_id)
        evaluation_times.add(eval_time)
        if row.get("capture_id"):
            capture_ids.add(row["capture_id"])
        issues = validate_query(query, registry)
        if issues:
            raise ValueError("Question %s has a gold query outside the observed schema: %s" % (question_id, issues[0].message))
        # Keep the two architectures on exactly the same text instruction/context.
        user_content = "OBSERVED SCHEMA\n" + schema_context + "\n\nQUESTION\n" + question.strip()
        text_input = SYSTEM_INSTRUCTION + "\n\n" + user_content + "\n\nPROMQL:"
        chat_rows.append({"id": question_id, "messages": [
            {"role": "system", "content": SYSTEM_INSTRUCTION},
            {"role": "user", "content": user_content},
            {"role": "assistant", "content": query.strip()},
        ]})
        text_rows.append({"id": question_id, "input": text_input, "target": query.strip()})
    if len(evaluation_times) != 1:
        raise ValueError("All training questions must use the same fixed evaluation timestamp")
    if len(capture_ids) > 1:
        raise ValueError("Training questions must refer to one capture")
    return chat_rows, text_rows, review


def _jsonl(rows):
    return "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows)


def export(input_path, schema_path, output_dir, allow_provisional=False):
    input_path = Path(input_path).resolve()
    schema_path = Path(schema_path).resolve()
    output_dir = Path(output_dir).resolve()
    source_rows = []
    for line_number, line in enumerate(input_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            raise ValueError("Blank line in question file at line %d" % line_number)
        try:
            source_rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON at question line %d: %s" % (line_number, exc)) from exc
    schema_document = read_json(schema_path)
    schema_context, registry = build_schema_context(schema_document)
    chat_rows, text_rows, review = prepare_records(source_rows, registry, schema_context, allow_provisional)
    chat_bytes = _jsonl(chat_rows).encode("utf-8")
    text_bytes = _jsonl(text_rows).encode("utf-8")
    outputs = {"qwen2_5_3b_chat_sft.jsonl": chat_bytes, "mt5_base_text2text_sft.jsonl": text_bytes}
    manifest_path = output_dir / "manifest.json"
    all_paths = [output_dir / name for name in outputs] + [manifest_path]
    existing = [str(path) for path in all_paths if path.exists()]
    if existing:
        raise FileExistsError("Refusing to overwrite architecture training data: " + ", ".join(existing))
    manifest = {
        "experiment": "cross_architecture_promql_sft",
        "source_split": "development",
        "example_count": len(source_rows),
        "example_ids": [row["id"] for row in source_rows],
        "source_file": str(input_path),
        "source_sha256": file_hash(input_path),
        "schema_file": str(schema_path),
        "schema_sha256": registry.digest,
        "schema_version": registry.version,
        "review": review,
        "prompt_sha256": {"system": fingerprint(SYSTEM_INSTRUCTION), "user_schema": fingerprint(schema_context)},
        "targets_validated_against_observed_schema": True,
        "outputs": {name: {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
                    for name, content in outputs.items()},
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for name, content in outputs.items():
            path = output_dir / name
            path.write_bytes(content)
            written.append(path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        written.append(manifest_path)
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/questions/development.jsonl")
    parser.add_argument("--schema", type=Path, default=ROOT / "data/schema.datasetfnl.json")
    parser.add_argument("--output-dir", type=Path,
                        default=ROOT / "nl_lab/runtime/architecture_comparison/training_data")
    parser.add_argument("--allow-provisional-gold", action="store_true",
                        help="Explicitly allow technically checked but not independently reviewed gold for a pilot")
    args = parser.parse_args(argv)
    try:
        manifest = export(args.input, args.schema, args.output_dir, args.allow_provisional_gold)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"passed": True, "output_dir": str(args.output_dir.resolve()),
                      "example_count": manifest["example_count"], "review": manifest["review"],
                      "outputs": manifest["outputs"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
