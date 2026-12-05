#!/usr/bin/env python3
"""Validate question JSONL shape without claiming that gold queries are correct."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    required = ("id", "level", "question", "gold_query", "expected_unit", "expected_behavior", "scenario",
                "split", "eval_time", "schema_version", "review_status")
    seen, counts = set(), {}
    try:
        with args.path.open(encoding="utf-8-sig") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict) or any(key not in row for key in required):
                    raise ValueError("line %d is missing a required field" % line_no)
                if not isinstance(row["id"], str) or not row["id"].strip():
                    raise ValueError("id must be a non-empty string on line %d" % line_no)
                if row["id"] in seen:
                    raise ValueError("duplicate id: " + row["id"])
                seen.add(row["id"])
                if not isinstance(row["level"], str) or row["level"] not in {"L1", "L2", "L3", "L4", "L5"}:
                    raise ValueError("invalid level on line %d" % line_no)
                if not isinstance(row["question"], str) or not row["question"].strip() or not isinstance(row["gold_query"], str) or not row["gold_query"].strip():
                    raise ValueError("question and gold_query must be non-empty strings on line %d" % line_no)
                if not isinstance(row["split"], str) or row["split"] not in {"development", "test"}:
                    raise ValueError("split must be development or test on line %d" % line_no)
                for key in ("expected_unit", "expected_behavior", "scenario", "review_status"):
                    if not isinstance(row[key], str) or not row[key].strip():
                        raise ValueError("%s must be a non-empty string on line %d" % (key, line_no))
                if row["schema_version"] is not None and not isinstance(row["schema_version"], str):
                    raise ValueError("schema_version must be a string or null on line %d" % line_no)
                value = row["eval_time"]
                if value is not None:
                    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                        raise ValueError("eval_time must be a timestamp or null on line %d" % line_no)
                    if isinstance(value, str):
                        try:
                            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                        except ValueError as exc:
                            raise ValueError("invalid eval_time on line %d" % line_no) from exc
                        if parsed.tzinfo is None:
                            raise ValueError("eval_time string must include a timezone on line %d" % line_no)
                    elif not math.isfinite(value) or value < 0:
                        raise ValueError("invalid eval_time on line %d" % line_no)
                epsilon = row.get("epsilon_abs")
                if epsilon is not None and (isinstance(epsilon, bool) or not isinstance(epsilon, (int, float))
                                            or not math.isfinite(epsilon) or epsilon < 0):
                    raise ValueError("invalid epsilon_abs on line %d" % line_no)
                counts[(row["split"], row["level"])] = counts.get((row["split"], row["level"]), 0) + 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("invalid: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps({"valid_shape": True, "total": len(seen), "counts": {"%s/%s" % k: value for k, value in sorted(counts.items())},
                      "review_statuses": "must still be checked independently"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
