"""Authored operator variants for v3 development after exposed-regression review.

Gold queries below are manually specified from observed schema and operator
meaning. This corpus is development material, never an independent blind test.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    rows = []
    def add(question, query, unit, slots):
        rows.append({"id": "V3_%02d" % (len(rows) + 1), "level": "operators", "question": question,
                     "gold_query": query, "expected_unit": unit, "expected_status": "success",
                     "expected_intent_slots": slots, "split": "v3_adapted_development", "epsilon_abs": 1e-6,
                     "review_status": "schema_authored_after_exposed_regression; technical_review_pending"})
    def guard(question):
        rows.append({"id": "V3_G_%02d" % (len(rows) + 1), "level": "guard", "question": question,
                     "expected_status": "needs_clarification", "split": "v3_adapted_development",
                     "review_status": "schema_authored_guard; no_human_approval_claim"})
    interface = '{job="nl_lab"}'
    resource = '{job="nl_lab_resources"}'
    add("Đọc bộ đếm byte nhận tích lũy eth0 tại R2", 'ifHCInOctets{job="nl_lab",device="R2",ifName="eth0"}', "bytes", {"family": "traffic", "operation": "instant", "direction": "in", "devices": ["R2"], "interfaces": ["eth0"], "aggregation": ""})
    add("Bộ đếm discard đầu vào của R4 hiện bằng bao nhiêu?", 'ifInDiscards{job="nl_lab",device="R4"}', "packets", {"family": "discards", "direction": "in", "operation": "instant", "aggregation": ""})
    add("Bộ đếm byte gửi của R3 có vượt 2000000 byte?", 'ifHCOutOctets{job="nl_lab",device="R3"} > 2000000', "bytes", {"family": "traffic", "direction": "out", "operation": "instant", "operator": ">", "threshold": 2000000, "aggregation": ""})
    add("CPU cao nhất trong 15 phút của từng processor trên R4", 'max_over_time(hrProcessorLoad{job="nl_lab_resources",device="R4"}[15m])', "percent", {"family": "cpu", "time_aggregation": "max_over_time", "window_seconds": 900, "rank": ""})
    add("CPU thấp nhất trong 5 phút của từng processor trên R2", 'min_over_time(hrProcessorLoad{job="nl_lab_resources",device="R2"}[5m])', "percent", {"family": "cpu", "time_aggregation": "min_over_time", "window_seconds": 300, "rank": ""})
    add("Mã vận hành lớn nhất quan sát trong 10 phút tại mỗi cổng R1", 'max_over_time(ifOperStatus{job="nl_lab",device="R1"}[10m])', "enum", {"family": "oper_status", "time_aggregation": "max_over_time", "window_seconds": 600, "rank": ""})
    add("Physical memory used thấp nhất trong 2 phút tại R3 theo đơn vị cấp phát", 'min_over_time(hrStorageUsed{job="nl_lab_resources",device="R3",hrStorageDescr="Physical memory"}[2m])', "unknown", {"family": "storage", "storage_field": "used", "time_aggregation": "min_over_time", "window_seconds": 120})
    add("Tải một phút của từng processor thuộc agent R4", 'hrProcessorLoad{job="nl_lab_resources",device="R4"}', "percent", {"family": "cpu", "time_aggregation": ""})
    add("Kích thước Virtual memory tại R2 theo đơn vị cấp phát gốc", 'hrStorageSize{job="nl_lab_resources",device="R2",hrStorageDescr="Virtual memory"}', "unknown", {"family": "storage", "storage_field": "size", "storage_descr": "Virtual memory", "operation": "instant"})
    add("Lượng used storage /dev/shm của R4 theo đơn vị cấp phát", 'hrStorageUsed{job="nl_lab_resources",device="R4",hrStorageDescr="/dev/shm"}', "unknown", {"family": "storage", "storage_field": "used", "storage_descr": "/dev/shm", "operation": "instant"})
    add("Mỗi agent có bao nhiêu processor xuất metric?", 'count by (device) (hrProcessorLoad{job="nl_lab_resources"})', "count", {"family": "cpu", "aggregation": "count", "group_by": ["device"]})
    add("Độ lệch chuẩn tải CPU giữa các processor của từng agent", 'stddev by (device) (hrProcessorLoad{job="nl_lab_resources"})', "percent", {"family": "cpu", "aggregation": "stddev", "group_by": ["device"]})
    add("Tốc độ danh định nhỏ nhất trong các interface của mỗi router bằng bao nhiêu Mbps?", 'min by (device) (ifHighSpeed{job="nl_lab"})', "megabits_per_second", {"family": "capacity", "aggregation": "min", "group_by": ["device"], "rank": ""})
    add("Cộng byte gửi tăng thêm trong 2 phút trên toàn bộ interface", 'sum(increase(ifHCOutOctets{job="nl_lab"}[2m]))', "bytes", {"family": "traffic", "direction": "out", "operation": "increase", "aggregation": "sum", "window_seconds": 120})
    add("Hai interface nhận thấp nhất trong 2 phút theo byte/giây", 'bottomk(2, rate(ifHCInOctets{job="nl_lab"}[2m]))', "bytes_per_second", {"family": "traffic", "direction": "in", "rank": "bottom", "k": 2, "unit": "bytes_per_second"})
    add("Phần trăm Physical memory còn trống do R3 báo cáo", '100 * (1 - hrStorageUsed{job="nl_lab_resources",device="R3",hrStorageDescr="Physical memory"} / hrStorageSize{job="nl_lab_resources",device="R3",hrStorageDescr="Physical memory"})', "percent", {"family": "storage", "operation": "ratio", "storage_free": True, "devices": ["R3"]})
    add("Tổng tốc độ nhận cộng gửi trên từng interface R2 trong 2 phút tính bit/giây", '8 * (rate(ifHCInOctets{job="nl_lab",device="R2"}[2m]) + rate(ifHCOutOctets{job="nl_lab",device="R2"}[2m]))', "bits_per_second", {"family": "traffic", "direction": "in", "compare_direction": "out", "combine": "sum", "window_seconds": 120, "devices": ["R2"]})
    add("Chênh lệch tốc độ gửi trừ nhận của R1 trong 10 phút theo byte/giây", 'rate(ifHCOutOctets{job="nl_lab",device="R1"}[10m]) - rate(ifHCInOctets{job="nl_lab",device="R1"}[10m])', "bytes_per_second", {"family": "traffic", "direction": "out", "compare_direction": "in", "combine": "difference", "window_seconds": 600})
    add("Độ lệch tuyệt đối tốc độ nhận và gửi trên R3 trong 2 phút theo byte/giây", 'abs(rate(ifHCInOctets{job="nl_lab",device="R3"}[2m]) - rate(ifHCOutOctets{job="nl_lab",device="R3"}[2m]))', "bytes_per_second", {"family": "traffic", "combine": "absolute_difference", "window_seconds": 120})
    add("Tỷ số tốc độ gửi trên tốc độ nhận tại R4 trong 10 phút, chỉ giữ tốc độ nhận dương", 'rate(ifHCOutOctets{job="nl_lab",device="R4"}[10m]) / (rate(ifHCInOctets{job="nl_lab",device="R4"}[10m]) > 0)', "ratio", {"family": "traffic", "direction": "out", "compare_direction": "in", "combine": "ratio", "window_seconds": 600})
    add("Tổng lỗi đầu vào cộng đầu ra tăng trong 5 phút trên từng cổng R1", 'increase(ifInErrors{job="nl_lab",device="R1"}[5m]) + increase(ifOutErrors{job="nl_lab",device="R1"}[5m])', "errors", {"family": "errors", "combine": "sum", "aggregation": "", "window_seconds": 300})
    add("Discard chiều vào cộng chiều ra tăng bao nhiêu trong 10 phút trên từng cổng R4", 'increase(ifInDiscards{job="nl_lab",device="R4"}[10m]) + increase(ifOutDiscards{job="nl_lab",device="R4"}[10m])', "packets", {"family": "discards", "combine": "sum", "aggregation": "", "window_seconds": 600})
    add("Mã vận hành các interface R1 ngoại trừ eth0", 'ifOperStatus{job="nl_lab",device="R1",ifName!="eth0"}', "enum", {"family": "oper_status", "exclude_interfaces": ["eth0"], "devices": ["R1"]})
    add("Cổng R4 được bật quản trị nhưng không up về vận hành; trả mã vận hành", '(ifOperStatus{job="nl_lab",device="R4"} != 1) and (ifAdminStatus{job="nl_lab",device="R4"} == 1)', "enum", {"family": "oper_status", "status_join": "oper_not_up_admin_up", "devices": ["R4"]})
    add("Với từng cổng R2 trả 1 nếu mã vận hành khác mã quản trị và 0 nếu bằng nhau", 'ifOperStatus{job="nl_lab",device="R2"} != bool ifAdminStatus{job="nl_lab",device="R2"}', "boolean", {"family": "oper_status", "status_join": "oper_admin_different", "devices": ["R2"]})
    add("Chỉ interface đang up trên R1, tốc độ gửi trong 2 phút theo byte/giây", 'rate(ifHCOutOctets{job="nl_lab",device="R1"}[2m]) and (ifOperStatus{job="nl_lab",device="R1"} == 1)', "bytes_per_second", {"family": "traffic", "direction": "out", "status_join": "up_only", "window_seconds": 120})
    guard("CPU trên interface eth1 của R3 theo byte/giây")
    guard("RAM R1 tính bằng GB")
    guard("Đọc dung lượng ổ SSD vật lý của router R99")
    guard("Tỷ lệ lỗi CRC đầu vào của R1 trong 2 phút")
    path = ROOT / "data/questions/v3_targeted.jsonl"
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("Wrote %s v3 development operator/guard cases" % len(rows))


if __name__ == "__main__":
    main()
