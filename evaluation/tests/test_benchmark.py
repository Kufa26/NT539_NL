import json
from pathlib import Path
import unittest

from evaluation.benchmark import run_benchmark
from nl2promql.schema import SchemaRegistry
from nl_lab.tests.support import test_directory

ROOT = Path(__file__).resolve().parents[2]


class FakePrometheus:
    last_warnings = []

    def query(self, query, eval_time):
        return {"resultType": "vector", "result": []}


class BenchmarkTests(unittest.TestCase):
    def test_b2_benchmark_records_empty_vector_and_fixed_time(self):
        registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")
        with test_directory() as folder:
            folder = Path(folder)
            cases = folder / "cases.jsonl"
            cases.write_text(json.dumps({"id": "L1_01", "level": "L1", "question": "Những interface trong lab không ở trạng thái up?",
                                         "gold_query": 'ifOperStatus{job="nl_lab"} != 1', "epsilon_abs": 0}) + "\n")
            result = run_benchmark(cases, folder / "out", registry,
                                   {"capture_id": "fake", "status": "complete", "one_hour_history_available": True},
                                   12345, ["B2"], FakePrometheus(), [], 0, 3)
            summary = result["summary"]
            self.assertEqual(summary["eval_time"], 12345)
            self.assertEqual(summary["modes"]["B2"]["total"], 1)
            self.assertEqual(summary["modes"]["B2"]["ex"], 1.0)
            self.assertTrue((folder / "out" / "B2.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
