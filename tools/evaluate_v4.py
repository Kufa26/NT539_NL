"""Reproducible v4 execution accuracy; exposed test data is regression only."""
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
from nl2promql.common import file_hash, fingerprint, read_json, write_json
from nl2promql.executor import PrometheusClient, QueryError
from nl2promql.verification import verify_replay
from nl2promql_v4.pipeline import IntentOllamaClient, ask


def code_inventory():
    folders = ("nl2promql", "evaluation", "nl2promql_v2", "nl2promql_v3", "nl2promql_v4")
    paths = [path for folder in folders for path in (ROOT / folder).rglob("*")
             if path.suffix in {".py", ".txt", ".html"} and "__pycache__" not in path.parts]
    paths.extend([ROOT / "tools/evaluate_v2.py", ROOT / "tools/evaluate_v3.py", Path(__file__).resolve()])
    return {path.relative_to(ROOT).as_posix(): file_hash(path) for path in sorted(paths)}


def check_freeze(path, *, regression=False):
    current = code_inventory()
    value = {"version": 4, "code_sha256": fingerprint(current), "files_sha256": current,
             "policy": "typed-intent compiler; fixed historical replay; all corpora are now adapted development/regression; prior v3 challenge remains preserved"}
    path = Path(path)
    if path.exists():
        prior = read_json(path)
        if prior.get("code_sha256") != value["code_sha256"] or prior.get("files_sha256") != current:
            raise ValueError("Frozen code changed; create a new versioned lock and rerun development first")
        return prior
    if regression:
        raise ValueError("Regression requires an existing code lock created before reading its questions")
    write_json(path, {**value, "created_at_utc": datetime.now(timezone.utc).isoformat()})
    return read_json(path)


def load_cases(path):
    cases, seen = [], set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key].strip() for key in ("id", "question")):
                raise ValueError("Question line %s requires id and question strings" % line_no)
            if row["id"] in seen:
                raise ValueError("Duplicate question ID: " + row["id"])
            seen.add(row["id"])
            expected_status = row.get("expected_status", "success")
            if expected_status not in {"success", "needs_clarification"}:
                raise ValueError("Unknown expected status: " + str(expected_status))
            if expected_status == "success" and (not isinstance(row.get("gold_query"), str) or not row["gold_query"].strip()):
                raise ValueError("Answerable question requires gold_query: " + row["id"])
            epsilon = row.get("epsilon_abs", 1e-9)
            if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon < 0:
                raise ValueError("Invalid epsilon_abs: " + row["id"])
            cases.append(row)
    if not cases:
        raise ValueError("Empty question input")
    return cases


