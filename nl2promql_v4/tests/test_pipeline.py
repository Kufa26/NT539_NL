import json
import unittest

from nl2promql.common import ROOT
from nl2promql.executor import QueryError
from nl2promql_v4.pipeline import ask


class RecordingPrometheus:
    last_warnings = []

    def __init__(self, result=None, error=None):
        self.result = result or {"resultType": "vector", "result": []}
        self.error = error
        self.calls = []

    def query(self, expression, eval_time):
        self.calls.append((expression, eval_time))
        if self.error:
            raise self.error
        return self.result


class SemanticPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Versioned schema keeps these tests independent of untracked capture data.
        from nl2promql.schema import SchemaRegistry
        cls.registry = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")
        cls.eval_time = 1796617999.0658598

    def test_no_execute_is_explicit_and_calls_no_server(self):
        client = RecordingPrometheus()
        result = ask("R3 eth1 operational status", self.eval_time, self.registry, prometheus=client, execute=False)
        self.assertEqual(result["status"], "generated_unexecuted")
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(result["execution_result"], None)
        self.assertEqual(client.calls, [])
        self.assertIn('device="R3"', result["query"])

    def test_empty_is_success_and_no_invented_data(self):
        client = RecordingPrometheus()
        result = ask("Trạng thái vận hành của eth1 trên R3 là gì?", self.eval_time, self.registry, prometheus=client)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["execution_result"]["result"], [])
        self.assertIn("rỗng", result["answer"]["message"])
        self.assertTrue(any("snapshot" in warning for warning in result["answer"]["warnings"]))
        self.assertEqual(len(client.calls), 1)

    def test_connection_failure_preserves_query_and_never_repairs(self):
        client = RecordingPrometheus(error=QueryError("connection_error", "offline"))
        result = ask("Trạng thái vận hành của eth1 trên R3 là gì?", self.eval_time, self.registry, prometheus=client)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["category"], "connection_error")
        self.assertTrue(result["query"])
        self.assertEqual(result["repairs"], 0)
        self.assertEqual(len(client.calls), 1)

    def test_blocked_metric_does_not_call_model_in_hybrid(self):
        client = RecordingPrometheus()
        class ForbiddenModel:
            def identity(self):
                raise AssertionError("Unsupported metrics must not invoke model")
        result = ask("Độ trễ ping từ R1 đến R3 là bao nhiêu ms?", self.eval_time, self.registry,
                     mode="hybrid", model=ForbiddenModel(), prometheus=client)
        self.assertEqual(result["status"], "needs_clarification")
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(client.calls, [])

    def test_hybrid_family_assist_compiles_original_scope_and_counts_call(self):
        class FamilyModel:
            calls = 0
            def identity(self):
                return {"provider": "test", "model": "family-only"}
            def generate_intent(self, messages, schema):
                self.calls += 1
                self.last_schema = schema
                return {"content": json.dumps({"family": "cpu", "evidence_span": "Processing load",
                    "needs_clarification": False, "message": ""})}
        model, client = FamilyModel(), RecordingPrometheus()
        result = ask("Processing load on R1?", self.eval_time, self.registry, mode="hybrid", model=model, prometheus=client)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["source"], "model_intent")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(model.calls, 1)
        self.assertEqual(result["query"], 'hrProcessorLoad{job="nl_lab_resources",device="R1"}')
        self.assertFalse(result["intent"]["evidence"]["model_supplied_executable_slots"])
        self.assertEqual(set(model.last_schema["required"]), {"family", "evidence_span", "needs_clarification", "message"})

    def test_hybrid_ft_uses_intent_model_and_returns_auditable_trace(self):
        class FamilyModel:
            def identity(self):
                return {"provider": "test", "model": "fine-tuned"}
            def generate_intent(self, messages, schema):
                return {"content": json.dumps({"family": "cpu", "evidence_span": "Processing load",
                    "needs_clarification": False, "message": ""})}
        client = RecordingPrometheus()
        result = ask("Processing load on R1?", self.eval_time, self.registry, mode="hybrid_ft",
                     model=FamilyModel(), prometheus=client)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["answer"]["trace"]["promql"], result["query"])
        self.assertIn("metric hrProcessorLoad", result["answer"]["message"])
    def test_hybrid_extra_query_field_cannot_bypass_compiler(self):
        class QueryInjectingModel:
            def identity(self):
                return {"provider": "test"}
            def generate_intent(self, messages, schema):
                return {"content": json.dumps({"family": "cpu", "evidence_span": "Processing load",
                    "needs_clarification": False, "message": "", "query": 'ifOperStatus{device="R99"}'})}
        client = RecordingPrometheus()
        result = ask("Processing load on R1?", self.eval_time, self.registry,
                     mode="hybrid", model=QueryInjectingModel(), prometheus=client)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["category"], "intent_model_error")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["query"], "")
        self.assertEqual(client.calls, [])

    def test_invalid_observed_identity_never_executes(self):
        client = RecordingPrometheus()
        result = ask("Trạng thái eth2 trên R4 là gì?", self.eval_time, self.registry, prometheus=client)
        self.assertEqual(result["status"], "needs_clarification")
        self.assertEqual(result["query"], "")
        self.assertEqual(client.calls, [])

    def test_displayed_unit_matches_transmit_mbps(self):
        client = RecordingPrometheus(result={"resultType": "vector", "result": [
            {"metric": {"device": "R1", "ifName": "eth1"}, "value": [self.eval_time, "2.5"]}]})
        result = ask("Tốc độ gửi eth1 R1 trong 5 phút tính bằng Mbps", self.eval_time, self.registry, prometheus=client)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["unit"], "megabits_per_second")
        self.assertIn("2.5 Mbps", result["answer"]["message"])
        self.assertNotIn("danh định", result["answer"]["message"])

    def test_inputs_reject_invalid_time_question_and_mode(self):
        for values in ({"question": "", "eval_time": self.eval_time},
                       {"question": "status", "eval_time": float("nan")},
                       {"question": "status", "eval_time": self.eval_time, "mode": "Full"}):
            with self.assertRaises(ValueError):
                ask(registry=self.registry, **values)


if __name__ == "__main__":
    unittest.main()
