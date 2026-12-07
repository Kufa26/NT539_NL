"""Exercise the running demo over HTTP using development B2 questions and frozen gold."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.exact_match import compare_results
from nl2promql.common import ROOT
from nl2promql.executor import PrometheusClient
from nl2promql.verification import verify_replay


def check(capture, ui_url, prometheus_url, output):
    _, manifest, preflight = verify_replay(capture, PrometheusClient(prometheus_url))
    client = PrometheusClient(prometheus_url)
    with urlopen(ui_url.rstrip("/") + "/", timeout=20) as response:
        if b"/api/ask" not in response.read():
            raise ValueError("Demo HTML did not contain the question endpoint")
    with urlopen(ui_url.rstrip("/") + "/api/status", timeout=20) as response:
        status = json.load(response)
    if status["eval_time"] != manifest["eval_time"] or status["schema_status"] != "capture_verified":
        raise ValueError("UI uses a different evaluation time or an unverified schema")
    cases = {r["id"]: r for r in (json.loads(l) for l in
             (ROOT / "data/questions/development.jsonl").read_text(encoding="utf-8").splitlines())}
    evidence = []
    for question_id in ("L1_01", "L2_02", "L3_03", "L3_04", "L2_04"):
        case = cases[question_id]
        request = {"question": case["question"], "mode": "B2"}
        body = json.dumps(request, ensure_ascii=False).encode("utf-8")
        req = Request(ui_url.rstrip("/") + "/api/ask", data=body,
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=20) as response:
                result = json.load(response)
        except HTTPError as exc:
            result = json.loads(exc.read().decode("utf-8"))
            if question_id != "L2_04" or exc.code != 422:
                raise ValueError("Demo request failed: " + str(result)) from exc
        if question_id == "L2_04":
            if result["status"] != "needs_clarification" or result["query"]:
                raise ValueError("Unsupported B2 question did not decline explicitly")
            evidence.append({"id": question_id, "request": request, "response": result,
                             "expected_behavior": "explicit_unsupported_not_an_empty_success"})
            continue
        if result["status"] != "success" or result["eval_time"] != manifest["eval_time"]:
            raise ValueError("Unexpected demo result status or time: " + question_id)
        gold = client.query(case["gold_query"], manifest["eval_time"])
        actual = client.query(result["query"], manifest["eval_time"])
        matched = compare_results(gold, actual, case["epsilon_abs"]).matched
        if not matched or result["unit"] != case["expected_unit"]:
            raise ValueError("Demo result or unit did not match development reference: " + question_id)
        evidence.append({"id": question_id, "request": request, "response": result,
                         "matched_development_reference": matched,
                         "result_count": len(actual["result"])})
    report = {"passed": True, "status": status, "preflight": preflight,
              "kind": "HTTP_B2_development_smoke_not_LLM_accuracy", "model_calls": 0,
              "cases": evidence}
    Path(output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    return {"passed": True, "cases": len(evidence), "model_calls": 0,
            "empty_cases": sum(r.get("result_count") == 0 for r in evidence),
            "unsupported_cases": sum("expected_behavior" in r for r in evidence)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--ui-url", default="http://127.0.0.1:8765")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.capture_dir, args.ui_url, args.prometheus_url, args.output), indent=2))
