"""Safety and parity tests for matched architecture SFT data export."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import prepare_architecture_data as prepare
from nl2promql.common import ROOT
from nl2promql.schema import SchemaRegistry


class ArchitectureDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_path = ROOT / "data/schema.datasetfnl.json"
        cls.question_path = ROOT / "data/questions/development.jsonl"
        cls.schema_document = json.loads(cls.schema_path.read_text(encoding="utf-8"))
        cls.registry = SchemaRegistry(cls.schema_document)
        cls.rows = [json.loads(line) for line in cls.question_path.read_text(encoding="utf-8-sig").splitlines()]
        cls.context, _ = prepare.build_schema_context(cls.schema_document)

    def test_all_development_questions_export_matched_records_only_with_explicit_override(self):
        with self.assertRaisesRegex(ValueError, "allow-provisional-gold"):
            prepare.prepare_records(self.rows, self.registry, self.context)
        chat, text, review = prepare.prepare_records(self.rows, self.registry, self.context, True)
        self.assertEqual(review["status"], "technically_reviewed_gold")
        self.assertTrue(review["provisional_override_used"])
        self.assertEqual([row["id"] for row in chat], [row["id"] for row in text])
        self.assertEqual(len(chat), 20)
        for source, chat_row, text_row in zip(self.rows, chat, text):
            self.assertEqual(chat_row["id"], source["id"])
            self.assertEqual(chat_row["messages"][-1]["content"], source["gold_query"])
            self.assertEqual(text_row["target"], source["gold_query"])
            user_text = chat_row["messages"][1]["content"]
            self.assertIn(source["question"], user_text)
            self.assertIn(user_text, text_row["input"])

    def test_test_split_and_mixed_split_are_rejected(self):
        test_rows = [dict(self.rows[0], split="test")]
        with self.assertRaisesRegex(ValueError, "split=development"):
            prepare.prepare_records(test_rows, self.registry, self.context, True)
        mixed = [self.rows[0], dict(self.rows[1], split="test")]
        with self.assertRaisesRegex(ValueError, "split=development"):
            prepare.prepare_records(mixed, self.registry, self.context, True)

    def test_gold_query_must_pass_observed_schema_validation(self):
        row = dict(self.rows[0], gold_query='invented_metric{job="nl_lab"}')
        with self.assertRaisesRegex(ValueError, "outside the observed schema"):
            prepare.prepare_records([row], self.registry, self.context, True)

    def test_reviewed_gold_requires_two_distinct_reviewers(self):
        row = dict(self.rows[0], review_status="reviewed_gold", human_reviewers=["A", "A"])
        with self.assertRaisesRegex(ValueError, "two distinct"):
            prepare.prepare_records([row], self.registry, self.context)

    def test_mixed_time_capture_and_nonobject_rows_are_rejected(self):
        rows = [dict(self.rows[0]), dict(self.rows[1], eval_time=self.rows[1]["eval_time"] + 1)]
        with self.assertRaisesRegex(ValueError, "same fixed evaluation timestamp"):
            prepare.prepare_records(rows, self.registry, self.context, True)
        with self.assertRaisesRegex(ValueError, "JSON object"):
            prepare.prepare_records([None], self.registry, self.context, True)

    def test_duplicate_ids_and_question_schema_mismatch_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate id"):
            prepare.prepare_records([self.rows[0], self.rows[0]], self.registry, self.context, True)
        row = dict(self.rows[0], schema_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "schema version or digest"):
            prepare.prepare_records([row], self.registry, self.context, True)

    def test_export_writes_manifest_without_overwriting_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "sft"
            manifest = prepare.export(self.question_path, self.schema_path, output, True)
            chat_path = output / "qwen2_5_3b_chat_sft.jsonl"
            text_path = output / "mt5_base_text2text_sft.jsonl"
            manifest_path = output / "manifest.json"
            self.assertEqual(manifest["example_count"], 20)
            self.assertEqual(len(chat_path.read_text(encoding="utf-8").splitlines()), 20)
            self.assertEqual(len(text_path.read_text(encoding="utf-8").splitlines()), 20)
            recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(recorded["source_split"], "development")
            with self.assertRaises(FileExistsError):
                prepare.export(self.question_path, self.schema_path, output, True)


if __name__ == "__main__":
    unittest.main()
