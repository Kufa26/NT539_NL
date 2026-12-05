"""Run reproducible NL-to-PromQL configurations against a frozen Prometheus capture."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics
import time

from nl2promql.common import file_hash, fingerprint, timestamp, write_json
from nl2promql.executor import QueryError
from nl2promql.pipeline import MODES, ask
from .exact_match import compare_results


def load_cases(path):
    path = Path(path)
    cases, seen = [], set()
    with path.open(encoding="utf-8-sig") as stream:
        for line_num, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid dataset JSONL line %d: %s" % (line_num, exc)) from exc
            required = ("id", "level", "question", "gold_query")
            if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key].strip() for key in required):
                raise ValueError("Dataset line %d needs non-empty %s" % (line_num, ", ".join(required)))
            if row["id"] in seen:
                raise ValueError("Duplicate dataset ID: " + row["id"])
            seen.add(row["id"])
            if row["level"] not in {"L1", "L2", "L3", "L4", "L5"}:
                raise ValueError("Invalid level on line %d" % line_num)
            epsilon = row.get("epsilon_abs")
            if epsilon is not None and (isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon < 0):
                raise ValueError("Invalid epsilon_abs on line %d" % line_num)
            if epsilon is None:
                row.pop("epsilon_abs", None)
            cases.append(row)
    if not cases:
        raise ValueError("Evaluation dataset is empty")
    return cases


def _quantile(values, proportion):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(proportion * len(ordered)) - 1)
    return ordered[index]


def run_benchmark(input_path, output_path, registry, capture_manifest, eval_time, modes,
                  prometheus, model, examples, default_epsilon_abs=1e-9, max_repairs=3):
    cases = load_cases(input_path)
    if not modes or len(set(modes)) != len(modes) or set(modes) - MODES:
        raise ValueError("Choose distinct supported benchmark modes")
    if isinstance(default_epsilon_abs, bool) or not math.isfinite(default_epsilon_abs) or default_epsilon_abs < 0:
        raise ValueError("Default epsilon_abs must be finite and non-negative")
    for case in cases:
        case_time = timestamp(case.get("eval_time") if case.get("eval_time") is not None else eval_time)
        if not capture_manifest.get("start_time", 0) <= case_time <= capture_manifest.get("end_time", eval_time):
            raise ValueError("Question eval_time is outside capture: " + case["id"])
        case["_eval_time"] = case_time
    output_path = Path(output_path)
    output_path.mkdir(parents=True, exist_ok=False)
    gold_cache, all_rows = {}, []
    summary = {"total": len(cases), "modes": {}, "capture_id": capture_manifest.get("capture_id"),
               "eval_time": eval_time, "eval_time_utc": datetime.fromtimestamp(eval_time, timezone.utc).isoformat(),
               "input_sha256": file_hash(input_path), "schema_sha256": registry.digest,
               "capture_manifest_sha256": fingerprint(capture_manifest), "eval_time_policy": "per_question_or_manifest_default",
               "capture_status": capture_manifest.get("status"), "one_hour_history_available": capture_manifest.get("one_hour_history_available"),
               "examples_review_status": "unreviewed_development_candidates" if examples else "none",
               "epsilon_abs_default": default_epsilon_abs, "max_repairs": max_repairs, "created_at_utc": datetime.now(timezone.utc).isoformat()}
    test_levels = Counter(c["level"] for c in cases)
    summary["reviewed_test_set"] = (len(cases) == 80
                                    and all(c.get("split") == "test" and c.get("review_status") == "reviewed_gold" for c in cases)
                                    and all(test_levels[level] == 16 for level in ("L1", "L2", "L3", "L4", "L5")))
    if not summary["reviewed_test_set"]:
        summary["dataset_size_note"] = "Development/unreviewed run; not the locked, reviewed 80-question proposal test set."

    for mode in modes:
        records = []
        per_level = defaultdict(lambda: {"total": 0, "initial_matched": 0, "matched": 0, "query_errors": 0, "needs_clarification": 0})
        latencies, repairs = [], []
        errors, rescued, corrupted, initial_scored = Counter(), 0, 0, 0
        for case in cases:
            start = time.perf_counter()
            case_time = case["_eval_time"]
            key = (case["gold_query"], case_time)
            gold_error = None
            if key not in gold_cache:
                try:
                    gold_cache[key] = prometheus.query(case["gold_query"], case_time)
                except QueryError as exc:
                    gold_cache[key] = exc
            gold = gold_cache[key]
            if isinstance(gold, QueryError):
                gold_error = gold.as_json()
            try:
                prediction = ask(case["question"], case_time, registry, mode=mode,
                                 model=model if mode != "B2" else None, prometheus=prometheus,
                                 examples=examples, max_repairs=max_repairs)
            except Exception as exc:
                prediction = {"status": "pipeline_error", "query": "", "unit": case.get("expected_unit", "unknown"),
                              "attempts": [], "repairs": 0, "error": {"category": "pipeline_error", "message": str(exc)[:1000]},
                              "latency_seconds": time.perf_counter() - start, "model": None}
            attempts = prediction.get("attempts") or []
            initial = attempts[0].get("result") if attempts else None
            final = attempts[-1].get("result") if attempts else None
            epsilon = case.get("epsilon_abs", default_epsilon_abs)
            if epsilon is None:
                epsilon = default_epsilon_abs
            initial_match = final_match = False
            comparison = None
            if gold_error is None and initial is not None:
                try:
                    initial_match = compare_results(gold, initial, epsilon).matched
                except ValueError as exc:
                    errors["comparator_error"] += 1
                    comparison = {"error": str(exc)}
            if gold_error is None and final is not None:
                try:
                    compared = compare_results(gold, final, epsilon)
                    final_match = compared.matched
                    comparison = compared.as_json()
                except ValueError as exc:
                    errors["comparator_error"] += 1
                    comparison = {"error": str(exc)}
            if initial is not None and gold_error is None:
                initial_scored += 1
            rescued += int(not initial_match and final_match)
            corrupted += int(initial_match and not final_match)
            latencies.append(float(prediction.get("latency_seconds", time.perf_counter() - start)))
            repairs.append(int(prediction.get("repairs", 0)))
            error = prediction.get("error")
            if error:
                errors[error.get("category", "unknown")] += 1
            if gold_error:
                errors["gold_query_error"] += 1
            level = per_level[case["level"]]
            level["total"] += 1
            level["initial_matched"] += int(initial_match)
            level["matched"] += int(final_match)
            level["query_errors"] += int(prediction.get("status") == "failed" or prediction.get("status") == "pipeline_error")
            level["needs_clarification"] += int(prediction.get("status") == "needs_clarification")
            record = {"id": case["id"], "level": case["level"], "split": case.get("split", "unspecified"),
                      "question": case["question"], "mode": mode, "eval_time": case_time,
                      "gold_query": case["gold_query"], "predicted_query": prediction.get("query"), "epsilon_abs": epsilon,
                      "gold_result": gold if gold_error is None else None, "gold_error": gold_error,
                      "initial_match": initial_match, "matched": final_match, "comparison": comparison,
                      "prediction": prediction}
            records.append(record)
            all_rows.append(record)
        for level in per_level.values():
            level["initial_ex"] = level["initial_matched"] / level["total"]
            level["ex"] = level["matched"] / level["total"]
        initial_total = sum(x["initial_matched"] for x in per_level.values())
        final_total = sum(x["matched"] for x in per_level.values())
        summary["modes"][mode] = {
            "total": len(cases), "initial_scored": initial_scored, "initial_matched": initial_total,
            "initial_ex": initial_total / len(cases), "matched": final_total, "ex": final_total / len(cases),
            "query_errors": sum(x["query_errors"] for x in per_level.values()),
            "needs_clarification": sum(x["needs_clarification"] for x in per_level.values()),
            "repairs_mean": statistics.fmean(repairs) if repairs else 0,
            "rescued": rescued, "corrupted": corrupted,
            "latency_mean_seconds": statistics.fmean(latencies) if latencies else 0,
            "latency_p95_seconds": _quantile(latencies, .95), "errors": dict(errors),
            "by_level": dict(sorted(per_level.items())),
            "model": next((r["prediction"].get("model") for r in records if r["prediction"].get("model")), None)}
        with (output_path / (mode.replace("/", "_") + ".jsonl")).open("w", encoding="utf-8") as stream:
            for row in records:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    summary["gold_query_errors"] = sum(isinstance(v, QueryError) for v in gold_cache.values())
    write_json(output_path / "summary.json", summary)
    (output_path / "run_manifest.json").write_text(json.dumps({"input": str(Path(input_path).name), "output": output_path.name,
        "created_at_utc": summary["created_at_utc"], "modes": modes, "capture_id": summary["capture_id"],
        "eval_time": eval_time, "source_sha256": summary["input_sha256"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"summary": summary, "rows": all_rows}
