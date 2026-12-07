"""Check one real structured generation before starting a long experiment."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import write_json
from nl2promql.generator import Generation, build_messages
from nl2promql.llm import OllamaClient


def preflight(model_name, output):
    client = OllamaClient(model_name, os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
                          float(os.environ.get("OLLAMA_TIMEOUT", "120")))
    identity = client.identity()
    response = client.generate(build_messages("Chưa cung cấp câu hỏi giám sát. Hãy yêu cầu làm rõ.", 1796617999.0658598))
    generation = Generation.parse(response["content"])
    report = {"passed": True, "kind": "model_preflight_and_warmup_excluded_from_benchmark_calls", "model": identity,
              "response": response, "parsed_generation": generation.as_json()}
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = preflight(args.model, args.output)
    print(json.dumps({k: v for k, v in result.items() if k not in {"response", "parsed_generation"}}, indent=2))
