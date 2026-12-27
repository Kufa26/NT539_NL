"""Check the actual v4 HTTP UI against development gold on native replay."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.exact_match import compare_results
from nl2promql.common import file_hash, fingerprint, write_json
from nl2promql.executor import PrometheusClient
from nl2promql.verification import verify_replay


def request(base, path, body=None):
    encoded = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    call = Request(base.rstrip("/") + path, data=encoded, headers={"Content-Type": "application/json"})
    try:
        response = urlopen(call, timeout=180)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, json.load(response)


def run(args):
    source = Path(args.input)
    client = PrometheusClient(args.prometheus_url)
    registry, manifest, replay = verify_replay(args.capture_dir, client)
    status_code, status = request(args.ui_url, "/api/status")
    if status_code != 200 or not str(status.get("engine_version", "")).startswith("4.") or status.get("eval_time") != manifest["eval_time"]:
        raise ValueError("The HTTP endpoint must be v4 using this capture's fixed time")
    if args.mode in {"hybrid", "hybrid_ft"}:
        if not args.model:
            raise ValueError("Hybrid UI checks require --model matching the model configured when the UI was started")
        if str(status.get("model_name") or "").casefold() != args.model.casefold():
            raise ValueError("The UI model does not match --model. Restart the UI with tools/run_windows.ps1 -Model " + args.model)
    records = []
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        http_status, result = request(args.ui_url, "/api/ask", {"question": case["question"], "mode": args.mode})
        expected_status = case.get("expected_status", "success")
        record = {"id": case["id"], "question": case["question"], "http_status": http_status,
                  "status": result.get("status"), "query": result.get("query"), "unit": result.get("unit"),
                  "model_calls": result.get("model_calls"), "eval_time": result.get("eval_time"),
                  "answer_warnings": result.get("answer", {}).get("warnings", [])}
        if expected_status == "success" and result.get("status") == "success":
            expected = client.query(case["gold_query"], manifest["eval_time"])
            record["comparison"] = compare_results(expected, result["execution_result"], case.get("epsilon_abs", 1e-9)).as_json()
            record["unit_correct"] = result["unit"] == case["expected_unit"]
            record["passed"] = http_status == 200 and record["comparison"]["matched"] and record["unit_correct"] and result.get("eval_time") == manifest["eval_time"]
        else:
            record["passed"] = expected_status == "needs_clarification" and http_status == 422 and result.get("status") == expected_status and not result.get("query") and result.get("execution_result") is None
        record["response_sha256"] = fingerprint(result)
        records.append(record)
    if not records:
        raise ValueError("Question input is empty")
    evidence = {"kind": "real_windows_v4_http_development_checks", "official": False,
                "created_at_utc": datetime.now(timezone.utc).isoformat(), "mode": args.mode,
                "input_sha256": file_hash(source), "ui_status": status, "replay": replay,
                "passed": all(r["passed"] for r in records), "passed_count": sum(r["passed"] for r in records),
                "total": len(records), "records": records}
    write_json(args.output, evidence)
    print(json.dumps({k: v for k, v in evidence.items() if k not in {"records", "replay", "ui_status"}}, ensure_ascii=False, indent=2))
    return 0 if evidence["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/questions/development.jsonl")
    parser.add_argument("--capture-dir", default="nl_lab/runtime/datasetfnl")
    parser.add_argument("--ui-url", default="http://127.0.0.1:8765")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--mode", choices=("semantic", "hybrid", "hybrid_ft"), default="semantic")
    parser.add_argument("--model", default="qwen2.5:3b-instruct-q4_k_m",
                        help="Model configured in the running UI for hybrid/hybrid_ft checks")
    parser.add_argument("--output", default="nl_lab/runtime/windows/ui_check.json")
    args = parser.parse_args()
    try:
        return run(args)
    except (ValueError, OSError, RuntimeError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
