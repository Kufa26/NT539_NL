import json
import unittest

from nl2promql.common import ROOT
from nl2promql.executor import QueryError
from nl2promql_v4.intent import INTENT_SCHEMA, Intent
from nl2promql_v4.pipeline import ask


def typed_intent(family, **updates):
    value = Intent(family=family, **updates).as_json()
    value.pop("reason")
    value.pop("evidence")
    return value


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

    def test_hybrid_typed_intent_compiles_validated_model_slots_and_counts_call(self):
        class TypedIntentModel:
            calls = 0
            def identity(self):
                return {"provider": "test", "model": "typed-intent"}
            def generate_intent(self, messages, schema):
                self.calls += 1
                self.last_schema = schema
                return {"content": json.dumps(typed_intent("traffic", direction="out", operation="rate",
                    devices=["R4"], interfaces=["eth1"], window_seconds=300, unit="megabits_per_second"))}
        model = TypedIntentModel()
        result = ask("Cổng eth1 bên con R4 nãy giờ 5p bơm ra ngoài tầm mấy Mbps?", self.eval_time,
                     self.registry, mode="hybrid", model=model, execute=False)
        self.assertEqual(result["status"], "generated_unexecuted")
        self.assertEqual(result["source"], "model_intent")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(model.calls, 1)
        self.assertIn("rate(ifHCOutOctets", result["query"])
        self.assertIn('device="R4"', result["query"])
        self.assertIn('ifName="eth1"', result["query"])
        self.assertTrue(result["intent"]["evidence"]["model_supplied_executable_slots"])
        self.assertEqual(set(model.last_schema["required"]), set(INTENT_SCHEMA["required"]))

    def test_hybrid_ft_uses_intent_model_and_returns_auditable_trace(self):
        class TypedIntentModel:
            def identity(self):
                return {"provider": "test", "model": "fine-tuned"}
            def generate_intent(self, messages, schema):
                return {"content": json.dumps(typed_intent("cpu", devices=["R1"], unit="percent"))}
        client = RecordingPrometheus()
        result = ask("Processing load on R1?", self.eval_time, self.registry, mode="hybrid_ft",
                     model=TypedIntentModel(), prometheus=client)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["answer"]["trace"]["promql"], result["query"])
        self.assertIn("metric hrProcessorLoad", result["answer"]["message"])

    def test_hybrid_normalizes_octet_window_to_byte_increase(self):
        class TypedIntentModel:
            def identity(self):
                return {"provider": "test", "model": "typed-intent"}
            def generate_intent(self, messages, schema):
                value = typed_intent("traffic", direction="out", operation="instant", devices=["R4"],
                                     interfaces=["eth1"], window_seconds=600, unit="bytes")
                value["unit"] = "octets"
                return {"content": json.dumps(value)}
        result = ask("Eth1 máy R4 đẩy ra ngoài bao nhiêu octet trong 10 phút vừa rồi?", self.eval_time,
                     self.registry, mode="hybrid_ft", model=TypedIntentModel(), execute=False)
        self.assertEqual(result["status"], "generated_unexecuted")
        self.assertIn("increase(ifHCOutOctets", result["query"])
        self.assertEqual(result["unit"], "bytes")

    def test_hybrid_rejects_model_scope_that_conflicts_with_question(self):
        class ConflictingScopeModel:
            def identity(self):
                return {"provider": "test", "model": "typed-intent"}
            def generate_intent(self, messages, schema):
                return {"content": json.dumps(typed_intent("cpu", devices=["R2"], unit="percent"))}
        result = ask("Processing load on R1?", self.eval_time, self.registry, mode="hybrid_ft",
                     model=ConflictingScopeModel(), execute=False)
        self.assertEqual(result["status"], "needs_clarification")
        self.assertEqual(result["intent"]["reason"], "model_scope_conflict")
        self.assertEqual(result["query"], "")
    def test_hybrid_extra_query_field_cannot_bypass_compiler(self):
        class QueryInjectingModel:
            def identity(self):
                return {"provider": "test"}
            def generate_intent(self, messages, schema):
                value = typed_intent("cpu")
                value["query"] = 'ifOperStatus{device="R99"}'
                return {"content": json.dumps(value)}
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
