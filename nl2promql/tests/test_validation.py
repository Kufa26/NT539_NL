import unittest
from pathlib import Path

from nl2promql.schema import SchemaRegistry
from nl2promql.validation import selectors, validate_query

ROOT = Path(__file__).resolve().parents[2]


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")

    def test_selector_parser_respects_quoted_braces_commas_and_regex(self):
        result = selectors('ifHCOutOctets{device="R1",ifName=~"eth[13]"}[5m]')
        self.assertEqual(result[0][0], "ifHCOutOctets")
        self.assertEqual(result[0][1][1], ("ifName", "=~", "eth[13]"))

    def test_valid_query_and_counter_gauge_mismatch(self):
        valid = validate_query('rate(ifHCOutOctets{job="nl_lab",device="R1"}[5m])', self.registry)
        self.assertEqual(valid, [])
        invalid = validate_query('rate(ifOperStatus{device="R1"}[5m])', self.registry)
        self.assertEqual(invalid[0].category, "counter_required")

    def test_unknown_metric_and_labels_are_reported(self):
        result = validate_query('made_up_metric{device="R1"}', self.registry)
        self.assertEqual(result[0].category, "unknown_metric")
        result = validate_query('ifOperStatus{router="R1"}', self.registry)
        self.assertEqual(result[0].category, "unknown_label")

    def test_fixed_time_scope_rejects_relative_query_time_modifiers(self):
        result = validate_query('ifOperStatus{device="R1"} offset 5m', self.registry)
        self.assertEqual(result[0].category, "unsupported_query")

    def test_rejects_long_windows_and_subqueries_before_http(self):
        self.assertEqual(validate_query('rate(ifHCOutOctets[2h])', self.registry)[0].category, "unsupported_query")
        self.assertEqual(validate_query('rate(ifHCOutOctets[90m])', self.registry)[0].category, "unsupported_query")
        self.assertEqual(validate_query('max_over_time(ifHCOutOctets[5m:1m])', self.registry)[0].category, "unsupported_query")
        self.assertEqual(validate_query('rate(ifHCOutOctets[1m500ms])', self.registry), [])

    def test_frozen_schema_rejects_absent_optional_label(self):
        document = dict(self.registry.document)
        document["series"] = [{"__name__": "ifHCInOctets", "device": "R1", "job": "nl_lab"}]
        registry = SchemaRegistry(document)
        issue = validate_query('ifHCInOctets{ifName="eth1"}', registry)
        self.assertTrue(any(item.category == "unknown_label" for item in issue))

    def test_label_string_escape_is_decoded(self):
        result = selectors('ifOperStatus{ifName="eth\\\"1"}')
        self.assertEqual(result[0][1][0][2], 'eth"1')

    def test_valid_promql_single_quotes_and_raw_strings_are_not_schema_errors(self):
        for expr in ("ifOperStatus{device='R1'}", 'ifOperStatus{device=`R1`}'):
            self.assertEqual(validate_query(expr, self.registry), [])
        result = selectors("ifOperStatus{ifName='eth\\x31'}")
        self.assertEqual(result[0][1][0][2], "eth1")


if __name__ == "__main__":
    unittest.main()
