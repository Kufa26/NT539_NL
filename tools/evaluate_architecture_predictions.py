"""Compare saved model PromQL predictions with one shared fixed-time dataset."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.exact_match import compare_results
from evaluation.run import PrometheusClient
from nl2promql.common import ROOT, file_hash, fingerprint, read_json
from nl2promql.schema import SchemaRegistry
from nl2promql.validation import validate_query


MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def load_dataset(path, registry):
    rows, seen = [], set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                raise ValueError("Blank dataset row at line %d" % line_number)
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid dataset JSON at line %d: %s" % (line_number, exc)) from exc
            if not isinstance(row, dict):
                raise ValueError("Dataset row %d must be an object" % line_number)
            for key in ("id", "level", "question", "gold_query", "expected_unit"):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError("Dataset row %d requires non-empty %s" % (line_number, key))
            if row["level"] not in {"L1", "L2", "L3", "L4", "L5"}:
                raise ValueError("Dataset row %s has an unsupported level" % row["id"])
            if row["id"] in seen:
                raise ValueError("Duplicate dataset id: " + row["id"])
            seen.add(row["id"])
            if row.get("split") not in {"development", "test", "architecture_test"}:
                raise ValueError("Dataset row %s has unsupported split" % row["id"])
            if row.get("schema_version") != registry.version or row.get("schema_sha256") != registry.digest:
                raise ValueError("Dataset schema differs from evaluator schema: " + row["id"])
            eval_time = row.get("eval_time")
            if (isinstance(eval_time, bool) or not isinstance(eval_time, (int, float))
                    or not math.isfinite(eval_time)):
                raise ValueError("Invalid evaluation timestamp: " + row["id"])
            epsilon = row.get("epsilon_abs")
            if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon < 0:
                raise ValueError("Invalid absolute tolerance: " + row["id"])
            issues = validate_query(row["gold_query"], registry)
            if issues:
                raise ValueError("Gold query violates observed schema for %s: %s" % (row["id"], issues[0].message))
            rows.append(row)
    if not rows:
        raise ValueError("Evaluation dataset is empty")
    if len({row["eval_time"] for row in rows}) != 1:
        raise ValueError("All architectures must share one fixed evaluation timestamp")
    if len({row["split"] for row in rows}) != 1:
        raise ValueError("Do not mix development and test rows in one architecture comparison")
    return rows


def load_predictions(path, cases):
    predictions, seen = {}, set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                raise ValueError("Blank prediction row at line %d" % line_number)
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid prediction JSON at line %d: %s" % (line_number, exc)) from exc
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
                raise ValueError("Prediction row %d requires a non-empty id" % line_number)
            if row["id"] in seen:
                raise ValueError("Duplicate prediction id: " + row["id"])
            seen.add(row["id"])
            if not isinstance(row.get("predicted_query"), str):
                raise ValueError("Prediction %s requires predicted_query as a string" % row["id"])
            if "unit" in row and (not isinstance(row["unit"], str) or not row["unit"].strip()):
                raise ValueError("Prediction unit must be a non-empty string when present: " + row["id"])
            latency = row.get("latency_seconds")
            if latency is not None and (isinstance(latency, bool) or not isinstance(latency, (int, float))
                                        or not math.isfinite(latency) or latency < 0):
                raise ValueError("latency_seconds must be finite and non-negative: " + row["id"])
            for key in ("model_calls", "prompt_tokens", "completion_tokens"):
                metric = row.get(key)
                if metric is not None and (type(metric) is not int or metric < 0):
                    raise ValueError(key + " must be a non-negative integer: " + row["id"])
            predictions[row["id"]] = row
    expected_ids = [case["id"] for case in cases]
    if list(predictions) != expected_ids:
        missing = [question_id for question_id in expected_ids if question_id not in predictions]
        extra = [question_id for question_id in predictions if question_id not in set(expected_ids)]
        if not missing and not extra:
            raise ValueError("Prediction rows must follow the same question order as the shared dataset")
        raise ValueError("Prediction IDs must match the shared dataset. Missing=%s extra=%s" % (missing, extra))
    return predictions


def score_predictions(client, cases, predictions, registry):
    outcomes = []
    for case in cases:
        prediction = predictions[case["id"]]
        query = prediction["predicted_query"].strip()
        row = {"id": case["id"], "level": case["level"], "question": case["question"],
               "split": case["split"], "eval_time": case["eval_time"],
               "gold_query": case["gold_query"], "predicted_query": query,
               "expected_unit": case["expected_unit"], "epsilon_abs": case["epsilon_abs"],
               "gold_result": None, "predicted_result": None,
               "query_schema_valid": False, "matched": False, "unit_checked": "unit" in prediction}
        if "unit" in prediction:
            row["predicted_unit"] = prediction["unit"]
            row["unit_match"] = prediction["unit"] == case["expected_unit"]
        for source_name, output_name in (("latency_seconds", "inference_latency_seconds"),
                                         ("model_calls", "model_calls"),
                                         ("prompt_tokens", "prompt_tokens"),
                                         ("completion_tokens", "completion_tokens")):
            if source_name in prediction:
                row[output_name] = prediction[source_name]
        if not query:
            row.update(status="empty_prediction", error="Model emitted an empty query")
            outcomes.append(row)
            continue
        issues = validate_query(query, registry)
        if issues:
            row.update(status="schema_rejected", error=issues[0].as_json())
            outcomes.append(row)
            continue
        row["query_schema_valid"] = True
        errors = {}
        try:
            row["gold_result"] = client.query(case["gold_query"], case["eval_time"])
        except Exception as exc:
            errors["gold"] = str(exc)[:1000]
        try:
            row["predicted_result"] = client.query(query, case["eval_time"])
        except Exception as exc:
            errors["prediction"] = str(exc)[:1000]
        if errors:
            row.update(status="query_error", errors=errors)
        else:
            comparison = compare_results(row["gold_result"], row["predicted_result"], case["epsilon_abs"])
            row.update(status="scored", matched=comparison.matched, comparison=comparison.as_json())
        outcomes.append(row)
    return outcomes


def summarize(outcomes):
    by_level = defaultdict(lambda: {"total": 0, "matched": 0, "schema_rejected": 0,
                                    "query_errors": 0, "needs_clarification": 0})
    for row in outcomes:
        level = by_level[row["level"]]
        level["total"] += 1
        level["matched"] += int(row["matched"])
        level["schema_rejected"] += int(row["status"] == "schema_rejected")
        level["query_errors"] += int(row["status"] == "query_error")
        level["needs_clarification"] += int(row["status"] == "empty_prediction")
    for values in by_level.values():
        values["ex"] = values["matched"] / values["total"] if values["total"] else 0.0
    count = len(outcomes)
    matched = sum(row["matched"] for row in outcomes)
    latency = [row["inference_latency_seconds"] for row in outcomes if "inference_latency_seconds" in row]
    ordered_latency = sorted(latency)
    p95 = ordered_latency[max(0, math.ceil(len(ordered_latency) * 0.95) - 1)] if ordered_latency else None
    return {"total": count, "matched": matched, "ex": matched / count if count else 0.0,
            "schema_rejected": sum(row["status"] == "schema_rejected" for row in outcomes),
            "query_errors": sum(row["status"] == "query_error" for row in outcomes),
            "needs_clarification": sum(row["status"] == "empty_prediction" for row in outcomes),
            "unit_checked": sum(row["unit_checked"] for row in outcomes),
            "unit_matched": sum(row.get("unit_match", False) for row in outcomes),
            "inference_latency_count": len(latency),
            "inference_latency_mean_seconds": statistics.mean(latency) if latency else None,
            "inference_latency_p95_seconds": p95,
            "model_calls": sum(row.get("model_calls", 0) for row in outcomes),
            "prompt_tokens": sum(row.get("prompt_tokens", 0) for row in outcomes),
            "completion_tokens": sum(row.get("completion_tokens", 0) for row in outcomes),
            "by_level": dict(sorted(by_level.items()))}


def parse_prediction_arg(value):
    if "=" not in value:
        raise argparse.ArgumentTypeError("Predictions must be NAME=PATH")
    name, path = value.split("=", 1)
    name = name.strip()
    if not MODEL_NAME.fullmatch(name) or not path.strip():
        raise argparse.ArgumentTypeError("Predictions must be a safe NAME=PATH with an alphanumeric name")
    return name, Path(path)


def verify_replay_contract(capture_dir, cases, registry, prometheus_url):
    """Require the pinned, scrape-free replay to match the dataset capture and time."""
    if not capture_dir:
        raise ValueError("A verified --capture-dir is required for comparable model scoring")
    parsed = urlsplit(prometheus_url)
    if (parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("Architecture scoring only accepts a localhost Prometheus replay URL")
    from tools.windows_lab import verify_replay
    evidence = verify_replay(capture_dir, prometheus_url.rstrip("/"))
    if evidence.get("schema_sha256") != registry.digest:
        raise ValueError("Verified replay schema does not match the evaluation schema")
    if evidence.get("eval_time") != cases[0]["eval_time"]:
        raise ValueError("Verified replay eval_time does not match the shared dataset")
    dataset_capture_ids = {row.get("capture_id") for row in cases if row.get("capture_id")}
    if dataset_capture_ids and dataset_capture_ids != {evidence.get("capture_id")}:
        raise ValueError("Verified replay capture id does not match the shared dataset")
    return evidence


def evaluate(models, cases, registry, prometheus_url, output_dir, dataset_path, capture_evidence,
             prediction_rows=None):
    if len(models) < 2:
        raise ValueError("Provide at least two model prediction files to compare")
    if len({name for name, _ in models}) != len(models):
        raise ValueError("Model names must be unique")
    if any(not MODEL_NAME.fullmatch(name) for name, _ in models):
        raise ValueError("Model names must contain only letters, digits, underscores or hyphens")
    if prediction_rows is not None and set(prediction_rows) != {name for name, _ in models}:
        raise ValueError("Loaded prediction names do not match the requested model set")
    output_dir = Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError("Output directory already exists; select a new path")
    all_predictions = prediction_rows if prediction_rows is not None else {
        name: load_predictions(path, cases) for name, path in models}
    client = PrometheusClient(prometheus_url)
    all_outcomes = {}
    per_model = {}
    model_sources = {}
    for name, path in models:
        path = Path(path).resolve()
        predictions = all_predictions[name]
        rows = score_predictions(client, cases, predictions, registry)
        summary = summarize(rows)
        per_model[name] = summary
        all_outcomes[name] = rows
        model_sources[name] = {"path": str(path), "sha256": file_hash(path), "prediction_count": len(predictions)}
    output_dir.mkdir(parents=True, exist_ok=False)
    for name, _ in models:
        rows = all_outcomes[name]
        details_path = output_dir / (name + ".jsonl")
        with details_path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    case_split = cases[0]["split"]
    reviewed = all(case.get("review_status") == "reviewed_gold"
                   and isinstance(case.get("human_reviewers"), list)
                   and len({name.strip() for name in case["human_reviewers"]
                            if isinstance(name, str) and name.strip()}) >= 2 for case in cases)
    report = {
        "experiment": "cross_architecture_promql_sft",
        "evaluation_status": "reviewed" if reviewed else "development_or_unreviewed",
        "independent_holdout_claim": bool(case_split == "architecture_test" and reviewed),
        "split": case_split,
        "total": len(cases),
        "eval_time": cases[0]["eval_time"],
        "eval_time_utc": datetime.fromtimestamp(cases[0]["eval_time"], timezone.utc).isoformat(),
        "dataset_sha256": file_hash(dataset_path),
        "schema_sha256": registry.digest,
        "prometheus_url": prometheus_url.rstrip("/"),
        "capture_verification": capture_evidence,
        "model_prediction_files": model_sources,
        "models": per_model,
        "interpretation_note": "EX compares execution against gold on a fixed snapshot. Unit is scored only when the prediction trace provides it. A passing schema check does not certify query semantics. Development or unreviewed gold is not an independent test.",
    }
    (output_dir / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                                   encoding="utf-8", newline="\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="One JSONL dataset shared by all compared models")
    parser.add_argument("--schema", type=Path, default=ROOT / "data/schema.datasetfnl.json")
    parser.add_argument("--capture-dir", type=Path, required=True,
                        help="Capture used by the pinned scrape-free replay. Replay is verified before scoring.")
    parser.add_argument("--predictions", action="append", type=parse_prediction_arg, required=True,
                        help="Prediction JSONL as NAME=PATH. Repeat once per model.")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--output-dir", type=Path, required=True,
                        help="New directory for per-model details and aggregate summary")
    args = parser.parse_args(argv)
    try:
        registry = SchemaRegistry(read_json(args.schema))
        cases = load_dataset(args.input, registry)
        if len(args.predictions) < 2:
            raise ValueError("Provide at least two model prediction files to compare")
        if len({name for name, _ in args.predictions}) != len(args.predictions):
            raise ValueError("Model names must be unique")
        prediction_rows = {name: load_predictions(path, cases) for name, path in args.predictions}
        capture_evidence = verify_replay_contract(args.capture_dir, cases, registry, args.prometheus_url)
        report = evaluate(args.predictions, cases, registry, args.prometheus_url, args.output_dir,
                          args.input, capture_evidence, prediction_rows)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"passed": True, "output_dir": str(args.output_dir.resolve()),
                      "split": report["split"], "evaluation_status": report["evaluation_status"],
                      "independent_holdout_claim": report["independent_holdout_claim"],
                      "models": report["models"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
