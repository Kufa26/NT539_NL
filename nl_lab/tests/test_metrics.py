from pathlib import Path
import unittest

from lab.metrics import Sample, container_samples, interface_samples, parse_ping, render
from support import test_directory


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.item = {"device": "R3", "ifName": "eth1", "mbps": 10,
                     "peer_device": "R2", "peer_ifName": "eth2"}
        self.link = {"ifname": "eth1", "ifindex": 7, "operstate": "DOWN", "flags": ["BROADCAST"],
                     "stats64": {"rx": {"bytes": 321, "errors": 0, "dropped": 2},
                                 "tx": {"bytes": 123, "errors": 0, "dropped": 0}}}

    def test_kernel_counters_and_qdisc_drops_stay_distinct(self):
        samples = interface_samples(self.item, self.link, [
            {"root": True, "drops": 50}, {"parent": "1:", "drops": 50}])
        values = {sample.name: sample.value for sample in samples}
        self.assertEqual(values["ifInErrors"], 0)
        self.assertEqual(values["ifInDiscards"], 2)
        self.assertEqual(values["lab_qdisc_drops_total"], 50)
        self.assertEqual(values["ifHCInOctets"], 321)
        self.assertEqual(values["ifOperStatus"], 2)
        self.assertEqual(values["ifAdminStatus"], 2)

    def test_missing_counter_does_not_become_zero(self):
        del self.link["stats64"]["rx"]["bytes"]
        with self.assertRaises(KeyError):
            interface_samples(self.item, self.link, [])

    def test_carrier_failure_and_admin_enable_are_different(self):
        self.link.update(operstate="LOWERLAYERDOWN", flags=["UP"])
        values = {s.name: s.value for s in interface_samples(self.item, self.link, [])}
        self.assertEqual(values["ifOperStatus"], 7)
        self.assertEqual(values["ifAdminStatus"], 1)

    def test_failed_ping_has_no_fabricated_latency(self):
        result = parse_ping("3 packets transmitted, 0 received, +3 errors, 100% packet loss, time 402ms")
        self.assertEqual(result, {"loss_ratio": 1, "success": 0})

    def test_partial_ping_loss_and_milliseconds_conversion(self):
        result = parse_ping("3 packets transmitted, 2 received, 33.3333% packet loss\n"
                            "rtt min/avg/max/mdev = 20.0/25.5/31.0/0.1 ms")
        self.assertAlmostEqual(result["loss_ratio"], 1 / 3)
        self.assertEqual(result["rtt_seconds"], 0.0255)
        self.assertEqual(result["success"], 1)

    def test_probe_tool_failure_is_not_network_health(self):
        with self.assertRaises(ValueError):
            parse_ping("ping: Operation not permitted")

    def test_counter_exposition_preserves_promql_names(self):
        value = render([Sample("ifHCInOctets", {"device": "R1", "ifName": "eth2", "ifIndex": "3"}, 123)])
        self.assertIn("# TYPE ifHCInOctets counter\n", value)
        self.assertNotIn("ifHCInOctets_total", value)
        self.assertIn('ifHCInOctets{device="R1",ifIndex="3",ifName="eth2"} 123', value)

    def test_duplicate_series_is_rejected(self):
        sample = Sample("lab_probe_collection_success", {}, 1)
        with self.assertRaises(ValueError):
            render([sample, sample])

    def test_resource_scope_and_unlimited_memory(self):
        with test_directory() as temporary:
            root = Path(temporary)
            (root / "cpu.stat").write_text("usage_usec 1500000\nuser_usec 1000000\n", encoding="utf-8")
            (root / "memory.current").write_text("1024", encoding="utf-8")
            (root / "memory.max").write_text("max", encoding="utf-8")
            samples = container_samples(root)
        values = {sample.name: sample.value for sample in samples}
        self.assertEqual(values["lab_container_cpu_usage_seconds_total"], 1.5)
        self.assertNotIn("lab_container_memory_limit_bytes", values)
        self.assertTrue(all(sample.labels == {"scope": "lab_container"} for sample in samples))


if __name__ == "__main__":
    unittest.main()

