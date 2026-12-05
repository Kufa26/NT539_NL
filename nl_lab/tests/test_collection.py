from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nl_lab import collection as c, labctl as ctl
from nl_lab.tests.support import test_directory


class CollectionTests(unittest.TestCase):
    def test_interfaces_resolve_by_ip_despite_shuffled_eth_names(self):
        def result(controller, *args, **kwargs):
            device = args[2].removeprefix("router-").upper()
            rows = [{"ifname": "eth%d@if999" % (10 - i), "addr_info": [{"local": ip}]}
                    for i, (ip, _, _) in enumerate(c.LINKS[device])]
            return SimpleNamespace(stdout=json.dumps(list(reversed(rows))))
        with patch.object(c, "docker", side_effect=result):
            network = c.Network(ctl)
        self.assertEqual(network.interfaces[("R3", "10.0.23.2")], "eth10")
        calls = []
        network.command = lambda device, *args: calls.append((device, args))
        network.restore()
        self.assertEqual(calls[0], ("R3", ("ip", "link", "set", "dev", "eth10", "up")))
        self.assertEqual(calls[1][1][-1], "10.0.12.2")

    def test_unexpected_iperf_error_is_not_ignored(self):
        with test_directory() as root:
            def execute(command, **kwargs):
                kwargs["stdout"].write('{"error":"cannot connect"}')
                return SimpleNamespace(returncode=1)
            with patch.object(c.subprocess, "run", side_effect=execute):
                with self.assertRaisesRegex(RuntimeError, "Traffic failed"):
                    c.traffic(ctl, root, "normal", 30, "2M")

    def test_iperf_result_requires_receiver_and_full_requested_duration(self):
        with test_directory() as root:
            def execute(command, **kwargs):
                kwargs["stdout"].write(json.dumps({"end": {"sum_sent": {"bytes": 100, "seconds": 9.0},
                                                              "sum_received": {"bytes": 50, "seconds": 9.0}}}))
                return SimpleNamespace(returncode=0)
            with patch.object(c.subprocess, "run", side_effect=execute):
                with self.assertRaisesRegex(RuntimeError, "Traffic failed"):
                    c.traffic(ctl, root, "high_load", 30, "35M")

    def test_intentional_outage_waits_full_interval(self):
        with test_directory() as root:
            def execute(command, **kwargs):
                kwargs["stdout"].write('{"error":"cannot connect"}')
                return SimpleNamespace(returncode=1)
            with patch.object(c.subprocess, "run", side_effect=execute), patch.object(c.time, "monotonic", side_effect=[100, 102]), patch.object(c.time, "sleep") as sleep:
                result = c.traffic(ctl, root, "link_down", 30, "2M", True)
            sleep.assert_called_once_with(28)
            self.assertFalse(result["traffic_success"])
            self.assertTrue((root / "link_down.iperf.json").is_file())

    def test_name_collision_fails_before_preflight_or_traffic(self):
        with test_directory() as root, patch.object(ctl, "RUNTIME", root), patch.object(c, "Network") as network:
            network.return_value.interfaces = {("R3", "10.0.23.2"): "eth0"}
            (root / "existing").mkdir()
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                c.collect(SimpleNamespace(name="existing", mode="dataset"), ctl)
            network.assert_not_called()
            self.assertFalse((root / ".collection.lock").exists())

    def test_failed_export_keeps_eight_phase_logs_and_recovery_window(self):
        with test_directory() as root, patch.object(ctl, "RUNTIME", root), patch.object(c, "Network") as network:
            network.return_value.interfaces = {("R3", "10.0.23.2"): "eth0"}
            def traffic(controller, folder, phase, duration, rate, expected_outage=False):
                (Path(folder) / (phase + ".iperf.json")).write_text("{}")
                return {"phase": phase, "end_time": 100000, "start_time": 99900}
            with patch.object(c, "preflight_checks", return_value={"passed": True}), patch.object(c, "traffic", side_effect=traffic), patch.object(c.time, "sleep"), patch.object(ctl, "query_checks", return_value={"passed": True}), patch.object(ctl, "capture", side_effect=RuntimeError("export error")), redirect_stdout(StringIO()) as output:
                with self.assertRaisesRegex(RuntimeError, "export error"):
                    c.collect(SimpleNamespace(name="test_run", mode="dataset"), ctl)
            record = json.loads((root / "test_run.run/run.json").read_text())
            self.assertEqual(record["status"], "export_failed")
            self.assertEqual(len(record["phases"]), 8)
            self.assertEqual(len(list((root / "test_run.run").glob("*.iperf.json"))), 8)
            self.assertIn("--from-run test_run", output.getvalue())
            network.return_value.restore.assert_called()

    def test_concurrent_collection_does_not_remove_existing_lock(self):
        with test_directory() as root, patch.object(ctl, "RUNTIME", root):
            (root / ".collection.lock").write_text("12345")
            with self.assertRaisesRegex(RuntimeError, "Another collection"):
                with c.collection_lock(ctl):
                    pass
            self.assertTrue((root / ".collection.lock").exists())


if __name__ == "__main__":
    unittest.main()
