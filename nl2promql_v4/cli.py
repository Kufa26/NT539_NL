"""Windows-compatible local query command line, defaulting to semantic v4."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from nl2promql.capture import load_capture
from nl2promql.common import ROOT, timestamp
from nl2promql.executor import PrometheusClient
from nl2promql.schema import SchemaRegistry

from .pipeline import IntentOllamaClient, MODES, ask


def load_context(capture_dir=None, schema=None):
    capture_dir = capture_dir or os.environ.get("NL_CAPTURE_DIR")
    if capture_dir:
        registry, manifest = load_capture(capture_dir)
        return registry, manifest, True
    return SchemaRegistry.load(schema or ROOT / "nl_lab/catalog/metrics.json"), {}, False


def evaluation_time(value, manifest):
    fixed = manifest.get("eval_time", datetime.now(timezone.utc).timestamp())
    result = timestamp(fixed if value in (None, "") else value)
    if manifest and not manifest.get("start_time", 0) <= result <= manifest.get("end_time", fixed):
        raise ValueError("Evaluation time must fall inside the capture window")
    if manifest and result != timestamp(fixed):
        raise ValueError("v4 snapshot queries use the fixed manifest eval_time; alternate timestamps are not supported")
    return result


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError):
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("ask", "schema"):
        sub = commands.add_parser(name)
        sub.add_argument("--capture-dir")
        sub.add_argument("--schema")
        if name == "ask":
            sub.add_argument("--question", required=True)
            sub.add_argument("--mode", choices=sorted(MODES), default="semantic")
            sub.add_argument("--model", default=os.environ.get("NL_MODEL"))
            sub.add_argument("--ollama-url", default=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
            sub.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9091"))
            sub.add_argument("--eval-time", help="Fixed manifest eval_time only when a capture is loaded")
            sub.add_argument("--no-execute", action="store_true")
    args = parser.parse_args(argv)
    try:
        registry, manifest, captured = load_context(args.capture_dir, args.schema)
        if args.command == "schema":
            result = {"source": "capture" if captured else "catalog_unverified", "capture_id": manifest.get("capture_id"),
                      "eval_time": manifest.get("eval_time"), **registry.context()}
        else:
            model = IntentOllamaClient(args.model, args.ollama_url) if args.mode in {"hybrid", "hybrid_ft"} and args.model else None
            client = None if args.no_execute else PrometheusClient(args.prometheus_url)
            result = ask(args.question, evaluation_time(args.eval_time, manifest), registry,
                         mode=args.mode, model=model, prometheus=client, execute=not args.no_execute)
            result["schema_status"] = "capture_verified" if captured else "catalog_unverified"
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if result.get("status") == "failed" else 0
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 1
