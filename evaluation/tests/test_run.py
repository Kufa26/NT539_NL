import unittest

from evaluation.run import run_cases, summarize


class FakePrometheus:
    def __init__(self, outputs):
        self.outputs = outputs

    def query(self, expression, eval_time):
        value = self.outputs[expression]
        if isinstance(value, Exception):
            raise value
        return value


class RunTests(unittest.TestCase):
    def test_fixed_time_scoring_and_level_summary(self):
        same = {"resultType": "vector", "result": [{"metric": {"device": "R1"}, "value": [1, "7"]}]}
        cases = [
            {"id": "a", "level": "L1", "gold_query": "gold1", "predicted_query": "pred1"},
            {"id": "b", "level": "L2", "gold_query": "gold2", "predicted_query": "pred2"},
        ]
        client = FakePrometheus({"gold1": same, "pred1": same, "gold2": same,
                                 "pred2": RuntimeError("bad query")})
        outcomes = run_cases(client, cases, 1234, 1e-9)
        report = summarize(outcomes)
        self.assertEqual([row["eval_time"] for row in outcomes], [1234, 1234])
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["query_errors"], 1)
        self.assertEqual(report["by_level"]["L1"]["ex"], 1.0)
        self.assertEqual(report["by_level"]["L2"]["ex"], 0.0)


if __name__ == "__main__":
    unittest.main()
