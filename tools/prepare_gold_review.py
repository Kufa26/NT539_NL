"""Export blank independent-review worksheets without exposing gold or model outputs."""
import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import ROOT, file_hash, fingerprint


def prepare(output):
    output = Path(output)
    rows, inputs = [], {}
    for split in ("development", "test"):
        path = ROOT / "data/questions" / (split + ".jsonl")
        inputs[path.name] = file_hash(path)
        for line in path.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            rows.append({"id": case["id"], "split": split, "level": case["level"],
                         "question": case["question"], "question_sha256": fingerprint(case["question"]),
                         "eval_time": case["eval_time"], "schema_sha256": case["schema_sha256"],
                         "reviewer": "", "independent_query": "", "proposed_unit": "",
                         "decision": "", "notes": ""})
    output.mkdir(parents=True, exist_ok=False)
    files = {}
    for name in ("reviewer_a.csv", "reviewer_b.csv"):
        path = output / name
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        files[name] = file_hash(path)
    manifest = {"kind": "blank_independent_gold_review_worksheets", "questions_per_sheet": len(rows),
                "question_hash_policy": "nl2promql.common.fingerprint(question string)",
                "inputs_sha256": inputs, "files_sha256": files,
                "gold_queries_included": False, "model_predictions_included": False,
                "review_status": "not_started; blank worksheets are not approvals"}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                         encoding="utf-8", newline="\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output_dir), indent=2))
