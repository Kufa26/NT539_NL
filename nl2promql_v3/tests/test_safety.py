"""Independent synthetic semantic invariants, without benchmark question files."""
import re
from pathlib import Path
import unittest

from nl2promql.schema import SchemaRegistry
from nl2promql_v3.compiler import compile_intent
from nl2promql_v3.intent import Intent, interpret


class SemanticSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = SchemaRegistry.load(Path(__file__).resolve().parents[2] / "data/schema.datasetfnl.json")

    def compiled(self, question):
        intent = interpret(question, self.registry)
        if intent.needs_clarification:
            return intent, None
        try:
            generation = compile_intent(intent, self.registry)
        except ValueError:
            return intent, None
        return intent, generation

    def require_query(self, question):
        intent, generation = self.compiled(question)
        self.assertIsNotNone(generation, intent.as_json())
        self.assertTrue(generation.query)
        return intent, generation

    def test_bo_dem_is_counter_value_not_series_count(self):
        for question, metric, unit in (
            ("Cho xem bo dem byte nhan cua R3 eth1", "ifHCInOctets", "bytes"),
            ("Hien thi bo dem byte gui R2 eth0", "ifHCOutOctets", "bytes"),
            ("Bo dem loi dau vao R2", "ifInErrors", "errors"),
            ("Bo dem discard dau ra R4", "ifOutDiscards", "packets"),
        ):
            with self.subTest(question=question):
                intent, generation = self.require_query(question)
                self.assertEqual(intent.operation, "instant")
                self.assertEqual(generation.unit, unit)
                self.assertTrue(generation.query.startswith(metric + "{"), generation.query)
                self.assertNotRegex(generation.query, r"\b(?:count|sum|rate|increase)\s*\(")

    def test_interface_count_still_counts_series(self):
        _, generation = self.require_query("Moi router co bao nhieu interface?")
        self.assertEqual(generation.unit, "interfaces")
        self.assertIn("count by (device)", generation.query)

    def test_count_predicate_keeps_zero_groups(self):
        _, generation = self.require_query("Dem interface khong up theo router")
        self.assertIn("sum by (device)", generation.query)
        self.assertIn("!= bool 1", generation.query)

    def test_negated_threshold_never_inverts(self):
        for phrase, expected in (("khong vuot", "<="), ("khong lon hon", "<="), ("khong nho hon", ">=")):
            with self.subTest(phrase=phrase):
                intent, generation = self.compiled("Toc do gui R2 10 phut " + phrase + " 7.5 Mbps")
                if generation is not None:
                    self.assertEqual(intent.operator, expected)
                    self.assertEqual(intent.threshold, 7.5)
                    self.assertIn(" " + expected + " 7.5", generation.query)

    def test_two_numeric_predicates_are_never_silently_reduced(self):
        _, generation = self.compiled("Toc do gui R2 10 phut > 5 Mbps va < 9 Mbps")
        if generation is not None:
            self.assertIn("> 5", generation.query)
            self.assertIn("< 9", generation.query)

    def test_partial_number_parsing_is_forbidden(self):
        for token in ("1e6", "1,000,000", "1.000.000"):
            with self.subTest(token=token):
                intent, generation = self.compiled("Toc do gui R2 10 phut > " + token + " bit/s")
                if generation is not None:
                    self.assertEqual(intent.threshold, 1_000_000)

    def test_decimal_comma_has_exact_scale(self):
        intent, generation = self.require_query("Toc do gui R2 eth0 10 phut lon hon 1,25 Mbps")
        self.assertEqual(intent.threshold, 1.25)
        self.assertEqual(generation.unit, "megabits_per_second")
        self.assertIn("8e-06 * rate(", generation.query)
        self.assertIn(" > 1.25", generation.query)

    def test_bidirectional_compare_preserves_negation_or_refuses(self):
        for phrase, operator in (("khong lon hon", "<="), ("khac", "!="), ("nho hon", "<")):
            with self.subTest(phrase=phrase):
                intent, generation = self.compiled("Tong toc do nhan R2 " + phrase + " tong toc do gui trong 10 phut")
                if generation is not None:
                    self.assertEqual(intent.operator, operator)
                    self.assertIn("ifHCInOctets", generation.query)
                    self.assertIn("ifHCOutOctets", generation.query)
                    self.assertIn(" " + operator + " ", generation.query)

    def test_per_interface_group_is_preserved_or_refused(self):
        _, generation = self.compiled("Tong toc do gui R1 R2 trong 10 phut theo tung interface bit/s")
        if generation is not None:
            self.assertRegex(generation.query, r"by\s*\([^)]*ifName")

    def test_router_ranking_cannot_rank_interfaces_silently(self):
        _, generation = self.compiled("Top 2 router co toc do gui 10 phut bit/s")
        if generation is not None:
            self.assertRegex(generation.query, r"by\s*\([^)]*device")

    def test_two_metric_families_cannot_collapse_to_one(self):
        for question in ("CPU va toc do gui R2 trong 10 phut", "Loi va discard dau vao R2 trong 10 phut"):
            with self.subTest(question=question):
                _, generation = self.compiled(question)
                self.assertIsNone(generation)

    def test_packet_question_cannot_return_byte_counter(self):
        _, generation = self.compiled("R2 eth0 da gui bao nhieu goi trong 10 phut")
        self.assertIsNone(generation)

    def test_cpu_byte_question_cannot_return_percent(self):
        _, generation = self.compiled("CPU R2 tinh bang byte")
        self.assertIsNone(generation)

    def test_unsupported_telemetry_does_not_substitute_metric(self):
        for name in ("CRC", "RTT", "packet loss", "jitter", "netem", "ping"):
            with self.subTest(name=name):
                _, generation = self.compiled(name + " R2 trong 10 phut")
                self.assertIsNone(generation)

    def test_raw_cpu_count_unit_is_rejected(self):
        with self.assertRaises(ValueError):
            compile_intent(Intent(family="cpu", unit="count"), self.registry)

    def test_cpu_cannot_accept_traffic_direction(self):
        with self.assertRaises(ValueError):
            compile_intent(Intent(family="cpu", unit="percent", direction="out"), self.registry)

    def test_unknown_interface_identity_cannot_execute(self):
        _, generation = self.compiled("Trang thai eth9 tren R2")
        self.assertIsNone(generation)

    def test_missing_rate_window_is_never_invented(self):
        _, generation = self.compiled("Toc do gui R2 eth0 bit/s")
        self.assertIsNone(generation)

    def test_explicit_time_is_not_silently_ignored(self):
        _, generation = self.compiled("Trang thai R2 luc 10:15")
        self.assertIsNone(generation)

    def test_out_of_capture_history_is_not_shortened(self):
        _, generation = self.compiled("Toc do gui R2 trong 2 gio bit/s")
        self.assertIsNone(generation)

    def test_direction_changes_metric_without_changing_window_or_scale(self):
        left, incoming = self.require_query("Toc do nhan R2 eth0 10 phut bit/s")
        right, outgoing = self.require_query("Toc do gui R2 eth0 10 phut bit/s")
        self.assertEqual(left.window_seconds, 600)
        self.assertEqual(left.window_seconds, right.window_seconds)
        self.assertEqual(incoming.query.replace("ifHCInOctets", "ifHCOutOctets"), outgoing.query)

    def test_utilization_ratio_converts_octets_to_bits(self):
        intent = Intent(family="traffic", direction="out", operation="utilization", window_seconds=600, unit="ratio")
        generation = compile_intent(intent, self.registry)
        self.assertRegex(generation.query, r"\b8\s*\*\s*rate\(")
        self.assertIn("ifHighSpeed", generation.query)

    def test_raw_counter_reset_operation_has_count_unit(self):
        for family in ("traffic", "errors", "discards"):
            with self.subTest(family=family):
                intent = Intent(family=family, direction="in", operation="resets", window_seconds=600, unit="count")
                generation = compile_intent(intent, self.registry)
                self.assertIn("resets(", generation.query)
                self.assertEqual(generation.unit, "count")

    def test_storage_ratio_cannot_discard_temporal_aggregation(self):
        intent = Intent(family="storage", operation="ratio", window_seconds=600, time_aggregation="avg_over_time", unit="percent")
        try:
            generation = compile_intent(intent, self.registry)
        except ValueError:
            return
        self.assertIn("avg_over_time(", generation.query)
        self.assertIn("10m", generation.query)

    def test_storage_slots_do_not_apply_to_cpu_or_capacity(self):
        for family, unit in (("cpu", "percent"), ("capacity", "megabits_per_second")):
            for fields in ({"storage_free": True}, {"storage_field": "size"}):
                with self.subTest(family=family, fields=fields), self.assertRaises(ValueError):
                    compile_intent(Intent(family=family, unit=unit, **fields), self.registry)

    def test_status_join_cannot_disappear_on_resource_metrics(self):
        for intent in (Intent(family="cpu", unit="percent", status_join="up_only"),
                       Intent(family="storage", operation="ratio", unit="percent", status_join="up_only"),
                       Intent(family="capacity", unit="megabits_per_second", status_join="up_only")):
            with self.subTest(family=intent.family), self.assertRaises(ValueError):
                compile_intent(intent, self.registry)

    def test_resource_metrics_cannot_take_interface_exclusions(self):
        for intent in (Intent(family="cpu", unit="percent", exclude_interfaces=["eth0"]),
                       Intent(family="storage", operation="ratio", unit="percent", exclude_interfaces=["eth0"])):
            with self.subTest(family=intent.family), self.assertRaises(ValueError):
                compile_intent(intent, self.registry)

    def test_up_filter_precedes_aggregate_or_is_refused(self):
        intent = Intent(family="traffic", direction="out", operation="rate", window_seconds=600,
                        aggregation="sum", group_by=["device"], unit="bits_per_second", status_join="up_only")
        try:
            generation = compile_intent(intent, self.registry)
        except ValueError:
            return
        query = generation.query
        match = re.search(r"sum\s+by\s*\(device\)\s*\(", query)
        self.assertIsNotNone(match, query)
        depth, closing = 1, None
        for index in range(match.end(), len(query)):
            depth += (query[index] == "(") - (query[index] == ")")
            if depth == 0:
                closing = index
                break
        self.assertIsNotNone(closing, query)
        self.assertIn("ifOperStatus", query[match.end():closing])
        self.assertIn(" and ", query[match.end():closing])

    def test_plain_rate_cannot_claim_percent_or_ratio(self):
        for unit in ("percent", "ratio"):
            with self.subTest(unit=unit), self.assertRaises(ValueError):
                compile_intent(Intent(family="traffic", direction="out", operation="rate", window_seconds=600, unit=unit), self.registry)

    def test_counter_ratio_cannot_claim_original_counter_unit(self):
        for family, unit in (("traffic", "bits_per_second"), ("errors", "errors_per_second"), ("discards", "packets_per_second")):
            with self.subTest(family=family), self.assertRaises(ValueError):
                compile_intent(Intent(family=family, direction="out", compare_direction="in", operation="rate",
                                      window_seconds=600, combine="ratio", unit=unit), self.registry)

    def test_cong_port_word_does_not_imply_sum(self):
        intent, generation = self.require_query("Số lỗi đầu ra của cổng eth0 trên R2 là bao nhiêu?")
        self.assertEqual(intent.aggregation, "")
        self.assertTrue(generation.query.startswith("ifOutErrors{"), generation.query)
        self.assertIn('ifName="eth0"', generation.query)

    def test_cong_addition_can_reduce_port_counters(self):
        intent, generation = self.require_query("Cộng các bộ đếm lỗi đầu ra của mọi cổng trên R2")
        self.assertEqual(intent.aggregation, "sum")
        self.assertTrue(generation.query.startswith("sum ("), generation.query)
        self.assertIn("ifOutErrors", generation.query)
        self.assertNotIn("count(", generation.query)

    def test_threshold_followed_by_sentence_comma(self):
        intent, generation = self.require_query("Tốc độ gửi R2 eth0 trong 10 phút lớn hơn 8, tính bằng Mbps")
        self.assertEqual(intent.threshold, 8)
        self.assertEqual(intent.operator, ">")
        self.assertEqual(generation.unit, "megabits_per_second")
        self.assertIn(" > 8", generation.query)

    def test_decimal_comma_survives_other_sentence_punctuation(self):
        intent, generation = self.require_query("Trên R2, tốc độ gửi eth0 trong 10 phút lớn hơn 1,25 Mbps?")
        self.assertEqual(intent.threshold, 1.25)
        self.assertEqual(generation.unit, "megabits_per_second")

    def test_between_range_requires_clarification(self):
        intent = interpret("Tốc độ gửi R2 eth0 trong 10 phút nằm giữa 10 và 20 Mbps", self.registry)
        self.assertTrue(intent.needs_clarification)
        self.assertFalse(compile_intent(intent, self.registry).query)

    def test_byte_per_second_unit_means_rate(self):
        for spelling in ("byte/giây", "byte/s", "byte mỗi giây", "bytes per second"):
            with self.subTest(spelling=spelling):
                intent, generation = self.require_query("Số byte nhận của eth0 trên R2 trong 10 phút, tính bằng " + spelling)
                self.assertEqual(intent.operation, "rate")
                self.assertEqual(generation.unit, "bytes_per_second")
                self.assertIn("rate(ifHCInOctets", generation.query)
                self.assertNotIn("increase(", generation.query)

    def test_preserve_zero_count_instruction_is_not_enum_predicate(self):
        intent, generation = self.require_query("Đếm interface up theo router. Giữ cả router có số lượng bằng 0.")
        self.assertEqual(intent.operator, "==")
        self.assertEqual(intent.threshold, 1)
        self.assertIn("== bool 1", generation.query)
        self.assertNotIn("== bool 0", generation.query)

    def test_explicit_enum_zero_is_preserved(self):
        intent, generation = self.require_query("Trạng thái R2 eth0 bằng 0")
        self.assertEqual(intent.threshold, 0)
        self.assertIn(" == 0", generation.query)

    def test_enum_two_count_preserves_zero_groups(self):
        intent, generation = self.require_query("Đếm interface có trạng thái bằng 2 theo router. Giữ cả router có số lượng bằng 0.")
        self.assertEqual(intent.threshold, 2)
        self.assertIn("sum by (device)", generation.query)
        self.assertIn("== bool 2", generation.query)

    def test_inclusive_comparators_words_and_symbols(self):
        for phrase, operator in (("lớn hơn hoặc bằng", ">="), ("nhỏ hơn hoặc bằng", "<="), (">=", ">="), ("<=", "<=")):
            with self.subTest(phrase=phrase):
                intent, generation = self.require_query("Tốc độ gửi R2 eth0 trong 10 phút " + phrase + " 7 Mbps")
                self.assertEqual(intent.operator, operator)
                self.assertEqual(intent.threshold, 7)
                self.assertIn(" " + operator + " 7", generation.query)

    def test_two_spelled_cpu_thresholds_require_clarification(self):
        intent = interpret("CPU R2 trên 10 và dưới 30 phần trăm", self.registry)
        self.assertTrue(intent.needs_clarification)
        self.assertFalse(compile_intent(intent, self.registry).query)

    def test_cpu_count_filters_load_before_counting(self):
        intent = Intent(family="cpu", unit="count", aggregation="count", group_by=["device"], operator=">", threshold=10)
        generation = compile_intent(intent, self.registry)
        self.assertIn("sum by (device)", generation.query)
        self.assertIn("hrProcessorLoad", generation.query)
        self.assertIn("> bool 10", generation.query)
        self.assertNotIn("count by", generation.query)

    def test_raw_storage_count_filters_size_before_counting(self):
        intent = Intent(family="storage", unit="count", operation="instant", storage_field="size",
                        aggregation="count", group_by=["device"], operator=">", threshold=10)
        generation = compile_intent(intent, self.registry)
        self.assertIn("sum by (device)", generation.query)
        self.assertIn("hrStorageSize", generation.query)
        self.assertIn("> bool 10", generation.query)

    def test_storage_ratio_count_cannot_keep_percent_unit(self):
        with self.assertRaises(ValueError):
            compile_intent(Intent(family="storage", operation="ratio", unit="percent", aggregation="count"), self.registry)


if __name__ == "__main__":
    unittest.main()
