"""Tests for same-dataset, same-time architecture prediction scoring."""
import json
import argparse
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evaluate_architecture_predictions as evaluation
from nl2promql.common import ROOT
from nl2promql.schema import SchemaRegistry


class RecordingClient:
    def __init__(self):
        self.calls = []

    def query(self, query, eval_time):
        self.calls.append((query, eval_time))
        value = "1" if "ifOperStatus" in query else "42"
        return {"resultType": "vector", "result": [{"metric": {"device": "R3"}, "value": [eval_time, value]}]}


class ArchitectureEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = SchemaRegistry(json.loads((ROOT / "data/schema.datasetfnl.json").read_text(encoding="utf-8")))
        cls.source = [json.loads(line) for line in (ROOT / "data/questions/development.jsonl").read_text(encoding="utf-8-sig").splitlines()]
        cls.cases = [dict(cls.source[0]), dict(cls.source[1])]

    def test_load_dataset_validates_schema_and_fixed_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.jsonl"
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.cases), encoding="utf-8")
            cases = evaluation.load_dataset(path, self.schema)
            self.assertEqual([row["id"] for row in cases], [row["id"] for row in self.cases])
            bad = [dict(self.cases[0]), dict(self.cases[1], eval_time=self.cases[1]["eval_time"] + 1)]
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "one fixed evaluation timestamp"):
                evaluation.load_dataset(path, self.schema)
            path.write_text(json.dumps(dict(self.cases[0], level="L6"), ensure_ascii=False) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsupported level"):
                evaluation.load_dataset(path, self.schema)

    def test_predictions_must_match_shared_ids_and_order(self):
        expected = [{"id": row["id"]} for row in self.cases]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "predictions.jsonl"
            rows = [dict(id=row["id"], predicted_query=row["gold_query"]) for row in self.cases]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            self.assertEqual(list(evaluation.load_predictions(path, expected)), [row["id"] for row in expected])
            path.write_text("".join(json.dumps(row) + "\n" for row in reversed(rows)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "same question order"):
                evaluation.load_predictions(path, expected)
            invalid_latency = [dict(rows[0], latency_seconds=-0.1), rows[1]]
            path.write_text("".join(json.dumps(row) + "\n" for row in invalid_latency), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "latency_seconds"):
                evaluation.load_predictions(path, expected)

    def test_schema_rejection_does_not_execute_prediction(self):
        client = RecordingClient()
        cases = [self.cases[0]]
        predictions = {cases[0]["id"]: {"predicted_query": 'unknown_metric{job="nl_lab"}'}}
        rows = evaluation.score_predictions(client, cases, predictions, self.schema)
        self.assertEqual(rows[0]["status"], "schema_rejected")
        self.assertEqual(client.calls, [])

    def test_execution_match_uses_shared_timestamp_and_unit_only_when_provided(self):
        client = RecordingClient()
        cases = [self.cases[0]]
        cases[0]["gold_query"] = 'ifOperStatus{job="nl_lab",device="R3",ifName="eth1"}'
        predictions = {cases[0]["id"]: {"predicted_query": cases[0]["gold_query"], "unit": "enum"}}
        rows = evaluation.score_predictions(client, cases, predictions, self.schema)
        self.assertEqual(rows[0]["status"], "scored")
        self.assertTrue(rows[0]["matched"])
        self.assertTrue(rows[0]["unit_checked"])
        self.assertTrue(rows[0]["unit_match"])
        self.assertEqual({time for _, time in client.calls}, {cases[0]["eval_time"]})

    def test_summary_keeps_clarification_schema_error_and_unit_counts_separate(self):
        summary = evaluation.summarize([
            {"id": "a", "level": "L1", "matched": True, "status": "scored", "unit_checked": False},
            {"id": "b", "level": "L2", "matched": False, "status": "empty_prediction", "unit_checked": True},
            {"id": "c", "level": "L3", "matched": False, "status": "schema_rejected", "unit_checked": True},
            {"id": "d", "level": "L4", "matched": False, "status": "query_error", "unit_checked": False},
        ])
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["matched"], 1)
        self.assertEqual(summary["needs_clarification"], 1)
        self.assertEqual(summary["schema_rejected"], 1)
        self.assertEqual(summary["query_errors"], 1)
        self.assertEqual(summary["unit_checked"], 2)

    def test_model_names_cannot_escape_details_directory(self):
        with self.assertRaisesRegex(argparse.ArgumentTypeError, "safe NAME=PATH"):
            evaluation.parse_prediction_arg("../outside=predictions.jsonl")

    def test_prediction_latency_and_token_metrics_are_validated_and_summarized(self):
        rows = [
            {"id": "a", "level": "L1", "matched": True, "status": "scored", "unit_checked": False,
             "inference_latency_seconds": 0.5, "model_calls": 1, "prompt_tokens": 12, "completion_tokens": 8},
            {"id": "b", "level": "L1", "matched": False, "status": "empty_prediction", "unit_checked": False,
             "inference_latency_seconds": 1.0, "model_calls": 1, "prompt_tokens": 10, "completion_tokens": 0},
        ]
        summary = evaluation.summarize(rows)
        self.assertEqual(summary["inference_latency_count"], 2)
        self.assertEqual(summary["inference_latency_mean_seconds"], 0.75)
        self.assertEqual(summary["inference_latency_p95_seconds"], 1.0)
        self.assertEqual(summary["model_calls"], 2)
        self.assertEqual(summary["completion_tokens"], 8)

    def test_replay_contract_checks_schema_time_and_capture(self):
        cases = [dict(self.cases[0])]
        evidence = {"capture_id": cases[0]["capture_id"], "eval_time": cases[0]["eval_time"],
                    "schema_sha256": self.schema.digest, "scraping_disabled": True}
        with patch("tools.windows_lab.verify_replay", return_value=evidence):
            self.assertEqual(evaluation.verify_replay_contract("capture", cases, self.schema, "http://127.0.0.1:9091"), evidence)
        with patch("tools.windows_lab.verify_replay", return_value=dict(evidence, eval_time=evidence["eval_time"] + 1)):
            with self.assertRaisesRegex(ValueError, "eval_time"):
                evaluation.verify_replay_contract("capture", cases, self.schema, "http://127.0.0.1:9091")
        with self.assertRaisesRegex(ValueError, "localhost"):
            evaluation.verify_replay_contract("capture", cases, self.schema, "https://example.com")

    def test_evaluate_writes_provenance_and_does_not_claim_development_holdout(self):
        cases = [dict(self.cases[0])]
        cases[0]["gold_query"] = 'ifOperStatus{job="nl_lab",device="R3",ifName="eth1"}'
        cases[0]["expected_unit"] = "enum"
        models = [("qwen", Path("qwen.jsonl")), ("mt5", Path("mt5.jsonl"))]
        prediction_rows = {name: {cases[0]["id"]: {"predicted_query": cases[0]["gold_query"], "unit": "enum"}}
                           for name, _ in models}
        evidence = {"capture_id": "datasetfnl", "eval_time": cases[0]["eval_time"],
                    "schema_sha256": self.schema.digest, "scraping_disabled": True}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "scores"
            with patch.object(evaluation, "PrometheusClient", return_value=RecordingClient()), \
                 patch.object(evaluation, "file_hash", return_value="abc"):
                report = evaluation.evaluate(models, cases, self.schema, "http://127.0.0.1:9091", output,
                                             Path("questions.jsonl"), evidence, prediction_rows)
            self.assertEqual(report["evaluation_status"], "development_or_unreviewed")
            self.assertFalse(report["independent_holdout_claim"])
            self.assertEqual(report["capture_verification"], evidence)
            self.assertTrue((output / "qwen.jsonl").is_file())
            self.assertTrue((output / "mt5.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
