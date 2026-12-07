import json
from pathlib import Path
import unittest
import re

from nl2promql.examples import load_examples, rank_examples
from nl2promql.generator import build_messages
from nl_lab.tests.support import test_directory

ROOT = Path(__file__).resolve().parents[2]


class ExamplesAndPromptsTests(unittest.TestCase):
    def test_question_text_preserves_vietnamese_utf8(self):
        for name in ("development.jsonl", "test.jsonl"):
            text = (ROOT / "data/questions" / name).read_text(encoding="utf-8")
            self.assertIn("trạng thái", text)
            self.assertIsNone(re.search(r"\w\?\w", text))

    def test_development_question_cannot_supply_its_own_gold(self):
        bank = load_examples(ROOT / "data/questions/development.jsonl")
        first = bank[0]
        chosen = rank_examples(bank, ["ifOperStatus"], first["question"], limit=20)
        self.assertNotIn(first, chosen)
        self.assertTrue(chosen)

    def test_test_split_is_rejected_even_when_marked_reviewed(self):
        with test_directory() as folder:
            path = Path(folder) / "examples.jsonl"
            path.write_text(json.dumps({"split": "test", "review_status": "reviewed_gold"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "development"):
                load_examples(path)

    def test_b1_has_no_concrete_capture_metric_or_job_instructions(self):
        messages = build_messages("question", 123)
        text = json.dumps(messages)
        for token in ("ifHighSpeed", "ifOperStatus", "hrStorage", "nl_lab", '"schema"'):
            self.assertNotIn(token, text)
        self.assertIn("ifHighSpeed", json.dumps(build_messages("question", 123, {"metrics": []})))
