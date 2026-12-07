import copy
import math
import unittest
from unittest.mock import patch

from nl_lab import labctl as ctl
from nl_lab.tests.test_capture_quality import inventory


class QueryChecksTests(unittest.TestCase):
    def setUp(self):
        self.requested = 1796457664.7038
        self.evaluated = 1796457664.704
        self.targets = {"resultType": "vector", "result": [
            {"metric": {"device": device}, "value": [self.evaluated, "1"]}
            for device in ctl.HISTORY_DEVICES]}
        self.target_ages = {"resultType": "vector", "result": [
            {"metric": {"device": device}, "value": [self.evaluated, "2"]}
            for device in ctl.HISTORY_DEVICES]}
        self.rows = [{"metric": labels, "values": [[self.evaluated - 2, "1"]]}
                     for labels in inventory()]
        self.calls = []

    def fake_query(self, expression, timestamp=None):
        self.calls.append((expression, timestamp))
        if expression.startswith("up{"):
            return self.targets
        if expression.startswith("time() -"):
            return self.target_ages
        if expression.endswith("]"):
            return {"resultType": "matrix", "result": self.rows}
        # Instant vector timestamps are evaluation times, even for old samples.
        return {"resultType": "vector", "result": [
            {"metric": row["metric"], "value": [self.evaluated, row["values"][-1][1]]}
            for row in self.rows if row["values"]]}

    def check(self, timestamp=None):
        with patch.object(ctl, "query", side_effect=self.fake_query):
            return ctl.query_checks(self.requested if timestamp is None else timestamp)

    def test_submillisecond_rounding_does_not_reject_healthy_targets_and_90_series(self):
        result = self.check()
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["required_interface_counts_by_device"]["ifHCInOctets"],
                         ctl.EXPECTED_INTERFACES)

    def test_query_time_is_floored_to_milliseconds_for_live_and_historical_checks(self):
        for live in (False, True):
            with self.subTest(live=live), patch.object(ctl, "time") as clock:
                clock.time.return_value = self.requested
                self.calls.clear()
                with patch.object(ctl, "query", side_effect=self.fake_query):
                    result = ctl.query_checks() if live else ctl.query_checks(self.requested)
                self.assertTrue(result["passed"], result["failures"])
                expected = math.floor(self.requested * 1000) / 1000
                self.assertTrue(all(timestamp == expected for _, timestamp in self.calls))

    def test_recent_query_timestamp_does_not_hide_stale_metric_sample(self):
        self.rows[0]["values"] = [[self.evaluated - 20, "1"]]
        result = self.check(self.evaluated)
        self.assertFalse(result["passed"])
        self.assertTrue(any("Stale or future-dated interface sample" in x for x in result["failures"]))
        self.assertFalse(any("Invalid numeric value" in x for x in result["failures"]))

    def test_latest_raw_sample_is_used_instead_of_older_points(self):
        self.rows[0]["values"].insert(0, [self.evaluated - 20, "1"])
        result = self.check()
        self.assertTrue(result["passed"], result["failures"])

    def test_native_sample_freshness_boundaries(self):
        for age, expected in ((0, True), (15, True), (15.001, False), (-0.001, False)):
            with self.subTest(age=age):
                self.rows[0]["values"] = [[self.evaluated - age, "1"]]
                result = self.check(self.evaluated)
                self.assertEqual(result["passed"], expected, result["failures"])

    def test_instant_vector_cannot_replace_native_sample_timestamps(self):
        response = {"resultType": "vector", "result": []}
        with patch.object(ctl, "query", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "native sample timestamps"):
                ctl.query_checks(self.requested)

    def test_missing_and_empty_interface_series_are_rejected(self):
        original = copy.deepcopy(self.rows)
        for empty in (False, True):
            with self.subTest(empty=empty):
                self.rows = copy.deepcopy(original)
                if empty:
                    self.rows[0]["values"] = []
                else:
                    self.rows.pop()
                self.assertFalse(self.check()["passed"])

    def test_invalid_numeric_samples_are_still_rejected(self):
        for value in ("NaN", "+Inf", "-Inf", "-1"):
            with self.subTest(value=value):
                self.rows[0]["values"][-1][1] = value
                result = self.check()
                self.assertFalse(result["passed"])
                self.assertTrue(any("Invalid numeric value" in x for x in result["failures"]))

    def test_invalid_if_mib_status_is_still_rejected(self):
        for name, value in (("ifOperStatus", "8"), ("ifOperStatus", "1.5"),
                            ("ifAdminStatus", "4")):
            with self.subTest(name=name, value=value):
                rows = copy.deepcopy(self.rows)
                next(row for row in self.rows if row["metric"]["__name__"] == name)["values"][-1][1] = value
                result = self.check()
                self.assertFalse(result["passed"])
                self.assertTrue(any("Invalid IF-MIB" in x for x in result["failures"]))
                self.rows = rows

    def test_down_or_missing_target_is_still_rejected(self):
        self.targets["result"][0]["value"][1] = "0"
        self.assertFalse(self.check()["passed"])
        self.targets["result"].pop(0)
        self.assertFalse(self.check()["passed"])

    def test_stale_or_future_target_age_is_still_rejected(self):
        for age in ("20", "-1", "NaN", "+Inf"):
            with self.subTest(age=age):
                self.target_ages["result"][0]["value"][1] = age
                result = self.check()
                self.assertFalse(result["passed"])
                self.assertTrue(any("SNMP target samples are stale" in x for x in result["failures"]))


if __name__ == "__main__":
    unittest.main()