def run(args):
    input_path = Path(args.input).resolve()
    is_old_test = input_path in {(ROOT / "data/questions/test.jsonl").resolve(), (ROOT / "data/questions/v3_postfreeze_challenge.jsonl").resolve()}
    if is_old_test and not args.regression:
        raise ValueError("This corpus is exposed: pass --regression and do not claim an independent test")
    # Freeze implementation before opening input questions, including exposed regression.
    lock = check_freeze(args.freeze, regression=args.regression)
    client = PrometheusClient(args.prometheus_url)
    registry, manifest, preflight = verify_replay(args.capture_dir, client)
    cases = load_cases(input_path)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=False)
    model = IntentOllamaClient(args.model, args.ollama_url) if args.mode == "hybrid" and args.model else None
    model_identity = model.identity() if model else None
    metadata = {"engine": "v4", "mode": args.mode, "official": False,
                "evaluation_kind": "exposed_regression" if args.regression else "adapted_development",
                "claim": "Adapted using exposed development/regression corpora including the prior v3 postfreeze challenge; no independent blind-test or human-reviewed gold claim",
                "code_sha256": lock["code_sha256"], "code_lock_sha256": file_hash(args.freeze),
                "v1_experiment_lock_sha256": file_hash(ROOT / "data/experiment.lock.json"),
                "v3_experiment_lock_sha256": file_hash(ROOT / "data/experiment.v3.lock.json"),
                "input_sha256": file_hash(input_path), "schema_sha256": registry.digest,
                "capture_id": manifest["capture_id"], "eval_time": manifest["eval_time"],
                "preflight": preflight, "model": model_identity,
                "python": platform.python_version(), "platform": platform.platform(),
                "created_at_utc": datetime.now(timezone.utc).isoformat(), "status": "running"}
    write_json(output / "run_manifest.json", metadata)
    gold_cache = {}
    for case in cases:
        if case.get("eval_time", manifest["eval_time"]) != manifest["eval_time"]:
            raise ValueError("Question time differs from fixed capture time: " + case["id"])
        if case.get("schema_sha256", registry.digest) != registry.digest:
            raise ValueError("Question schema differs from capture: " + case["id"])
        if case.get("expected_status", "success") == "success":
            query = case["gold_query"]
            if query not in gold_cache:
                gold_cache[query] = client.query(query, manifest["eval_time"])
    rows = []
    with (output / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for index, case in enumerate(cases, 1):
            prediction = ask(case["question"], manifest["eval_time"], registry,
                             mode=args.mode, model=model, prometheus=client)
            expected_status = case.get("expected_status", "success")
            row = {"id": case["id"], "level": case.get("level", "robustness"), "question": case["question"],
                   "expected_status": expected_status, "expected_unit": case.get("expected_unit"),
                   "gold_query": case.get("gold_query"), "prediction": prediction,
                   "correct_status": prediction["status"] == expected_status}
            if "expected_intent_slots" in case:
                slots = case["expected_intent_slots"]
                if not isinstance(slots, dict):
                    raise ValueError("expected_intent_slots must be a field mapping: " + case["id"])
                row["intent_slot_mismatches"] = {key: {"expected": value, "actual": prediction["intent"].get(key)}
                                                for key, value in slots.items() if prediction["intent"].get(key) != value}
                row["intent_slots_correct"] = not row["intent_slot_mismatches"]
            if expected_status == "success":
                gold = gold_cache[case["gold_query"]]
                row["gold_result"] = gold
                row["gold_empty"] = gold["resultType"] == "vector" and not gold["result"]
                row["gold_all_zero"] = bool(gold.get("result")) and gold["resultType"] == "vector" and all(float(r["value"][1]) == 0 for r in gold["result"])
                row["comparison"] = compare_results(gold, prediction["execution_result"], case.get("epsilon_abs", 1e-9)).as_json() if prediction["status"] == "success" else {"matched": False, "reason": prediction["status"]}
                row["unit_correct"] = prediction["unit"] == case.get("expected_unit")
                row["correct_decision"] = row["comparison"]["matched"] and row["unit_correct"] and row.get("intent_slots_correct", True)
            else:
                row["correct_decision"] = prediction["status"] == "needs_clarification" and not prediction["query"]
            row["record_sha256"] = fingerprint(row)
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            rows.append(row)
            print("[%d/%d] %s %s" % (index, len(cases), case["id"], "correct" if row["correct_decision"] else "incorrect"), flush=True)
    answerable = [r for r in rows if r["expected_status"] == "success"]
    unsupported = [r for r in rows if r["expected_status"] == "needs_clarification"]
    nonzero = [r for r in answerable if not r["gold_empty"] and not r["gold_all_zero"]]
    def score(group):
        return {"count": len(group), "exact_match": sum(r.get("comparison", {}).get("matched", False) for r in group),
                "exact_match_and_unit": sum(bool(r.get("comparison", {}).get("matched")) and r.get("unit_correct", False) for r in group)}
    summary = {"total": len(rows), "answerable": score(answerable), "nonempty_nonzero": score(nonzero),
               "semantic_slots_assessed": sum("intent_slots_correct" in r for r in rows),
               "semantic_slots_correct": sum(r.get("intent_slots_correct", False) for r in rows),
               "semantic_slots_on_answerable": {
                   "assessed": sum("intent_slots_correct" in r for r in answerable),
                   "correct": sum(r.get("intent_slots_correct", False) for r in answerable)},
               "semantic_slots_on_guards": {
                   "assessed": sum("intent_slots_correct" in r for r in unsupported),
                   "correct": sum(r.get("intent_slots_correct", False) for r in unsupported)},
               "clarification_count": len(unsupported), "correct_clarifications": sum(r["correct_decision"] for r in unsupported),
               "correct_decisions": sum(r["correct_decision"] for r in rows),
               "status_counts": dict(Counter(r["prediction"]["status"] for r in rows)),
               "model_calls": sum(r["prediction"]["model_calls"] for r in rows),
               "median_latency_seconds": statistics.median(r["prediction"]["latency_seconds"] for r in rows),
               "by_level": {level: score([r for r in answerable if r["level"] == level]) for level in sorted({r["level"] for r in answerable})},
               "errors": [{"id": r["id"], "reason": r.get("comparison", {}).get("reason", "clarification_mismatch"),
                           "unit_correct": r.get("unit_correct"), "status": r["prediction"]["status"],
                           "intent_slot_mismatches": r.get("intent_slot_mismatches"),
                           "intent_reason": r["prediction"]["intent"].get("reason")} for r in rows if not r["correct_decision"]],
               "official": False, "evaluation_kind": metadata["evaluation_kind"], "code_sha256": lock["code_sha256"]}
    write_json(output / "summary.json", summary)
    metadata.update(status="complete", completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    prediction_sha256=file_hash(output / "predictions.jsonl"), summary_sha256=file_hash(output / "summary.json"))
    write_json(output / "run_manifest.json", metadata)
    report = ["# Kết quả v4", "", "Loại đánh giá: **%s**. Gold mới được kiểm tra kỹ thuật; chưa có hai người duyệt độc lập." % metadata["evaluation_kind"],
              "", "- Câu hỏi: %s; đúng kết quả và đơn vị: %s/%s." % (len(rows), summary["answerable"]["exact_match_and_unit"], len(answerable)),
              "- Execution accuracy: %s/%s; trả lời không rỗng và không toàn 0: %s/%s." % (summary["answerable"]["exact_match"], len(answerable), summary["nonempty_nonzero"]["exact_match"], len(nonzero)),
              "- Yêu cầu làm rõ đúng: %s/%s; số lần gọi model: %s." % (summary["correct_clarifications"], len(unsupported), summary["model_calls"]),
              "- Tập slot đúng: %s/%s trên câu trả lời; %s/%s trên guard. Guard vẫn được chấm hành vi làm rõ riêng khi parser dừng sớm." % (
                  summary["semantic_slots_on_answerable"]["correct"], summary["semantic_slots_on_answerable"]["assessed"],
                  summary["semantic_slots_on_guards"]["correct"], summary["semantic_slots_on_guards"]["assessed"]),
              "", "| Mức | Đúng EX | Đúng EX và đơn vị | Tổng |", "|---|---:|---:|---:|"]
    report += ["| %s | %s | %s | %s |" % (level, values["exact_match"], values["exact_match_and_unit"], values["count"]) for level, values in summary["by_level"].items()]
    report += ["", "Cùng dataset, thời điểm và dung sai của v1. Tất cả corpus trong vòng v4 đều là development/regression đã dùng để điều chỉnh, gồm cả challenge sau khóa v3 nay đã lộ; các kết quả v1/v2/v3 và challenge v3 gốc được giữ nguyên. Đây không phải đánh giá độc lập và không chứng minh khả năng khái quát hóa.", ""]
    (output / "REPORT.md").write_text("\n".join(report), encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--capture-dir", default="nl_lab/runtime/datasetfnl")
    parser.add_argument("--mode", choices=("semantic", "hybrid"), default="semantic")
    parser.add_argument("--model")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--freeze", default="data/experiment.v4.lock.json")
    parser.add_argument("--regression", action="store_true", help="Prior exposed test; requires existing code freeze")
    args = parser.parse_args(argv)
    try:
        run(args)
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
