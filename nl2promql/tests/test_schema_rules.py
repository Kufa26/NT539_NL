import unittest
from pathlib import Path

from nl2promql.rules import generate
from nl2promql.schema import SchemaRegistry


ROOT = Path(__file__).resolve().parents[2]


class SchemaAndRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = SchemaRegistry.load(ROOT / "nl_lab/catalog/metrics.json")

    def test_schema_selection_finds_metric_and_preserves_provenance(self):
        names = self.registry.select("Tốc độ gửi trung bình của R1")
        self.assertIn("ifHCOutOctets", names)
        self.assertEqual(self.registry.context(names)["source_kind"], "catalog_unverified")

    def test_utilization_forces_numerator_and_denominator_schema(self):
        names = self.registry.select("Mức sử dụng chiều gửi của interface trong 5 phút")
        self.assertIn("ifHCOutOctets", names)
        self.assertIn("ifHighSpeed", names)

    def test_b2_makes_specific_status_and_capacity_queries(self):
        status = generate("Trạng thái vận hành của eth1 trên R3 là gì?", self.registry)
        self.assertEqual(status.query, 'ifOperStatus{job="nl_lab",device="R3",ifName="eth1"}')
        capacity = generate("Interface nào trên R1 có dung lượng danh định ít nhất 20 Mbps?", self.registry)
        self.assertEqual(capacity.query, 'ifHighSpeed{job="nl_lab",device="R1"} >= 20')

    def test_b2_keeps_direction_units_and_windows(self):
        result = generate("Tốc độ gửi trung bình 5 phút qua của eth3 trên R1 là bao nhiêu bit mỗi giây?", self.registry)
        self.assertEqual(result.query, '8 * rate(ifHCOutOctets{job="nl_lab",device="R1",ifName="eth3"}[5m])')
        self.assertEqual(result.unit, "bits_per_second")
        self.assertEqual(result.window_seconds, 300)
        inbound = generate("eth2 trên R2 đã nhận thêm bao nhiêu byte trong 10 phút qua?", self.registry)
        self.assertIn("increase(ifHCInOctets", inbound.query)
        self.assertEqual(inbound.window_seconds, 600)

    def test_b2_declines_auxiliary_qdisc_metric_outside_snmp_schema(self):
        result = generate("eth2 trên R2 đã tăng bao nhiêu gói bị qdisc loại trong một giờ qua?", self.registry)
        self.assertTrue(result.needs_clarification)
        self.assertIn("không thuộc schema SNMP", result.message)

    def test_b2_handles_admin_down_separately_from_oper_down(self):
        admin = generate("Interface nào trên R3 đang bị tắt về mặt quản trị?", self.registry)
        self.assertEqual(admin.query, 'ifAdminStatus{job="nl_lab",device="R3"} == 2')
        operational = generate("Những interface nào trong lab không ở trạng thái up?", self.registry)
        self.assertEqual(operational.query, 'ifOperStatus{job="nl_lab"} != 1')

    def test_b2_asks_for_missing_threshold_and_declines_unsupported_queries(self):
        loss = generate("Probe H1 đến H2 có tỷ lệ mất gói vượt 5 phần trăm không?", self.registry)
        self.assertTrue(loss.needs_clarification)
        self.assertIn("không có metric mất gói", loss.message)
        unsupported = generate("Hãy giải thích vì sao mạng bị lỗi.", self.registry)
        self.assertTrue(unsupported.needs_clarification)


if __name__ == "__main__":
    unittest.main()
