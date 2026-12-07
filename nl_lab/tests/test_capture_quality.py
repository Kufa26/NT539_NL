from contextlib import ExitStack, redirect_stdout
import copy
from io import StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nl_lab import labctl as ctl
from nl_lab.tests.support import test_directory
from nl2promql.capture import load_capture

END = 100000


def inventory():
    return [{"__name__": metric, "job": "nl_lab", "device": device, "ifName": "eth" + str(index),
             "ifIndex": str(index + 2), "instance": device + ":161"}
            for metric in ctl.HISTORY_METRICS for device, count in ctl.EXPECTED_INTERFACES.items()
            for index in range(count)]


def healthy_coverage():
    return [{"labels": labels, "first_sample_at": END - 3655, "last_sample_at": END,
             "sample_count": 732, "samples_in_last_hour": 720, "max_gap_last_hour_seconds": 5}
            for labels in inventory()]


class FakeSource:
    def query(self, expression, end):
        duration_ms = int(expression.rsplit("[", 1)[1][:-3])
        start = end - duration_ms / 1000
        points = [[t, "100"] for t in range(END - 5000, END + 1, 5) if start < t <= end]
        return {"resultType": "matrix", "result": [{"metric": labels, "values": points} for labels in inventory()]}


class CaptureQualityTests(unittest.TestCase):
    def test_nine_metrics_all_ten_distinct_interfaces_pass(self):
        passed, minimum, details = ctl.assess_history_coverage(healthy_coverage(), END)
        self.assertTrue(passed)
        self.assertEqual(minimum, 3655)
        self.assertEqual(len(details), 9)

    def test_optional_late_series_does_not_invalidate_if_mib_history(self):
        rows = healthy_coverage() + [{"labels": {"__name__": "hrProcessorLoad"}, "first_sample_at": END - 1}]
        self.assertTrue(ctl.assess_history_coverage(rows, END)[0])

    def test_missing_one_interface_is_rejected_even_with_more_than_eight(self):
        self.assertFalse(ctl.assess_history_coverage(healthy_coverage()[1:], END)[0])

    def test_stale_sparse_gapped_and_short_series_are_rejected(self):
        for change in ({"last_sample_at": END - 20}, {"samples_in_last_hour": 100},
                       {"max_gap_last_hour_seconds": 35}, {"first_sample_at": END - 3595}):
            with self.subTest(change=change):
                rows = healthy_coverage()
                rows[0].update(change)
                self.assertFalse(ctl.assess_history_coverage(rows, END)[0])

    def test_duplicate_interface_cannot_replace_missing_device_coverage(self):
        rows = healthy_coverage()
        rows[1] = copy.deepcopy(rows[0])
        self.assertFalse(ctl.assess_history_coverage(rows, END)[0])

    def test_raw_export_native_samples_chunk_boundaries_and_no_append(self):
        with test_directory() as root:
            path = root / "series.jsonl"
            path.write_text("old garbage\n")
            result = ctl.export_raw(FakeSource(), '{job="nl_lab"}', END - 3660, END, path, 1200)
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            samples = [(tuple(sorted(row["labels"].items())), point[0]) for row in rows for point in row["values"]]
            self.assertEqual(len(samples), len(set(samples)))
            self.assertEqual(result["sample_count"], 90 * 732)
            self.assertTrue(ctl.assess_history_coverage(result["series_coverage"], END)[0])
            with self.assertRaises(ValueError):
                ctl.export_raw(FakeSource(), "metric", 0, 1, path, 0)

    def run_capture(self, root, history, snapshot=False, snapshot_error=False):
        args = SimpleNamespace(name="capture", history=history, start=None, end=END,
                               from_run=None, no_snapshot=not snapshot, require_one_hour=True)
        def prom(path, *args, **kwargs):
            return {"data": {"version": "test"} if path == "status/buildinfo" else {}}
        with ExitStack() as stack:
            stack.enter_context(patch.object(ctl, "RUNTIME", root))
            stack.enter_context(patch.object(ctl, "Prometheus", return_value=FakeSource()))
            stack.enter_context(patch.object(ctl, "prom", side_effect=prom))
            stack.enter_context(patch.object(ctl, "query_checks", return_value={"passed": True}))
            stack.enter_context(patch.object(ctl, "query", return_value={"resultType": "vector", "result": []}))
            if snapshot_error:
                stack.enter_context(patch.object(ctl, "copy_snapshot", side_effect=RuntimeError("snapshot unavailable")))
            stack.enter_context(redirect_stdout(StringIO()))
            return ctl.capture(args)

    def test_capture_to_application_contract_and_hashes(self):
        with test_directory() as root:
            manifest = self.run_capture(root, 3660)
            registry, loaded = load_capture(root / "capture")
            self.assertEqual(loaded["status"], "complete")
            self.assertEqual(len(registry.available()), 9)
            self.assertEqual(len(registry.series), 90)
            for relative, digest in manifest["files_sha256"].items():
                self.assertEqual(ctl.hash_file(root / "capture" / relative), digest)

    def test_failed_hour_gate_keeps_export_and_diagnostics(self):
        with test_directory() as root:
            with self.assertRaisesRegex(RuntimeError, "ALL exported files were kept"):
                self.run_capture(root, 3600)
            self.assertTrue((root / "capture/series.jsonl").is_file())
            manifest = json.loads((root / "capture/manifest.json").read_text())
            self.assertEqual(manifest["status"], "quality_failed")
            self.assertFalse(manifest["one_hour_history_available"])

    def test_snapshot_error_keeps_raw_files_and_failed_manifest(self):
        with test_directory() as root:
            with self.assertRaisesRegex(RuntimeError, "snapshot unavailable"):
                self.run_capture(root, 3660, True, True)
            manifest = json.loads((root / "capture/manifest.json").read_text())
            self.assertEqual(manifest["status"], "failed")
            self.assertIn("series.jsonl", manifest["files_sha256"])

    def test_safe_names_reject_path_traversal(self):
        for name in ("../x", "..", "x/y", "x\\y", "", "x y"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ctl.valid_name(name)

    def test_snapshot_check_removes_only_the_temporary_tsdb_copy(self):
        with test_directory() as root:
            calls = []
            def compose(*args):
                calls.append(args)
                if args[0] == "cp":
                    block = root / "snapshot" / "01block"
                    block.mkdir(parents=True)
                    (block / "meta.json").write_text("{}")
            with patch.object(ctl, "prom", return_value={"data": {"name": "01ABCDEF"}}), patch.object(ctl, "compose", side_effect=compose):
                result = ctl.copy_snapshot(root / "snapshot")
            self.assertEqual(result["name"], "01ABCDEF")
            self.assertEqual(calls[-1], ("exec", "-T", "prometheus", "rm", "-rf", "--", "/prometheus/snapshots/01ABCDEF"))
            self.assertTrue((root / "snapshot/01block/meta.json").is_file())

    def test_snapshot_failure_still_cleans_the_generated_tsdb_copy(self):
        with test_directory() as root:
            calls = []
            def compose(*args):
                calls.append(args)
                if args[0] == "cp":
                    raise RuntimeError("disk copy failed")
            with patch.object(ctl, "prom", return_value={"data": {"name": "01ABCDEF"}}), patch.object(ctl, "compose", side_effect=compose):
                with self.assertRaisesRegex(RuntimeError, "disk copy failed"):
                    ctl.copy_snapshot(root / "snapshot")
            self.assertEqual(calls[-1][0], "exec")

    def test_query_gate_requires_all_targets_and_expected_per_device_interfaces(self):
        targets = {"resultType": "vector", "result": [
            {"metric": {"device": d}, "value": [END, "1"]} for d in ctl.HISTORY_DEVICES]}
        ages = {"resultType": "vector", "result": [
            {"metric": {"device": d}, "value": [END, "2"]} for d in ctl.HISTORY_DEVICES]}
        rows = []
        for labels in inventory():
            item = dict(labels)
            item["__name__"], item["device"] = labels["__name__"], labels["device"]
            rows.append({"metric": item, "values": [[END - 2, "1"]]})

        def query(expression, timestamp=None):
            if expression.startswith("up{"):
                return targets
            if expression.startswith("time() -"):
                return ages
            return {"resultType": "matrix", "result": rows}

        with patch.object(ctl, "query", side_effect=query):
            self.assertTrue(ctl.query_checks(END)["passed"])
        missing = copy.deepcopy(rows)
        missing.pop()
        with patch.object(ctl, "query", side_effect=[targets, {"resultType": "matrix", "result": missing}, ages]):
            result = ctl.query_checks(END)
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
