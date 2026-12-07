"""Recompute scores and verify per-question provenance of a finished benchmark."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.benchmark import load_cases
from evaluation.exact_match import compare_results
from nl2promql.common import ROOT, file_hash, fingerprint, read_json, write_json


def audit(directory, input_path):
    directory = Path(directory)
    summary, manifest = read_json(directory / "summary.json"), read_json(directory / "run_manifest.json")
    cases = {r["id"]: r for r in load_cases(input_path)}
    if manifest["status"] != "complete" or file_hash(input_path) != manifest["config"]["input_sha256"]:
        raise ValueError("Incomplete run or changed input")
    dev = {r["id"] for r in load_cases(ROOT / "data/questions/development.jsonl")}
    modes = {}
    identities = set()
    by_mode = {}
    for mode in manifest["config"]["modes"]:
        path = directory / (mode + ".jsonl")
        if file_hash(path) != manifest["outputs_sha256"][path.name]:
            raise ValueError("Output hash mismatch: " + path.name)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if Counter(r["id"] for r in rows) != Counter(list(cases)):
            raise ValueError("Incomplete/duplicate IDs in " + mode)
        by_mode[mode] = {r["id"]: r for r in rows}
        matched = initial_matched = 0
        for row in rows:
            if row.get("record_sha256") != fingerprint({k: v for k, v in row.items() if k != "record_sha256"}):
                raise ValueError("Record hash mismatch: " + row["id"])
            if row["gold_error"] or row["eval_time"] != summary["eval_time"]:
                raise ValueError("Gold error or inconsistent timestamp")
            pred = row["prediction"]
            if pred.get("model"):
                identities.add(fingerprint(pred["model"]))
            attempts = pred.get("attempts", [])
            if len(attempts) > (4 if mode in {"Full", "B4a", "B4b"} else 1):
                raise ValueError("Repair budget exceeded")
            for attempt in attempts:
                if set(attempt.get("example_ids", [])) - dev:
                    raise ValueError("Example ID is not from development")
                if row["id"] in attempt.get("example_ids", []):
                    raise ValueError("A question received its own gold as an example")
            def matched_result(attempt):
                result = attempt.get("result")
                return result is not None and compare_results(row["gold_result"], result, row["epsilon_abs"]).matched
            initial = bool(attempts) and matched_result(attempts[0])
            final = bool(attempts) and matched_result(attempts[-1])
            if (initial, final) != (row["initial_match"], row["matched"]):
                raise ValueError("Stored score differs from recomputed score: " + row["id"])
            matched += final
            initial_matched += initial
        stats = summary["modes"][mode]
        if (matched, initial_matched, len(rows)) != (stats["matched"], stats["initial_matched"], stats["total"]):
            raise ValueError("Summary arithmetic differs from records: " + mode)
        modes[mode] = {"rows": len(rows), "matched": matched, "initial_matched": initial_matched}
    shared = 0
    if "B3" in by_mode and "Full" in by_mode:
        for key in cases:
            b3 = by_mode["B3"][key]["prediction"].get("attempts", [])
            full = by_mode["Full"][key]["prediction"].get("attempts", [])
            if b3 and full and b3[0].get("model_response"):
                if b3[0].get("model_response") != full[0].get("model_response") or b3[0].get("messages_sha256") != full[0].get("messages_sha256"):
                    raise ValueError("B3/Full initial responses differ: " + key)
                shared += 1
    if len(identities) > 1:
        raise ValueError("LLM configurations used different model identities/options")
    result = {"passed": True, "rows": sum(v["rows"] for v in modes.values()), "modes": modes,
              "shared_b3_full_initial": shared, "single_model_identity": len(identities) <= 1,
              "human_dual_review": "pending" if not summary["reviewed_test_set"] else "complete",
              "config_sha256": summary["config_sha256"]}
    write_json(directory / "audit.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--input", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.directory, args.input), indent=2))
