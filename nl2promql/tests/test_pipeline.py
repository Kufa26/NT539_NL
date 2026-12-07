import json
import unittest
from pathlib import Path

from nl2promql.executor import QueryError
from nl2promql.pipeline import ask
from nl2promql.schema import SchemaRegistry
from nl2promql.llm import ModelError

ROOT = Path(__file__).resolve().parents[2]


class FakePrometheus:
    last_warnings = []

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.queries = []

    def query(self, query, eval_time):
        self.queries.append((query, eval_time))
        result = self.outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeModel:
    def __init__(self, outputs, prometheus):
        self.outputs = list(outputs)
        self.prometheus = prometheus
        self.messages = []

    def identity(self):
        return {"provider": "fake", "model": "test"}

    def generate(self, messages):
        self.messages.append(messages)
        return {"content": json.dumps(self.outputs.pop(0)), "latency_seconds": 0.01,
                "prompt_tokens": 1, "completion_tokens": 1}


def generation(query, metric):
    return {"query": query, "unit": "bytes", "metrics": [metric], "window_seconds": 0,
            "needs_clarification": False, "message": ""}


RESULT = {"resultType": "vector", "result": []}


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")

    def test_b2_executes_and_preserves_legitimate_empty_vector(self):
        prom = FakePrometheus([RESULT])
        result = ask("Tốc độ gửi trung bình 5 phút qua eth1 trên R1 là bao nhiêu?", 1234,
                     self.registry, mode="B2", prometheus=prom)
        self.assertEqual(result["status"], "success")
        self.assertIn("Kết quả rỗng", result["answer"]["message"])
        self.assertEqual(result["repairs"], 0)

    def test_schema_feedback_repairs_unknown_label_within_budget(self):
        prom = FakePrometheus([RESULT])
        model = FakeModel([generation('ifHCOutOctets{router="R1"}', "ifHCOutOctets"),
                           generation('ifHCOutOctets{device="R1"}', "ifHCOutOctets")], prom)
        result = ask("Tổng byte gửi của R1", 1234, self.registry, model=model, prometheus=prom, max_repairs=1)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["repairs"], 1)
        self.assertEqual(len(prom.queries), 1)
        self.assertIn("repair_feedback", json.loads(model.messages[1][1]["content"]))

    def test_repair_uses_prometheus_error_and_respects_fixed_time(self):
        prom = FakePrometheus([QueryError("parse_error", "parse error", repairable=True), RESULT])
        model = FakeModel([generation('ifHCOutOctets{device="R1"}[5m]', "ifHCOutOctets"),
                           generation('rate(ifHCOutOctets{device="R1"}[5m])', "ifHCOutOctets")], prom)
        result = ask("Tốc độ gửi của R1", 9876, self.registry, model=model, prometheus=prom, max_repairs=1)
        self.assertEqual(result["status"], "success")
        self.assertEqual([t for _, t in prom.queries], [9876, 9876])

    def test_unknown_metric_is_rejected_before_query(self):
        prom = FakePrometheus([])
        model = FakeModel([generation("unknown_metric", "unknown_metric")], prom)
        result = ask("query", 100, self.registry, model=model, prometheus=prom, max_repairs=0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["category"], "unknown_metric_claim")
        self.assertEqual(prom.queries, [])

    def test_repair_cap_cannot_exceed_three(self):
        with self.assertRaisesRegex(ValueError, "Repair limit"):
            ask("question", 1, self.registry, mode="B2", max_repairs=4)

    def test_no_execute_never_calls_prometheus(self):
        prom = FakePrometheus([])
        result = ask("Những interface trong lab không ở trạng thái up?", 1234, self.registry,
                     mode="B2", prometheus=prom, execute=False)
        self.assertEqual(result["status"], "generated_unexecuted")
        self.assertEqual(prom.queries, [])

    def test_model_failure_returns_structured_error_before_empty_attempt_indexing(self):
        class Broken:
            prometheus = None
            def identity(self): return {"provider": "test"}
            def generate(self, messages): raise RuntimeError("connection closed")
        result = ask("question", 1, self.registry, model=Broken(), max_repairs=0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["category"], "generation_error")

    def test_malformed_generation_can_be_repaired_without_changing_question_or_time(self):
        prom = FakePrometheus([RESULT])
        model = FakeModel([{"query": "missing fields"}, generation("ifHCOutOctets", "ifHCOutOctets")], prom)
        result = ask("Tổng byte gửi", 1234, self.registry, model=model, prometheus=prom, max_repairs=1)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["attempts"][0]["error"]["category"], "generation_output_error")
        second = json.loads(model.messages[1][1]["content"])
        self.assertEqual(second["eval_time_unix_utc"], 1234)
        self.assertEqual(second["question"], "Tổng byte gửi")
        self.assertEqual(second["repair_feedback"]["kind"], "output_contract")

    def test_three_repairs_allow_exactly_four_candidates(self):
        model = FakeModel([generation("unknown", "unknown")] * 4, FakePrometheus([]))
        result = ask("question", 123, self.registry, model=model, max_repairs=3)
        self.assertEqual(len(result["attempts"]), 4)
        self.assertEqual(result["repairs"], 3)

    def test_model_connection_failure_is_not_a_repairable_query_error(self):
        class Offline:
            def identity(self): return {"provider": "test"}
            def generate(self, messages): raise ModelError("connection refused")
        result = ask("question", 123, self.registry, model=Offline())
        self.assertEqual(result["error"]["category"], "model_unavailable")
        self.assertEqual(len(result["attempts"]), 1)


if __name__ == "__main__":
    unittest.main()
