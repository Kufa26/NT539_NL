"""Separate synthetic fault-injection exercise using real model repair and replay execution."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import fingerprint, write_json
from nl2promql.examples import load_examples, rank_examples
from nl2promql.executor import PrometheusClient
from nl2promql.generator import Generation, build_messages
from nl2promql.llm import OllamaClient
from nl2promql.pipeline import ask
from nl2promql.verification import verify_replay
from evaluation.exact_match import compare_results


def exercise(capture, model_name, output, prometheus_url):
    prometheus = PrometheusClient(prometheus_url)
    registry, manifest, preflight = verify_replay(capture, prometheus)
    model = OllamaClient(model_name, os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
    bank = load_examples(Path(__file__).resolve().parents[1] / "data/questions/development.jsonl", registry)
    question = "Trạng thái vận hành của eth1 trên R3 là gì?"
    examples = rank_examples(bank, registry.select(question), question)
    messages = build_messages(question, manifest["eval_time"], registry.context(registry.select(question)), examples)
    correct_query = 'ifOperStatus{job="nl_lab",device="R3",ifName="eth1"}'
    faults = {"wrong_label": 'ifOperStatus{job="nl_lab",router="R3",ifName="eth1"}',
              "wrong_metric": 'ifOperStatu{job="nl_lab",device="R3",ifName="eth1"}',
              "parse_error": correct_query + " +", "invalid_json_contract": None}
    reference, records = prometheus.query(correct_query, manifest["eval_time"]), []
    for kind, query in faults.items():
        content = json.dumps(Generation(query=query, unit="enum", metrics=["ifOperStatus"]).as_json()) if query else '{"query":"missing fields"}'
        synthetic = {"messages_sha256": fingerprint(messages), "response": {
            "content": content, "latency_seconds": 0, "prompt_tokens": 0, "completion_tokens": 0,
            "origin": "synthetic_fault_not_model_generation"}}
        result = ask(question, manifest["eval_time"], registry, mode="Full", model=model,
                     prometheus=prometheus, examples=bank, initial_response=synthetic)
        attempts = result.get("attempts", [])
        final = attempts[-1].get("result") if attempts else None
        matched = final is not None and compare_results(reference, final, 0).matched and result["unit"] == "enum"
        records.append({"fault": kind, "matched_reference_after_repair": matched, "prediction": result})
    report = {"experiment_kind": "synthetic_fault_repair_not_natural_benchmark", "preflight": preflight,
              "initial_candidate_origin": "injected by test tool; subsequent candidates are actual Ollama responses",
              "total": len(records), "repaired_correctly": sum(r["matched_reference_after_repair"] for r in records), "records": records}
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091")
    args = parser.parse_args()
    result = exercise(args.capture_dir, args.model, args.output, args.prometheus_url)
    print(json.dumps({k: v for k, v in result.items() if k != "records"}, indent=2))
