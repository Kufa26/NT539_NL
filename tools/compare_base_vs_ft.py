"""Compare the v4 runtime with base and QLoRA Ollama models on exposed data."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.exact_match import compare_results
from nl2promql.common import file_hash, fingerprint, read_json, timestamp, write_json
from nl2promql.executor import PrometheusClient
from nl2promql.verification import verify_replay
from nl2promql_v4.intent import INTENT_SCHEMA, Intent
from nl2promql_v4.pipeline import IntentOllamaClient, ask


BASE_MODEL = "qwen2.5:3b-instruct-q4_k_m"
FT_MODEL = "nt539-intent-qwen25-3b-ft"
EXPECTED_EVAL_TIME = "2026-12-07T04:33:19.065860Z"
CHALLENGE_FILE = "v4_hybrid_fallback_challenge.jsonl"


def load_cases(paths):
    cases, seen = [], set()
    for path in paths:
        with path.open(encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict) or not all(
                        isinstance(row.get(key), str) and row[key].strip()
                        for key in ("id", "question")):
                    raise ValueError("Invalid question row in %s:%d" % (path.name, line_number))
                if row["id"] in seen:
                    raise ValueError("Duplicate question ID: " + row["id"])
                seen.add(row["id"])
                row["_source_file"] = path.name
                row["expected_status"] = row.get("expected_status", "success")
                if row["expected_status"] not in {"success", "needs_clarification"}:
                    raise ValueError("Unknown expected status for " + row["id"])
                if row["expected_status"] == "success" and not row.get("gold_query"):
                    raise ValueError("Answerable question has no gold_query: " + row["id"])
                epsilon = row.get("epsilon_abs", 1e-9)
                if (isinstance(epsilon, bool) or not isinstance(epsilon, (int, float))
                        or not math.isfinite(epsilon) or epsilon < 0):
                    raise ValueError("Invalid epsilon_abs: " + row["id"])
                cases.append(row)
    return cases


def expected_family(case):
    slots = case.get("expected_intent_slots", {})
    if isinstance(slots, dict) and isinstance(slots.get("family"), str):
        return slots["family"]
    query = case.get("gold_query") or ""
    if "hrProcessorLoad" in query:
        return "cpu"
    if "hrStorage" in query:
        return "storage"
    if "ifOperStatus" in query:
        return "oper_status"
    if "ifAdminStatus" in query:
        return "admin_status"
    if "ifInErrors" in query or "ifOutErrors" in query:
        return "errors"
    if "ifInDiscards" in query or "ifOutDiscards" in query:
        return "discards"
    if "ifHCInOctets" in query or "ifHCOutOctets" in query or "ifHighSpeed" in query:
        return "traffic"
    return None


def evaluate_row(case, prediction, gold_cache):
    expected_status = case["expected_status"]
    row = {"id": case["id"], "source_file": case["_source_file"],
           "level": case.get("level", "unspecified"), "question": case["question"],
           "expected_status": expected_status, "expected_unit": case.get("expected_unit"),
           "gold_query": case.get("gold_query"), "expected_family": expected_family(case),
           "prediction": prediction,
           "correct_status": prediction["status"] == expected_status}
    if isinstance(case.get("expected_intent_slots"), dict):
        slots = case["expected_intent_slots"]
        row["intent_slot_mismatches"] = {
            key: {"expected": value, "actual": prediction["intent"].get(key)}
            for key, value in slots.items() if prediction["intent"].get(key) != value}
        row["intent_slots_correct"] = not row["intent_slot_mismatches"]
    if expected_status == "success":
        gold = gold_cache[case["gold_query"]]
        actual = prediction.get("execution_result")
        row["gold_empty"] = gold["resultType"] == "vector" and not gold["result"]
        row["gold_all_zero"] = bool(gold.get("result")) and gold["resultType"] == "vector" and all(
            float(item["value"][1]) == 0 for item in gold["result"])
        row["comparison"] = compare_results(gold, actual, case.get("epsilon_abs", 1e-9)).as_json() \
            if prediction["status"] == "success" and actual is not None \
            else {"matched": False, "reason": prediction["status"]}
        row["unit_correct"] = prediction["unit"] == case.get("expected_unit")
        row["correct_decision"] = (row["comparison"]["matched"] and row["unit_correct"]
                                   and row.get("intent_slots_correct", True))
    else:
        row["correct_decision"] = prediction["status"] == "needs_clarification" and not prediction["query"]
    row["record_sha256"] = fingerprint(row)
    return row


def score(rows):
    answerable = [row for row in rows if row["expected_status"] == "success"]
    guards = [row for row in rows if row["expected_status"] == "needs_clarification"]
    return {
        "total": len(rows),
        "answerable": len(answerable),
        "exact_match": sum(row.get("comparison", {}).get("matched", False) for row in answerable),
        "exact_match_and_unit": sum(row.get("comparison", {}).get("matched", False)
                                     and row.get("unit_correct", False) for row in answerable),
        "guards": len(guards),
        "correct_guards": sum(row["correct_decision"] for row in guards),
        "correct_decisions": sum(row["correct_decision"] for row in rows),
        "model_calls": sum(row["prediction"]["model_calls"] for row in rows),
        "mean_latency_seconds": statistics.mean(row["prediction"]["latency_seconds"] for row in rows),
        "median_latency_seconds": statistics.median(row["prediction"]["latency_seconds"] for row in rows),
        "status_counts": dict(Counter(row["prediction"]["status"] for row in rows)),
        "intent_slots_assessed": sum("intent_slots_correct" in row for row in rows),
        "intent_slots_correct": sum(row.get("intent_slots_correct", False) for row in rows),
    }


def error_reason(row):
    prediction = row["prediction"]
    if row["expected_status"] == "needs_clarification":
        if prediction["status"] != "needs_clarification" or prediction.get("query"):
            return "guard không được từ chối an toàn"
        return ""
    if prediction["status"] == "failed":
        error = prediction.get("error") or {}
        if error.get("category") == "intent_model_error":
            text = error.get("message", "")
            return "JSON/schema model lỗi: " + text[:220]
        return "pipeline lỗi: " + str(error.get("message", prediction["status"]))[:220]
    if prediction["status"] == "needs_clarification":
        return "từ chối quá tay: " + str(prediction["intent"].get("reason", ""))
    if row.get("expected_family") and prediction["intent"].get("family") != row["expected_family"]:
        return "sai family (%s, cần %s)" % (prediction["intent"].get("family"), row["expected_family"])
    if not row.get("unit_correct", True):
        return "sai unit (%s, cần %s)" % (prediction.get("unit"), row.get("expected_unit"))
    if not row.get("comparison", {}).get("matched", False):
        return "EX sai: " + str(row.get("comparison", {}).get("reason", "unknown"))
    if not row.get("intent_slots_correct", True):
        return "Intent slot sai: " + json.dumps(row.get("intent_slot_mismatches"), ensure_ascii=False)
    return "quyết định sai"


def direct_fallback_contract(cases, semantic_rows, model):
    """Measure direct model output using the exact prompt sent by interpret_model."""
    semantic_by_id = {row["id"]: row for row in semantic_rows}
    selected = []
    for case in cases:
        semantic_row = semantic_by_id[case["id"]]
        first_attempt = next((item for item in semantic_row["prediction"].get("attempts", [])
                              if item.get("source") == "semantic"), None)
        if (first_attempt or {}).get("intent", {}).get("reason") == "unsupported_phrasing":
            selected.append(case)
    records = []
    for index, case in enumerate(selected, 1):
        messages = [
            {"role": "system", "content": "Trích xuất đúng một Intent JSON theo schema được cung cấp. Không tạo PromQL. Với yêu cầu ngoài schema, đặt needs_clarification=true và giữ lý do từ semantic guard."},
            {"role": "user", "content": case["question"]},
        ]
        raw, parsed, typed_valid, latency, error = None, None, False, None, None
        try:
            response = model.generate_intent(messages, INTENT_SCHEMA)
            raw = response.get("content")
            latency = response.get("latency_seconds")
            if isinstance(raw, str):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    error = "invalid_json: " + str(exc)
            else:
                error = "response_has_no_string_content"
            if isinstance(parsed, dict):
                try:
                    Intent.from_json(parsed)
                    typed_valid = True
                except (ValueError, TypeError, KeyError) as exc:
                    error = "invalid_typed_intent: " + str(exc)
        except Exception as exc:
            error = type(exc).__name__ + ": " + str(exc)
        records.append({
            "id": case["id"], "question": case["question"],
            "expected_status": case["expected_status"], "expected_family": expected_family(case),
            "valid_json": isinstance(parsed, dict), "typed_intent_valid": typed_valid,
            "predicted_family": parsed.get("family") if isinstance(parsed, dict) else None,
            "predicted_needs_clarification": parsed.get("needs_clarification") if isinstance(parsed, dict) else None,
            "latency_seconds": latency, "error": error, "raw_output": raw,
        })
        if index % 5 == 0 or index == len(selected):
            print("direct fallback %s %d/%d" % (model.model, index, len(selected)), flush=True)
    answerable = [row for row in records if row["expected_status"] == "success"
                  and row.get("expected_family")]
    guards = [row for row in records if row["expected_status"] == "needs_clarification"]
    latencies = [row["latency_seconds"] for row in records
                 if isinstance(row.get("latency_seconds"), (int, float))]
    metrics = {
        "fallback_questions": len(records),
        "valid_json_rate": sum(row["valid_json"] for row in records) / len(records) if records else None,
        "runtime_typed_intent_schema_rate": sum(row["typed_intent_valid"] for row in records) / len(records) if records else None,
        "exact_four_field_schema_rate": None,
        "evidence_span_rate": None,
        "exact_family_rate": (sum(row["typed_intent_valid"]
                                   and row["predicted_family"] == row["expected_family"]
                                   for row in answerable) / len(answerable) if answerable else None),
        "known_family_denominator": len(answerable),
        "guard_correct_rate": (sum(row["typed_intent_valid"]
                                   and row["predicted_needs_clarification"] is True
                                   for row in guards) / len(guards) if guards else None),
        "guard_denominator": len(guards),
        "mean_model_latency_seconds": statistics.mean(latencies) if latencies else None,
        "runtime_contract_note": "Direct calls use the complete typed Intent prompt and schema from interpret_model. The runtime has no evidence_span field or four-field fallback contract.",
    }
    return metrics, records


def pct(value):
    return "n/a" if value is None else "%.1f%%" % (100 * value)


def contract_report(metrics):
    visible = {key: value for key, value in metrics.items() if key != "raw_calls"}
    return visible


def run(args):
    input_paths = sorted((ROOT / "data/questions").glob("*.jsonl"))
    if len(input_paths) != 7:
        raise ValueError("Expected the seven frozen question JSONL files, found %d" % len(input_paths))
    cases = load_cases(input_paths)
    if len(cases) != 250 or sum(c["expected_status"] == "success" for c in cases) != 214 \
            or sum(c["expected_status"] == "needs_clarification" for c in cases) != 36:
        raise ValueError("Input corpus is not the expected 250 rows (214 answerable and 36 guards)")
    challenge_path = ROOT / "data/questions" / CHALLENGE_FILE
    challenge_cases = load_cases([challenge_path])
    if len(challenge_cases) != 20:
        raise ValueError("Fallback challenge must contain 20 rows")
    challenge_ids = {case["id"] for case in challenge_cases}
    by_id = {case["id"]: case for case in cases}
    if not challenge_ids.issubset(by_id):
        raise ValueError("Fallback challenge is not included in the 250-row corpus")
    challenge_cases = [by_id[case["id"]] for case in challenge_cases]
    if sum(c["expected_status"] == "success" for c in challenge_cases) != 16 \
            or sum(c["expected_status"] == "needs_clarification" for c in challenge_cases) != 4:
        raise ValueError("Fallback challenge status counts differ from 16 answerable and 4 guards")

    client = PrometheusClient(args.prometheus_url)
    registry, capture_manifest, preflight = verify_replay(args.capture_dir, client)
    if abs(timestamp(capture_manifest.get("eval_time")) - timestamp(EXPECTED_EVAL_TIME)) > 0.000001:
        raise ValueError("Capture eval_time differs from required value: " + str(capture_manifest.get("eval_time")))
    models = {
        "hybrid_base": IntentOllamaClient(BASE_MODEL, args.ollama_url),
        "hybrid_ft": IntentOllamaClient(FT_MODEL, args.ollama_url),
    }
    model_identities = {name: model.identity() for name, model in models.items()}

    output_dir = Path(args.output_dir).resolve()
    prior_manifest_path = output_dir / "run_manifest.json"
    if output_dir.exists():
        if not prior_manifest_path.is_file():
            raise ValueError("Output path already exists without this run's manifest: " + str(output_dir))
        prior_manifest = read_json(prior_manifest_path)
        expected_inputs = [{"path": path.relative_to(ROOT).as_posix(), "sha256": file_hash(path),
                            "rows": sum(1 for line in path.open(encoding="utf-8-sig") if line.strip())}
                           for path in input_paths]
        is_incomplete_same_run = (prior_manifest.get("status") == "running"
                                  and prior_manifest.get("evaluation_kind") == "exposed_regression_and_dev_comparison"
                                  and prior_manifest.get("input_files") == expected_inputs)
        is_refresh_of_same_run = (args.refresh
                                  and prior_manifest.get("status") == "complete"
                                  and prior_manifest.get("evaluation_kind") == "exposed_regression_and_dev_comparison"
                                  and prior_manifest.get("input_files") == expected_inputs)
        if not (is_incomplete_same_run or is_refresh_of_same_run):
            raise ValueError("Existing output is not an incomplete run over these exact inputs: " + str(output_dir))
    else:
        output_dir.mkdir(parents=True, exist_ok=False)
    created_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "status": "running", "official": False,
        "evaluation_kind": "exposed_regression_and_dev_comparison",
        "claim": "The 250 questions are exposed development/regression data, not an independent blind test.",
        "input_files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": file_hash(path),
                         "rows": sum(1 for line in path.open(encoding="utf-8-sig") if line.strip())}
                        for path in input_paths],
        "input_rows": len(cases), "answerable_rows": 214, "guard_rows": 36,
        "challenge_file": challenge_path.relative_to(ROOT).as_posix(), "challenge_rows": 20,
        "capture_dir": str(Path(args.capture_dir).resolve()), "capture_id": capture_manifest.get("capture_id"),
        "eval_time": capture_manifest.get("eval_time"), "schema_sha256": registry.digest,
        "preflight": preflight, "models": model_identities,
        "runtime_model_contract": "complete typed Intent JSON, compiler and query validator",
        "requested_four_field_contract_available": False,
        "script_sha256": file_hash(Path(__file__)),
        "python": platform.python_version(), "platform": platform.platform(),
        "created_at_utc": created_at,
    }
    write_json(output_dir / "run_manifest.json", manifest)

    gold_cache = {}
    for case in cases:
        if case.get("eval_time", capture_manifest["eval_time"]) != capture_manifest["eval_time"]:
            raise ValueError("Question time differs from fixed capture time: " + case["id"])
        if case.get("schema_sha256", registry.digest) != registry.digest:
            raise ValueError("Question schema differs from capture: " + case["id"])
        if case["expected_status"] == "success" and case["gold_query"] not in gold_cache:
            gold_cache[case["gold_query"]] = client.query(case["gold_query"], capture_manifest["eval_time"])

    all_rows = {}
    modes = (("semantic", None, "predictions_semantic.jsonl"),
             ("hybrid", models["hybrid_base"], "predictions_hybrid_base.jsonl"),
             ("hybrid_ft", models["hybrid_ft"], "predictions_hybrid_ft.jsonl"))
    for mode, model, filename in modes:
        rows = []
        path = output_dir / filename
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for index, case in enumerate(cases, 1):
                prediction = ask(case["question"], capture_manifest["eval_time"], registry,
                                 mode=mode, model=model, prometheus=client)
                row = evaluate_row(case, prediction, gold_cache)
                rows.append(row)
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                if index % 25 == 0 or index == len(cases):
                    print("%s %d/%d" % (mode, index, len(cases)), flush=True)
        all_rows[mode] = rows

    mode_summaries = {name: score(rows) for name, rows in all_rows.items()}
    challenge_summaries = {
        name: score([row for row in rows if row["id"] in challenge_ids])
        for name, rows in all_rows.items()}
    contract = {}
    contract_records = {}
    for name, mode_name in (("hybrid_base", "hybrid"), ("hybrid_ft", "hybrid_ft")):
        contract[name], contract_records[name] = direct_fallback_contract(cases, all_rows["semantic"], models[name])

    diffs = {"hybrid_ft_wins": [], "hybrid_ft_losses": [], "both_wrong": []}
    for base_row, ft_row in zip(all_rows["hybrid"], all_rows["hybrid_ft"]):
        if base_row["id"] != ft_row["id"]:
            raise ValueError("Base and fine-tuned result order differs")
        if not base_row["correct_decision"] and ft_row["correct_decision"]:
            diffs["hybrid_ft_wins"].append({"id": ft_row["id"], "question": ft_row["question"],
                "base_error": error_reason(base_row), "fine_tuned": "đúng"})
        elif base_row["correct_decision"] and not ft_row["correct_decision"]:
            diffs["hybrid_ft_losses"].append({"id": ft_row["id"], "question": ft_row["question"],
                "base": "đúng", "fine_tuned_error": error_reason(ft_row)})
        elif not base_row["correct_decision"] and not ft_row["correct_decision"]:
            diffs["both_wrong"].append({"id": ft_row["id"], "question": ft_row["question"],
                "base_error": error_reason(base_row), "fine_tuned_error": error_reason(ft_row)})

    base_vs_qlora = read_json(ROOT / "finetune/output/base_vs_qlora.json")
    summary = {
        "official": False, "evaluation_kind": "exposed_regression_and_dev_comparison",
        "total_questions": len(cases), "answerable_questions": 214, "guard_questions": 36,
        "full_corpus": mode_summaries, "fallback_challenge_20": challenge_summaries,
        "runtime_fallback_contract": {name: contract_report(value) for name, value in contract.items()},
        "base_vs_qlora_validation_198": base_vs_qlora,
        "hybrid_ft_diff": diffs,
        "raw_output_examples": {},
    }
    for name, records in contract_records.items():
        selected = sorted(records, key=lambda row: (row["typed_intent_valid"], row["valid_json"]))[:3]
        summary["raw_output_examples"][name] = [
            {"id": row["id"], "question": row["question"],
             "typed_intent_valid": row["typed_intent_valid"],
             "predicted_family": row["predicted_family"],
             "predicted_needs_clarification": row["predicted_needs_clarification"],
             "error": row["error"], "raw_output": (row["raw_output"] or "")[:1200]}
            for row in selected]

    write_json(output_dir / "fallback_contract.json", {"official": False,
        "evaluation_kind": "exposed_regression_and_dev_comparison",
        "runtime_contract": "complete typed Intent JSON",
        "metrics": {name: contract_report(value) for name, value in contract.items()},
        "calls": contract_records})
    write_json(output_dir / "summary.json", summary)
    write_report(output_dir / "COMPARISON_REPORT.md", summary)
    make_chart(output_dir / "base_vs_qlora_chart.png", summary)

    manifest.update(status="complete", completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    output_sha256={path.name: file_hash(path) for path in sorted(output_dir.iterdir())
                                   if path.is_file() and path.name != "run_manifest.json"})
    write_json(output_dir / "run_manifest.json", manifest)
    print(json.dumps({"output_dir": str(output_dir), "full_corpus": mode_summaries,
                      "fallback_challenge_20": challenge_summaries,
                      "runtime_fallback_contract": {name: contract_report(value)
                                                    for name, value in contract.items()},
                      "hybrid_ft_wins": len(diffs["hybrid_ft_wins"]),
                      "hybrid_ft_losses": len(diffs["hybrid_ft_losses"]),
                      "status": "complete"}, ensure_ascii=False, indent=2), flush=True)
    return summary


def write_report(path, summary):
    full = summary["full_corpus"]
    challenge = summary["fallback_challenge_20"]
    lines = [
        "# So sánh base và QLoRA trên runtime v4", "",
        "Nhãn đánh giá là `official: false` và `evaluation_kind: \"exposed_regression_and_dev_comparison\"`. 250 câu là dữ liệu development/regression đã lộ, không phải blind test độc lập.", "",
        "## Toàn bộ 250 câu", "",
        "| Mode | EX / 214 | EX + unit / 214 | Guard đúng / 36 | Quyết định đúng / 250 | Model calls | Latency mean / median (s) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    labels = {"semantic": "semantic", "hybrid": "hybrid · base", "hybrid_ft": "hybrid_ft · QLoRA"}
    for name in ("semantic", "hybrid", "hybrid_ft"):
        value = full[name]
        lines.append("| %s | %d / 214 | %d / 214 | %d / 36 | %d / 250 | %d | %.3f / %.3f |" % (
            labels[name], value["exact_match"], value["exact_match_and_unit"], value["correct_guards"],
            value["correct_decisions"], value["model_calls"], value["mean_latency_seconds"],
            value["median_latency_seconds"]))
    lines += ["", "## 20 câu fallback challenge", "",
              "| Mode | EX / 16 | EX + unit / 16 | Guard đúng / 4 | Quyết định đúng / 20 | Model calls | Latency mean / median (s) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name in ("semantic", "hybrid", "hybrid_ft"):
        value = challenge[name]
        lines.append("| %s | %d / 16 | %d / 16 | %d / 4 | %d / 20 | %d | %.3f / %.3f |" % (
            labels[name], value["exact_match"], value["exact_match_and_unit"], value["correct_guards"],
            value["correct_decisions"], value["model_calls"], value["mean_latency_seconds"],
            value["median_latency_seconds"]))
    lines += ["", "## Hợp đồng model fallback tại runtime", "",
              "Runtime hiện gọi model để xuất Intent JSON đầy đủ. Schema này không có `evidence_span` và không phải hợp đồng JSON 4 trường, nên hai tỷ lệ 4 trường/evidence span được ghi `n/a`. Các phép đo dưới đây gọi trực tiếp hai model trên đúng tập câu `semantic: unsupported_phrasing`, dùng nguyên prompt và schema typed của runtime. Đây là các lượt gọi bổ sung sau phép đo end-to-end.", "",
              "| Model | Fallback calls | Valid JSON | Typed Intent schema | Family đúng | Guard đúng | Model latency trung bình (s) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name, label in (("hybrid_base", "Base"), ("hybrid_ft", "QLoRA")):
        value = summary["runtime_fallback_contract"][name]
        lines.append("| %s | %d | %s | %s | %s (%d) | %s (%d) | %s |" % (
            label, value["fallback_questions"], pct(value["valid_json_rate"]),
            pct(value["runtime_typed_intent_schema_rate"]), pct(value["exact_family_rate"]),
            value["known_family_denominator"], pct(value["guard_correct_rate"]), value["guard_denominator"],
            "n/a" if value["mean_model_latency_seconds"] is None else "%.3f" % value["mean_model_latency_seconds"]))
    lines += ["", "Tỷ lệ schema fallback 4 trường: n/a. Tỷ lệ trích `evidence_span`: n/a. Runtime không gửi hoặc kiểm tra hai trường này.", "",
              "## Tầng 1 · validation fine-tune 198 mẫu", "",
              "| Model | Valid JSON | Exact metric/family | Slot accuracy | Guard accuracy | Mẫu |",
              "|---|---:|---:|---:|---:|---:|"]
    val = summary["base_vs_qlora_validation_198"]
    for key, label in (("base", "Base"), ("qlora", "QLoRA")):
        value = val[key]
        lines.append("| %s | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %d |" % (
            label, value["Valid JSON Rate"] * 100, value["Exact Metric/Family Acc"] * 100,
            value["Slot Acc"] * 100, value["Guard Acc"] * 100, value["examples"]))
    lines += ["", "## So sánh từng câu hybrid", "",
              "Số câu QLoRA thắng: %d. Số câu QLoRA thua: %d. Cả hai sai: %d." % (
                  len(summary["hybrid_ft_diff"]["hybrid_ft_wins"]),
                  len(summary["hybrid_ft_diff"]["hybrid_ft_losses"]),
                  len(summary["hybrid_ft_diff"]["both_wrong"])), ""]
    for group, title in (("hybrid_ft_wins", "QLoRA thắng"), ("hybrid_ft_losses", "QLoRA thua")):
        lines += ["### " + title, ""]
        items = summary["hybrid_ft_diff"][group]
        if not items:
            lines.append("Không có câu.")
        for item in items:
            reason = item.get("base_error") or item.get("fine_tuned_error", "")
            lines.append("- `%s` · %s · %s" % (item["id"], item["question"], reason))
        lines.append("")
    lines += ["### Cả hai sai", ""]
    if not summary["hybrid_ft_diff"]["both_wrong"]:
        lines.append("Không có câu.")
    for item in summary["hybrid_ft_diff"]["both_wrong"]:
        lines.append("- `%s` · %s · base: %s · QLoRA: %s" % (
            item["id"], item["question"], item["base_error"], item["fine_tuned_error"]))
    lines += ["", "## Raw output fallback thực tế", ""]
    for name, examples in summary["raw_output_examples"].items():
        lines += ["### " + name, ""]
        for example in examples:
            lines += ["- `%s` · %s · typed schema %s · family %s · guard %s" % (
                example["id"], example["question"], "valid" if example["typed_intent_valid"] else "invalid",
                example.get("predicted_family"), example.get("predicted_needs_clarification")),
                "", "```json", example["raw_output"], "```", ""]
    lines += ["", "Chart `base_vs_qlora_chart.png` tóm tắt EX, EX + unit và quyết định đúng trên 250 câu. `v4_hybrid_webui.png` là ảnh giao diện được lưu riêng sau khi chụp ứng dụng đang chạy.", ""]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def make_chart(path, summary):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    names = ("semantic", "hybrid", "hybrid_ft")
    labels = ("Semantic", "Hybrid · base", "Hybrid · QLoRA")
    full, challenge = summary["full_corpus"], summary["fallback_challenge_20"]
    measures = (
        ("EX · answerable", [100 * full[name]["exact_match"] / 214 for name in names],
         [100 * challenge[name]["exact_match"] / 16 for name in names]),
        ("EX + unit · answerable", [100 * full[name]["exact_match_and_unit"] / 214 for name in names],
         [100 * challenge[name]["exact_match_and_unit"] / 16 for name in names]),
        ("Correct decision · all rows", [100 * full[name]["correct_decisions"] / 250 for name in names],
         [100 * challenge[name]["correct_decisions"] / 20 for name in names]),
    )
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.6), sharey=True)
    colors = ("#64748b", "#2563eb", "#16a34a")
    for axis, (title, values, challenge_values) in zip(axes, measures):
        bars = axis.bar(np.arange(3), values, color=colors, width=0.68)
        axis.set_title(title, fontsize=11, pad=12)
        axis.set_xticks(np.arange(3), labels, rotation=18, ha="right")
        axis.set_ylim(0, 105)
        axis.grid(axis="y", alpha=0.2)
        axis.set_axisbelow(True)
        for bar, value in zip(bars, values):
            axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                      "%.1f%%" % value, ha="center", va="bottom", fontsize=9)
        axis.text(0.02, 0.97, "Challenge 20 · " + " / ".join("%.0f%%" % v for v in challenge_values),
                  transform=axis.transAxes, va="top", fontsize=8, color="#334155")
    axes[0].set_ylabel("Accuracy (%)")
    fig.suptitle("v4 exposed dev/regression · 250 questions", fontsize=14, fontweight="semibold")
    fig.text(0.5, 0.01, "official: false · exposed_regression_and_dev_comparison",
             ha="center", fontsize=8, color="#475569")
    fig.tight_layout(rect=(0, 0.05, 1, 0.91))
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="reports/v4/ft_comparison_" + datetime.now().strftime("%Y%m%d"))
    parser.add_argument("--capture-dir", default="nl_lab/runtime/datasetfnl")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--refresh", action="store_true",
                        help="Recompute this script's existing completed output directory after verifying identical inputs")
    args = parser.parse_args(argv)
    try:
        run(args)
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
