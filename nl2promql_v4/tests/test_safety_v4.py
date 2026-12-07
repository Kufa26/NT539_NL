"""New independent language and typed-slot checks for the fourth iteration."""
from pathlib import Path
import unittest

from nl2promql.schema import SchemaRegistry
from nl2promql_v4.compiler import compile_intent
from nl2promql_v4.intent import Intent, interpret


class FourthIterationSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = SchemaRegistry.load(Path(__file__).resolve().parents[2] / "data/schema.datasetfnl.json")

    def query(self, question):
        intent = interpret(question, self.registry)
        self.assertFalse(intent.needs_clarification, intent.as_json())
        generation = compile_intent(intent, self.registry)
        self.assertTrue(generation.query)
        return intent, generation

    def test_plural_english_rate_units_keep_magnitude(self):
        for spelling, unit, scale in (("megabits", "megabits_per_second", "8e-06"),
                                      ("gigabits", "gigabits_per_second", "8e-09"),
                                      ("kilobits", "kilobits_per_second", "0.008")):
            with self.subTest(spelling=spelling):
                _, generation = self.query("Outbound throughput on R2 eth0 over 10 minutes in " + spelling + " per second")
                self.assertEqual(generation.unit, unit)
                self.assertIn(scale + " * rate(", generation.query)

    def test_discarded_is_discard_counter_not_traffic(self):
        for direction, metric in (("inbound", "ifInDiscards"), ("outbound", "ifOutDiscards")):
            with self.subTest(direction=direction):
                intent, generation = self.query(direction + " discarded packets on R2 eth0 during 10 minutes")
                self.assertEqual(intent.family, "discards")
                self.assertEqual(generation.unit, "packets")
                self.assertIn("increase(" + metric, generation.query)
                self.assertNotIn("ifHC", generation.query)

    def test_english_written_rank_count_is_not_default_one(self):
        for phrase, rank, count in (("Top two", "top", 2), ("Bottom three", "bottom", 3)):
            with self.subTest(phrase=phrase):
                intent, generation = self.query(phrase + " interfaces by outbound throughput over 10 minutes in bits per second")
                self.assertEqual(intent.rank, rank)
                self.assertEqual(intent.k, count)
                self.assertTrue(generation.query.startswith(rank + "k(" + str(count) + ","), generation.query)

    def test_vietnamese_device_alias_preserves_grouping(self):
        for group in ("mỗi thiết bị", "từng thiết bị", "theo thiết bị"):
            with self.subTest(group=group):
                intent, generation = self.query("Tổng tốc độ gửi trong 10 phút tính bit/giây cho " + group)
                self.assertEqual(intent.group_by, ["device"])
                self.assertIn("sum by (device)", generation.query)

    def test_positive_count_groups_do_not_change_status_predicate(self):
        intent, generation = self.query("Đếm interface down theo router, chỉ giữ các router có số đếm dương")
        self.assertTrue(intent.nonzero_groups)
        self.assertEqual(intent.operator, "==")
        self.assertEqual(intent.threshold, 2)
        self.assertIn("== bool 2", generation.query)
        self.assertRegex(generation.query, r"\)\s*>\s*0\s*$")

    def test_nonzero_groups_typed_contract_is_count_only(self):
        for intent in (Intent(family="traffic", direction="out", operation="rate", window_seconds=600,
                              unit="bits_per_second", nonzero_groups=True),
                       Intent(family="cpu", aggregation="avg", unit="percent", nonzero_groups=True),
                       Intent(family="oper_status", unit="enum", nonzero_groups=True)):
            with self.subTest(family=intent.family), self.assertRaises(ValueError):
                compile_intent(intent, self.registry)

    def test_nonzero_count_filter_keeps_count_values(self):
        intent = Intent(family="oper_status", unit="interfaces", aggregation="count", group_by=["device"],
                        operator="==", threshold=2, nonzero_groups=True)
        generation = compile_intent(intent, self.registry)
        self.assertIn("sum by (device)", generation.query)
        self.assertIn("== bool 2", generation.query)
        self.assertRegex(generation.query, r"\)\s*>\s*0\s*$")
        self.assertNotIn("> bool 0", generation.query)

    def test_enum_legend_does_not_override_explicit_numeric_predicate(self):
        intent, generation = self.query("Trạng thái eth0 trên R2 bằng 2 (chú giải: 1=up, 2=down, 3=testing)")
        self.assertEqual(intent.operator, "==")
        self.assertEqual(intent.threshold, 2)
        self.assertIn(" == 2", generation.query)

    def test_enum_legend_does_not_create_another_count_predicate(self):
        intent, generation = self.query("Đếm interface không up theo router (chú giải: 1=up, 2=down, 3=testing)")
        self.assertEqual(intent.operator, "!=")
        self.assertEqual(intent.threshold, 1)
        self.assertIn("!= bool 1", generation.query)

    def test_raw_counter_request_can_explicitly_exclude_rate(self):
        for question, metric, unit in (("Bộ đếm byte gửi R2 eth0, không tính tốc độ", "ifHCOutOctets", "bytes"),
                                      ("Bộ đếm lỗi đầu vào R2 eth0, không dùng rate", "ifInErrors", "errors")):
            with self.subTest(question=question):
                intent, generation = self.query(question)
                self.assertEqual(intent.operation, "instant")
                self.assertEqual(generation.unit, unit)
                self.assertTrue(generation.query.startswith(metric + "{"), generation.query)
                self.assertNotIn("rate(", generation.query)
                self.assertNotIn("increase(", generation.query)

    def test_nonzero_instruction_does_not_drop_following_device_scope(self):
        intent, generation = self.query("Đếm interface down theo router, chỉ giữ các router có số đếm dương trên R2")
        self.assertEqual(intent.devices, ["R2"])
        self.assertIn('device="R2"', generation.query)
        self.assertTrue(intent.nonzero_groups)

    def test_nonzero_instruction_does_not_hide_following_unsupported_conditions(self):
        for suffix in (", không lấy R2", " và CPU trên 80"):
            with self.subTest(suffix=suffix):
                intent = interpret("Đếm interface down theo router, chỉ giữ các router có số đếm dương" + suffix, self.registry)
                self.assertTrue(intent.needs_clarification, intent.as_json())
                self.assertFalse(compile_intent(intent, self.registry).query)

    def test_negated_rate_and_positive_rate_cannot_silently_choose_rate(self):
        intent = interpret("Bộ đếm byte gửi R2 eth0, không tính tốc độ nhưng tính rate 5 phút", self.registry)
        self.assertTrue(intent.needs_clarification, intent.as_json())
        self.assertFalse(compile_intent(intent, self.registry).query)

    def test_raw_counter_alternative_does_not_whitelist_other_negation(self):
        for suffix in (" và không lấy eth1", ", không lấy R2", ", không phải R2"):
            with self.subTest(suffix=suffix):
                intent = interpret("Bộ đếm byte gửi R2 eth0, không tính tốc độ" + suffix, self.registry)
                self.assertTrue(intent.needs_clarification, intent.as_json())
                self.assertFalse(compile_intent(intent, self.registry).query)

    def test_complete_legend_does_not_replace_requested_textual_state(self):
        for state, expected in (("up", 1), ("testing", 3)):
            with self.subTest(state=state):
                intent, generation = self.query("Đếm interface " + state + " theo router (chú giải: 1=up, 2=down, 3=testing)")
                self.assertEqual(intent.operator, "==")
                self.assertEqual(intent.threshold, expected)
                self.assertIn("== bool " + str(expected), generation.query)

    def test_complete_legend_does_not_add_filter_to_raw_enum(self):
        intent, generation = self.query("Trạng thái eth0 trên R2 (chú giải: 1=up, 2=down, 3=testing)")
        self.assertFalse(intent.operator)
        self.assertIsNone(intent.threshold)
        self.assertNotIn(" == ", generation.query)

    def test_actual_parenthesized_state_is_kept(self):
        intent, generation = self.query("Trạng thái eth0 trên R2 (down)")
        self.assertEqual(intent.operator, "==")
        self.assertEqual(intent.threshold, 2)
        self.assertIn(" == 2", generation.query)


if __name__ == "__main__":
    unittest.main()
