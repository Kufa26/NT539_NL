import json
from pathlib import Path
import unittest
from unittest.mock import patch

from evaluation.benchmark import run_benchmark
from nl2promql.schema import SchemaRegistry
from nl_lab.tests.support import test_directory
from nl2promql.tests.test_pipeline import FakeModel, generation
from nl2promql.executor import QueryError

ROOT = Path(__file__).resolve().parents[2]


class FakePrometheus:
    last_warnings = []

    def query(self, query, eval_time):
        return {"resultType": "vector", "result": []}


class BenchmarkTests(unittest.TestCase):
    def setup_case(self, folder):
        path = Path(folder) / "cases.jsonl"
        path.write_text(json.dumps({"id": "one", "level": "L1", "question": "question",
                                    "gold_query": "ifHCOutOctets", "expected_unit": "bytes"}) + "\n", encoding="utf-8")
        return path

    def test_b3_and_full_share_initial_and_report_repaired_parse_error(self):
        class Prom(FakePrometheus):
            def query(self, query, eval_time):
                if query.endswith("+"):
                    raise QueryError("parse_error", "parse error", repairable=True)
                return super().query(query, eval_time)
        registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")
        prom = Prom()
        model = FakeModel([generation("ifHCOutOctets +", "ifHCOutOctets"), generation("ifHCOutOctets", "ifHCOutOctets")], prom)
        with test_directory() as folder:
            cases = self.setup_case(folder)
            result = run_benchmark(cases, folder / "out", registry, {}, 123, ["B3", "Full"], prom, model, [])
        stats = result["summary"]["modes"]
        self.assertEqual(len(model.messages), 2)
        self.assertEqual(stats["B3"]["initial_parse_errors"], 1)
        self.assertEqual(stats["Full"]["initial_parse_errors"], 1)
        self.assertEqual(stats["Full"]["final_parse_errors"], 0)
        self.assertEqual(stats["Full"]["rescued"], 1)
        self.assertEqual(stats["Full"]["logical_model_calls"], 2)
        self.assertEqual(stats["Full"]["physical_model_calls"], 1)

    def test_resume_preserves_completed_predictions_and_rejects_changed_input(self):
        registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")
        with test_directory() as folder:
            cases = self.setup_case(folder)
            out = folder / "out"
            run_benchmark(cases, out, registry, {}, 123, ["B2"], FakePrometheus(), None, [])
            before = (out / "B2.jsonl").read_bytes()
            with patch("evaluation.benchmark.ask", side_effect=AssertionError("must reuse checkpoint")):
                run_benchmark(cases, out, registry, {}, 123, ["B2"], FakePrometheus(), None, [], resume=True)
            self.assertEqual(before, (out / "B2.jsonl").read_bytes())
            cases.write_text(cases.read_text() + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Resume"):
                run_benchmark(cases, out, registry, {}, 123, ["B2"], FakePrometheus(), None, [], resume=True)

    def test_interrupted_benchmark_resumes_only_remaining_questions(self):
        registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")
        with test_directory() as folder:
            cases = self.setup_case(folder)
            one = json.loads(cases.read_text())
            cases.write_text(json.dumps(one) + "\n" + json.dumps({**one, "id": "two"}) + "\n", encoding="utf-8")
            prediction = {"status": "needs_clarification", "attempts": [], "unit": "unknown", "repairs": 0}
            with patch("evaluation.benchmark.ask", side_effect=[prediction, KeyboardInterrupt()]):
                with self.assertRaises(KeyboardInterrupt):
                    run_benchmark(cases, folder / "out", registry, {}, 123, ["B2"], FakePrometheus(), None, [])
            with patch("evaluation.benchmark.ask", return_value=prediction) as mocked:
                result = run_benchmark(cases, folder / "out", registry, {}, 123, ["B2"], FakePrometheus(), None, [], resume=True)
                self.assertEqual(mocked.call_count, 1)
                self.assertEqual(len(result["rows"]), 2)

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
