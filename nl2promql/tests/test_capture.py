import json
from pathlib import Path
import unittest

from nl2promql.capture import load_capture
from nl2promql.common import file_hash
from nl_lab.tests.support import test_directory

ROOT = Path(__file__).resolve().parents[2]


class CaptureTests(unittest.TestCase):
    def test_load_capture_verifies_manifest_and_schema_hash(self):
        with test_directory() as directory:
            root = Path(directory)
            catalog = json.loads((ROOT / "nl_lab/catalog/metrics.json").read_text(encoding="utf-8"))
            for item in catalog["metrics"]:
                item["observed_in_capture"] = True
            catalog["series"] = [{"__name__": "ifOperStatus", "device": "R1", "ifName": "eth1"}]
            (root / "schema.json").write_text(json.dumps(catalog), encoding="utf-8")
            manifest = {"status": "complete", "checks_passed": True, "capture_id": "test",
                        "eval_time": 100, "files_sha256": {"schema.json": file_hash(root / "schema.json")}}
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            registry, loaded = load_capture(root)
            self.assertTrue(registry.frozen)
            self.assertEqual(loaded["capture_id"], "test")

    def test_capture_hash_mismatch_is_rejected(self):
        with test_directory() as directory:
            root = Path(directory)
            (root / "schema.json").write_text("{}", encoding="utf-8")
            (root / "manifest.json").write_text(json.dumps({"status": "complete", "checks_passed": True,
                                                              "files_sha256": {"schema.json": "bad"}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash"):
                load_capture(root)


if __name__ == "__main__":
    unittest.main()
