"""Run reproducible NL-to-PromQL configurations against a frozen Prometheus capture."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics
import os
import platform
import subprocess
import time

from nl2promql.common import ROOT, file_hash, fingerprint, read_json, timestamp, write_json
from nl2promql.generator import prompt_version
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
                  prometheus, model, examples, default_epsilon_abs=1e-9, max_repairs=3, *, resume=False, official=False, preflight=None):
    cases = load_cases(input_path)
    if not modes or len(set(modes)) != len(modes) or set(modes) - MODES:
        raise ValueError("Choose distinct supported benchmark modes")
    if isinstance(default_epsilon_abs, bool) or not math.isfinite(default_epsilon_abs) or default_epsilon_abs < 0:
        raise ValueError("Default epsilon_abs must be finite and non-negative")
    for case in cases:
        case_time = timestamp(case.get("eval_time") if case.get("eval_time") is not None else eval_time)
        if not capture_manifest.get("start_time", 0) <= case_time <= capture_manifest.get("end_time", eval_time):
            raise ValueError("Question eval_time is outside capture: " + case["id"])
        if case_time != eval_time:
            raise ValueError("Main benchmark requires a common fixed eval_time: " + case["id"])
        if case.get("schema_sha256") and case["schema_sha256"] != registry.digest:
            raise ValueError("Question schema differs from capture: " + case["id"])
        case["_eval_time"] = case_time
    output_path = Path(output_path)
    output_path.mkdir(parents=True, exist_ok=resume)
    model_identity = model.identity() if any(m != "B2" for m in modes) else None
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    code_files = sorted(p for folder in ("nl2promql", "evaluation") for p in (ROOT / folder).rglob("*")
                        if p.suffix in {".py", ".txt", ".html"} and "__pycache__" not in p.parts)
    config = {"input_sha256": file_hash(input_path), "schema_sha256": registry.digest,
              "capture_manifest_sha256": fingerprint(capture_manifest), "eval_time": eval_time, "modes": modes,
              "model": model_identity, "examples_sha256": fingerprint(examples), "prompt_sha256": prompt_version(),
              "code_sha256": fingerprint({p.relative_to(ROOT).as_posix(): file_hash(p) for p in code_files}),
              "epsilon_abs_default": default_epsilon_abs, "max_repairs": max_repairs, "official": official,
              "prometheus_build": (preflight or {}).get("prometheus_build"),
              "policy": "fixed-time; shared-B3-Full-initial; leave-one-question-out; checkpoint-v2"}
    config_hash = fingerprint(config)
    manifest_path = output_path / "run_manifest.json"
    if resume:
        if not manifest_path.is_file() or read_json(manifest_path).get("config_sha256") != config_hash:
            raise ValueError("Resume requires identical code, data, model, prompts and configuration")
    else:
        write_json(manifest_path, {"config": config, "config_sha256": config_hash, "code_commit": commit,
                                   "status": "running", "python": platform.python_version(), "platform": platform.platform(),
                                   "created_at_utc": datetime.now(timezone.utc).isoformat(), "preflight": preflight})
    gold_cache, all_rows, initial_cache = {}, [], {}
    existing = {}
    for mode in modes:
        path = output_path / (mode + ".jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if resume and path.exists() else []
        if [r["id"] for r in rows] != [c["id"] for c in cases[:len(rows)]] or any(r["mode"] != mode for r in rows):
            raise ValueError("Checkpoint rows must be an ordered prefix for mode " + mode)
        existing[mode] = {r["id"]: r for r in rows}
        for row in rows:
            if row.get("record_sha256") != fingerprint({k: v for k, v in row.items() if k != "record_sha256"}):
                raise ValueError("Checkpoint record hash mismatch: " + row["id"])
        if mode in {"B3", "Full"}:
            for row in rows:
                attempt = (row["prediction"].get("attempts") or [{}])[0]
                if "model_response" in attempt:
                    initial_cache[row["id"]] = {"messages_sha256": attempt["messages_sha256"], "response": attempt["model_response"]}
    summary = {"total": len(cases), "modes": {}, "capture_id": capture_manifest.get("capture_id"),
               "eval_time": eval_time, "eval_time_utc": datetime.fromtimestamp(eval_time, timezone.utc).isoformat(),
               "input_sha256": file_hash(input_path), "schema_sha256": registry.digest,
               "capture_manifest_sha256": fingerprint(capture_manifest), "eval_time_policy": "common_fixed_manifest_time",
               "capture_status": capture_manifest.get("status"), "one_hour_history_available": capture_manifest.get("one_hour_history_available"),
               "examples_review_statuses": sorted({e.get("review_status", "unknown") for e in examples}) if examples else [],
               "config_sha256": config_hash, "provenance": config, "preflight": preflight,
               "epsilon_abs_default": default_epsilon_abs, "max_repairs": max_repairs, "created_at_utc": datetime.now(timezone.utc).isoformat()}
    test_levels = Counter(c["level"] for c in cases)
    summary["reviewed_test_set"] = (len(cases) == 80
                                    and all(c.get("split") == "test" and c.get("review_status") == "reviewed_gold"
                                            and len(set(c.get("human_reviewers", []))) >= 2 for c in cases)
                                    and all(test_levels[level] == 16 for level in ("L1", "L2", "L3", "L4", "L5")))
    if not summary["reviewed_test_set"]:
        summary["dataset_size_note"] = "Development/unreviewed run; not the locked, reviewed 80-question proposal test set."

    if official and (not summary["reviewed_test_set"] or not preflight):
        raise ValueError("Official run requires locked 80-question test, two named independent reviewers and replay preflight")
    if official:
        lock = read_json(ROOT / "data/questions/lock.json")
        if lock.get("test_sha256") != config["input_sha256"]:
            raise ValueError("Official input differs from the locked test set")
    # Run B3 before Full regardless of CLI ordering so both reuse exactly one initial generation.
    ordered_modes = sorted(modes, key=lambda m: (m == "Full", modes.index(m)))
    for mode in ordered_modes:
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
            checkpoint = existing[mode].get(case["id"])
            try:
                prediction = checkpoint["prediction"] if checkpoint else ask(
                    case["question"], case_time, registry, mode=mode,
                    model=model if mode != "B2" else None, prometheus=prometheus,
                    examples=examples, max_repairs=max_repairs, exclude_example_id=case["id"],
                    initial_response=initial_cache.get(case["id"]) if mode in {"B3", "Full"} else None)
            except Exception as exc:
                prediction = {"status": "pipeline_error", "query": "", "unit": case.get("expected_unit", "unknown"),
                              "attempts": [], "repairs": 0, "error": {"category": "pipeline_error", "message": str(exc)[:1000]},
                              "latency_seconds": time.perf_counter() - start, "model": None}
            attempts = prediction.get("attempts") or []
            if mode in {"B3", "Full"} and attempts and "model_response" in attempts[0]:
                initial_cache[case["id"]] = {"messages_sha256": attempts[0]["messages_sha256"], "response": attempts[0]["model_response"]}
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
                      "unit_match": prediction.get("unit") == case.get("expected_unit"),
                      "expected_unit": case.get("expected_unit"), "prediction": prediction}
            if checkpoint:
                record = checkpoint
            else:
                record["record_sha256"] = fingerprint(record)
                with (output_path / (mode + ".jsonl")).open("a", encoding="utf-8", newline="\n") as stream:
                    stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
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
        stats = summary["modes"][mode]
        first_attempts = [(r["prediction"].get("attempts") or [{}])[0] for r in records]
        last_attempts = [(r["prediction"].get("attempts") or [{}])[-1] for r in records]
        def category(a):
            err = a.get("error")
            return err.get("category") if isinstance(err, dict) else None
        for stage, candidate_attempts in (("initial", first_attempts), ("final", last_attempts)):
            count = sum(category(a) == "parse_error" for a in candidate_attempts)
            stats[stage + "_parse_errors"] = count
            stats[stage + "_parse_error_rate"] = count / len(cases)
            stats[stage + "_syntax_unassessed"] = sum(a.get("status") not in {"executed", "query_error"} for a in candidate_attempts)
        stats["logical_model_calls"] = sum(a.get("model_call_attempted", "model_response" in a) for r in records for a in r["prediction"].get("attempts", []))
        stats["physical_model_calls"] = sum(a.get("model_call_attempted", "model_response" in a) and not a.get("reused_initial", False) for r in records for a in r["prediction"].get("attempts", []))
        stats["prompt_tokens"] = sum(a.get("prompt_tokens") or 0 for r in records for a in r["prediction"].get("attempts", []))
        stats["completion_tokens"] = sum(a.get("completion_tokens") or 0 for r in records for a in r["prediction"].get("attempts", []))
        stats["unit_matched"] = sum(r.get("unit_match", False) for r in records)
        stats["answer_matched_with_unit"] = sum(r["matched"] and r.get("unit_match", False) for r in records)
        stats["latency_policy"] = "measured pipeline time plus original generation latency when initial candidate reused; model cold-load not excluded"
        stats["by_gold_result"] = {}
        for kind in ("empty", "nonempty"):
            subset = [r for r in records if r["gold_result"] is not None and
                      (r["gold_result"].get("resultType") == "vector" and not r["gold_result"].get("result")) == (kind == "empty")]
            stats["by_gold_result"][kind] = {"total": len(subset), "matched": sum(r["matched"] for r in subset),
                                             "ex": sum(r["matched"] for r in subset) / len(subset) if subset else None}
        write_json(output_path / "summary.partial.json", summary)
    summary["gold_query_errors"] = sum(isinstance(v, QueryError) for v in gold_cache.values())
    write_json(output_path / "summary.json", summary)
    manifest = read_json(manifest_path)
    manifest.update(status="complete" if not summary["gold_query_errors"] else "invalid_gold", completed_rows=len(all_rows),
                    completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    outputs_sha256={p.name: file_hash(p) for p in output_path.glob("*.jsonl")})
    write_json(manifest_path, manifest)
    return {"summary": summary, "rows": all_rows}
