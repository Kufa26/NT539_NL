#!/usr/bin/env python3
"""Run predicted and gold PromQL at one fixed Prometheus evaluation time."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    from .exact_match import compare_results
except ImportError:  # Also allow: python evaluation/run.py
    from exact_match import compare_results


class PrometheusClient:
    def __init__(self, base_url: str, timeout: float = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def query(self, expression: str, eval_time: float) -> dict[str, Any]:
        body = urlencode({"query": expression, "time": str(eval_time), "timeout": "%ss" % self.timeout}).encode()
        request = Request(self.base_url + "/api/v1/query", data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urlopen(request, timeout=self.timeout + 5) as response:
                payload = json.load(response)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError("HTTP %s: %s" % (exc.code, detail)) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError("Prometheus request failed: %s" % exc) from exc
        if payload.get("status") != "success" or not isinstance(payload.get("data"), dict):
            error_type = payload.get("errorType", "api_error")
            error = payload.get("error", "Unexpected Prometheus response")
            raise RuntimeError("%s: %s" % (error_type, error))
        return payload["data"]


def load_cases(path: Path) -> list[dict[str, Any]]:
    cases, seen = [], set()
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                case = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid JSON on line %s: %s" % (line_number, exc)) from exc
            required = ("id", "level", "gold_query", "predicted_query")
            if not isinstance(case, dict) or any(not isinstance(case.get(key), str) or not case[key].strip() for key in required):
                raise ValueError("Line %s must contain non-empty string fields: %s" % (line_number, ", ".join(required)))
            if case["id"] in seen:
                raise ValueError("Duplicate question id on line %s: %s" % (line_number, case["id"]))
            seen.add(case["id"])
            epsilon = case.get("epsilon_abs")
            if epsilon is not None and (isinstance(epsilon, bool) or not isinstance(epsilon, (int, float))
                                        or not math.isfinite(epsilon) or epsilon < 0):
                raise ValueError("epsilon_abs must be a finite, non-negative number on line %s" % line_number)
            cases.append(case)
    if not cases:
        raise ValueError("Input contains no evaluation cases")
    return cases


def run_cases(client: Any, cases: list[dict[str, Any]], eval_time: float, default_epsilon_abs: float) -> list[dict[str, Any]]:
    outcomes = []
    for case in cases:
        row: dict[str, Any] = {key: case[key] for key in ("id", "level", "question", "unit", "gold_query", "predicted_query") if key in case}
        row["eval_time"] = eval_time
        epsilon = case.get("epsilon_abs", default_epsilon_abs)
        row["epsilon_abs"] = epsilon
        errors = {}
        try:
            row["expected_result"] = client.query(case["gold_query"], eval_time)
        except Exception as exc:
            errors["gold_query"] = str(exc)
        try:
            row["actual_result"] = client.query(case["predicted_query"], eval_time)
        except Exception as exc:
            errors["predicted_query"] = str(exc)
        if errors:
            row["status"] = "query_error"
            row["errors"] = errors
            row["matched"] = False
        else:
            comparison = compare_results(row["expected_result"], row["actual_result"], epsilon)
            row["status"] = "scored"
            row["matched"] = comparison.matched
            row["comparison"] = comparison.as_json()
        outcomes.append(row)
    return outcomes


def summarize(outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    by_level: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "matched": 0, "query_errors": 0})
    for row in outcomes:
        level = by_level[row["level"]]
        level["total"] += 1
        level["matched"] += int(row["matched"])
        level["query_errors"] += int(row["status"] == "query_error")
    level_report = {}
    for name in sorted(by_level):
        values = by_level[name]
        values["ex"] = values["matched"] / values["total"] if values["total"] else 0.0
        level_report[name] = values
    total = len(outcomes)
    matched = sum(row["matched"] for row in outcomes)
    return {
        "total": total,
        "matched": matched,
        "query_errors": sum(row["status"] == "query_error" for row in outcomes),
        "ex": matched / total if total else 0.0,
        "by_level": level_report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="JSONL rows with id, level, gold_query and predicted_query")
    parser.add_argument("--output-dir", required=True, type=Path, help="New directory for details.jsonl and summary.json")
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9091", help="Use the isolated replay Prometheus by default")
    parser.add_argument("--eval-time", required=True, type=float, help="Unix timestamp from the capture manifest")
    parser.add_argument("--epsilon-abs", type=float, default=1e-9,
                        help="Development fallback; set epsilon_abs per case for official unit-aware scoring")
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args(argv)
    if not math.isfinite(args.eval_time) or not math.isfinite(args.epsilon_abs) or args.epsilon_abs < 0:
        parser.error("eval-time must be finite and epsilon-abs finite and non-negative")
    if not 0 < args.timeout <= 120 or not math.isfinite(args.timeout):
        parser.error("timeout must be finite and between 0 and 120 seconds")
    if args.output_dir.exists():
        parser.error("output-dir already exists; choose a new directory before executing queries")
    try:
        cases = load_cases(args.input)
        outcomes = run_cases(PrometheusClient(args.prometheus_url, args.timeout), cases, args.eval_time, args.epsilon_abs)
        summary = summarize(outcomes)
        summary.update({"eval_time": args.eval_time,
                        "eval_time_utc": datetime.fromtimestamp(args.eval_time, timezone.utc).isoformat(),
                        "prometheus_url": args.prometheus_url.rstrip("/"),
                        "input": args.input.name,
                        "epsilon_abs_default": args.epsilon_abs,
                        "created_at_utc": datetime.now(timezone.utc).isoformat()})
        args.output_dir.mkdir(parents=True, exist_ok=False)
        with (args.output_dir / "details.jsonl").open("w", encoding="utf-8") as stream:
            for row in outcomes:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["query_errors"] == 0 else 2
    except (OSError, ValueError, RuntimeError) as exc:
        print("evaluation failed: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
