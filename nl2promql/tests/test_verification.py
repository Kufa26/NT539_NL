import json
from pathlib import Path
import unittest

from nl2promql.common import file_hash
from nl2promql.verification import verify_capture
from nl_lab.tests.support import test_directory


class VerificationTests(unittest.TestCase):
    def test_full_capture_hashes_catch_changed_data_even_when_schema_matches(self):
        with test_directory() as directory:
            root = Path(directory)
            schema = {"schema_version": "test", "metrics": [{"name": "metric", "type": "gauge"}],
                      "series": [{"__name__": "metric", "device": "R1"}]}
            (root / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            (root / "samples.jsonl").write_text("original\n", encoding="utf-8")
            manifest = {"status": "complete", "checks_passed": True, "eval_time": 123,
                        "files_sha256": {name: file_hash(root / name) for name in ("schema.json", "samples.jsonl")}}
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(verify_capture(root)[2]["verified_files"], 2)
            (root / "samples.jsonl").write_text("changed\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_capture(root)

    def test_manifest_cannot_reference_files_outside_capture(self):
        with test_directory() as directory:
            root = Path(directory)
            schema = {"metrics": [{"name": "metric", "type": "gauge"}], "series": [{"__name__": "metric"}]}
            (root / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            manifest = {"status": "complete", "checks_passed": True, "eval_time": 123,
                        "files_sha256": {"schema.json": file_hash(root / "schema.json"), "../outside": "x"}}
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsafe"):
                verify_capture(root)
