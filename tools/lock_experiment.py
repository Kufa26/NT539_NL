"""Freeze a completed development configuration and check it before test evaluation."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import ROOT, file_hash, fingerprint, read_json, write_json


def code_hash():
    files = sorted(p for folder in ("nl2promql", "evaluation") for p in (ROOT / folder).rglob("*")
                   if p.suffix in {".py", ".txt", ".html"} and "__pycache__" not in p.parts)
    return fingerprint({p.relative_to(ROOT).as_posix(): file_hash(p) for p in files})


def create(development_run, output):
    path = Path(output)
    if path.exists():
        raise ValueError("Choose a new lock filename; existing lock will not be overwritten")
    manifest = read_json(Path(development_run) / "run_manifest.json")
    config = manifest["config"]
    if manifest.get("status") != "complete" or config["code_sha256"] != code_hash():
        raise ValueError("Complete development on the current code before creating the lock")
    if config["input_sha256"] != file_hash(ROOT / "data/questions/development.jsonl"):
        raise ValueError("Development run does not match the current development questions")
    if config.get("model") is None:
        raise ValueError("A full model development run is required")
    expected_modes = {"B1", "B2", "B3", "B4a", "B4b", "Full"}
    if set(config["modes"]) != expected_modes:
        raise ValueError("Run all six configurations on development before locking")
    question_lock = read_json(ROOT / "data/questions/lock.json")
    if question_lock["test_sha256"] != file_hash(ROOT / "data/questions/test.jsonl"):
        raise ValueError("Test questions changed since their technical freeze")
    locked = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "status": "provisional_pending_human_dual_review",
              "development_manifest_sha256": file_hash(Path(development_run) / "run_manifest.json"),
              "development_config_sha256": manifest["config_sha256"], "config": config,
              "test_sha256": question_lock["test_sha256"],
              "development_sha256": file_hash(ROOT / "data/questions/development.jsonl"),
              "few_shot_source": "data/questions/development.jsonl only", "no_test_tuning": True}
    write_json(path, locked)
    return locked


def check(path, check_model=False):
    lock = read_json(path)
    if lock["config"]["code_sha256"] != code_hash():
        raise ValueError("Code/prompt differs from experiment lock")
    for key, name in (("test_sha256", "test.jsonl"), ("development_sha256", "development.jsonl")):
        if lock[key] != file_hash(ROOT / "data/questions" / name):
            raise ValueError("Question set changed: " + name)
    if check_model:
        from nl2promql.llm import OllamaClient
        expected = lock["config"]["model"]
        model = OllamaClient(os.environ.get("NL_MODEL") or expected["model"], os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
        if model.identity() != expected:
            raise ValueError("Model/digest/options/server version differs from experiment lock")
    return {"passed": True, "model": lock["config"]["model"], "eval_time": lock["config"]["eval_time"],
            "test_sha256": lock["test_sha256"], "status": lock["status"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create_parser = commands.add_parser("create")
    create_parser.add_argument("--development-run", required=True, type=Path)
    create_parser.add_argument("--output", default="data/experiment.lock.json", type=Path)
    check_parser = commands.add_parser("check")
    check_parser.add_argument("path", nargs="?", default="data/experiment.lock.json", type=Path)
    check_parser.add_argument("--with-model", action="store_true")
    args = parser.parse_args()
    try:
        result = create(args.development_run, args.output) if args.command == "create" else check(args.path, args.with_model)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, str(exc) + "\n")
