"""Command line for local question answering and development evaluation."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from .capture import load_capture
from .common import ROOT, read_json, timestamp
from .examples import load_examples
from .executor import PrometheusClient
from .llm import OllamaClient
from .pipeline import MODES, ask
from .schema import SchemaRegistry


def _registry(args):
    capture = getattr(args, "capture_dir", None) or os.environ.get("NL_CAPTURE_DIR")
    if capture:
        registry, manifest = load_capture(capture)
        return registry, manifest, True
    path = Path(getattr(args, "schema", None) or os.environ.get("NL_SCHEMA", ROOT / "nl_lab/catalog/metrics.json"))
    return SchemaRegistry.load(path), {}, False


def _timestamp(args, manifest):
    value = getattr(args, "eval_time", None)
    if value is None:
        value = manifest["eval_time"] if manifest else datetime.now(timezone.utc).timestamp()
    value = timestamp(value)
    if manifest and not manifest.get("start_time", 0) <= value <= manifest.get("end_time", manifest["eval_time"]):
        raise ValueError("Evaluation time must fall inside the capture window")
    return value


def _examples(registry, path=None):
    candidate_path = Path(path or ROOT / "data/questions/development.jsonl")
    return load_examples(candidate_path, registry=registry)


def _clients(args, needs_model):
    prometheus = PrometheusClient(getattr(args, "prometheus_url", None) or os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9091"),
                                  getattr(args, "query_timeout", 15))
    model = None
    if needs_model:
        model = OllamaClient(getattr(args, "model", None) or os.environ.get("NL_MODEL"),
                             os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
                             float(os.environ.get("OLLAMA_TIMEOUT", "120")))
        model.prometheus = prometheus
    return model, prometheus


def command_ask(args):
    registry, manifest, captured = _registry(args)
    eval_time = _timestamp(args, manifest)
    model, prometheus = _clients(args, args.mode != "B2")
    if args.no_execute:
        prometheus = None
    examples = _examples(registry, args.examples) if args.mode in {"B3", "B4b", "Full"} else []
    result = ask(args.question, eval_time, registry, mode=args.mode, model=model, prometheus=prometheus,
                 examples=examples, max_repairs=args.max_repairs, execute=not args.no_execute)
    result["schema_status"] = "capture_verified" if captured else "catalog_unverified"
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in {"success", "generated_unexecuted", "needs_clarification"} else 2


def command_schema(args):
    registry, manifest, captured = _registry(args)
    print(json.dumps({"source": "capture" if captured else "catalog_unverified", "capture_id": manifest.get("capture_id"),
                      "eval_time": manifest.get("eval_time"), **registry.context()}, ensure_ascii=False, indent=2))
    return 0


def command_evaluate(args):
    from evaluation.benchmark import run_benchmark
    from .verification import verify_replay
    registry, manifest, captured = _registry(args)
    if not captured:
        raise ValueError("Evaluation requires a verified --capture-dir and its frozen schema")
    if not manifest.get("one_hour_history_available"):
        raise ValueError("Capture does not certify one-hour history; use a capture that passed the lab quality check")
    eval_time = _timestamp(args, manifest)
    modes = args.modes or ["B1", "B2", "B3", "B4a", "B4b", "Full"]
    invalid = sorted(set(modes) - MODES)
    if invalid:
        raise ValueError("Unknown configurations: " + ", ".join(invalid))
    model, prometheus = _clients(args, any(mode != "B2" for mode in modes))
    _, _, preflight = verify_replay(args.capture_dir or os.environ.get("NL_CAPTURE_DIR"), prometheus)
    examples = _examples(registry, args.examples)
    output = run_benchmark(args.input, args.output_dir, registry, manifest, eval_time, modes,
                           prometheus, model, examples, args.epsilon_abs, args.max_repairs,
                           resume=args.resume, official=args.official, preflight=preflight)
    print(json.dumps(output["summary"], ensure_ascii=False, indent=2))
    return 0 if output["summary"]["gold_query_errors"] == 0 else 2


def parser():
    root = argparse.ArgumentParser(prog="nl-promql", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, function in (("ask", command_ask), ("schema", command_schema), ("evaluate", command_evaluate)):
        sub = commands.add_parser(name)
        sub.add_argument("--capture-dir", help="Verified capture folder; defaults to NL_CAPTURE_DIR")
        sub.add_argument("--schema", help="Unverified catalog JSON when no capture is loaded")
        sub.set_defaults(func=function)
        if name == "ask":
            sub.add_argument("--question", required=True)
            sub.add_argument("--mode", choices=sorted(MODES), default="Full")
            sub.add_argument("--model", help="Ollama model already installed locally")
            sub.add_argument("--examples", help="Reviewed development JSONL; defaults to data/questions/development.jsonl")
            sub.add_argument("--max-repairs", type=int, default=3)
            sub.add_argument("--eval-time", help="Unix timestamp or timezone-qualified ISO-8601")
            sub.add_argument("--no-execute", action="store_true", help="Only generate and validate; do not call Prometheus")
        elif name == "schema":
            pass
        else:
            sub.add_argument("--input", required=True, type=Path, help="JSONL: id, level, question, gold_query, optional epsilon_abs")
            sub.add_argument("--output-dir", required=True, type=Path)
            sub.add_argument("--modes", nargs="+", choices=sorted(MODES))
            sub.add_argument("--model", help="Ollama model already installed locally")
            sub.add_argument("--examples")
            sub.add_argument("--max-repairs", type=int, default=3)
            sub.add_argument("--eval-time", help="Defaults to manifest.eval_time")
            sub.add_argument("--epsilon-abs", type=float, default=1e-9)
            sub.add_argument("--resume", action="store_true", help="Continue identical checkpoint; rejects changed code/data/model")
            sub.add_argument("--official", action="store_true", help="Require 80 locked questions and two independent human reviewers")
        sub.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9091"))
        sub.add_argument("--query-timeout", type=float, default=15)
    return root


def main(argv=None):
    # Keep CLI output usable when invoked from Windows PowerShell with a legacy code page.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, OSError):
        pass
    cli = parser()
    try:
        args = cli.parse_args(argv)
        return args.func(args)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
