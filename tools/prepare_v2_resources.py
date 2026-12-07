"""Authored schema-based resource development checks, independent of old test."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    rows = []
    def add(identifier, question, query, unit, slots):
        rows.append({"id": identifier, "level": "resources", "question": question, "gold_query": query,
                     "expected_status": "success", "expected_unit": unit, "expected_intent_slots": slots,
                     "split": "v2_development_resources", "review_status": "schema_authored; technical_review_pending; not_independent_test", "epsilon_abs": 1e-6})
    def cpu(identifier, question, query, **slots):
        add(identifier, question, query, "percent", {"family": "cpu", **slots})
    def storage(identifier, question, device, description, unit="percent", operator="", threshold=None):
        selector = '{job="nl_lab_resources"' + (',device="' + device + '"' if device else '') + ',hrStorageDescr="' + description + '"}'
        query = ('100 * ' if unit == 'percent' else '') + 'hrStorageUsed' + selector + ' / hrStorageSize' + selector
        if operator:
            query = '(' + query + ') ' + operator + ' ' + str(threshold)
        add(identifier, question, query, unit, {"family": "storage", "operation": "ratio", "devices": [device] if device else [],
            "storage_descr": description, "unit": unit, "operator": operator, "threshold": threshold})
    cpu("R_CPU_01", "CPU của từng processor trên R1 là bao nhiêu phần trăm?", 'hrProcessorLoad{job="nl_lab_resources",device="R1"}', devices=["R1"], aggregation="")
    cpu("R_CPU_02", "CPU trung bình của R2 là bao nhiêu phần trăm?", 'avg(hrProcessorLoad{job="nl_lab_resources",device="R2"})', devices=["R2"], aggregation="avg")
    cpu("R_CPU_03", "Tải CPU trung bình theo từng router là bao nhiêu phần trăm?", 'avg by (device) (hrProcessorLoad{job="nl_lab_resources"})', aggregation="avg", group_by=["device"])
    cpu("R_CPU_04", "Processor 196608 trên R3 có tải CPU bao nhiêu phần trăm?", 'hrProcessorLoad{job="nl_lab_resources",device="R3",hrDeviceIndex="196608"}', devices=["R3"], resource_index="196608")
    cpu("R_CPU_05", "CPU processor 196609 trên R4 có vượt 50 phần trăm?", 'hrProcessorLoad{job="nl_lab_resources",device="R4",hrDeviceIndex="196609"} > 50', devices=["R4"], resource_index="196609", operator=">", threshold=50)
    cpu("R_CPU_06", "CPU trung bình của từng processor trên R1 trong 10 phút qua?", 'avg_over_time(hrProcessorLoad{job="nl_lab_resources",device="R1"}[10m])', devices=["R1"], aggregation="", time_aggregation="avg_over_time", window_seconds=600)
    storage("R_RAM_01", "RAM R1 đã dùng bao nhiêu phần trăm?", "R1", "Physical memory")
    storage("R_RAM_02", "Tỷ lệ sử dụng RAM R2 là bao nhiêu?", "R2", "Physical memory", "ratio")
    storage("R_RAM_03", "RAM do mỗi SNMP agent báo cáo đã dùng bao nhiêu phần trăm?", "", "Physical memory")
    storage("R_RAM_04", "RAM R4 sử dụng vượt 50 phần trăm?", "R4", "Physical memory", "percent", ">", 50)
    storage("R_STORAGE_01", "Storage /dev/shm trên R3 đã sử dụng bao nhiêu phần trăm?", "R3", "/dev/shm")
    storage("R_STORAGE_02", "Tỷ lệ sử dụng Virtual memory trên R1 là bao nhiêu?", "R1", "Virtual memory", "ratio")
    for identifier, question in [
        ("R_GUARD_01", "Tốc độ tăng CPU R1 trong 5 phút qua là bao nhiêu?"),
        ("R_GUARD_02", "RAM R1 dùng bao nhiêu byte?"),
        ("R_GUARD_03", "CPU và RAM trên R2 đã sử dụng bao nhiêu phần trăm?"),
        ("R_GUARD_04", "Storage /does-not-exist trên R1 sử dụng bao nhiêu phần trăm?"),
    ]:
        rows.append({"id": identifier, "level": "guard", "question": question, "expected_status": "needs_clarification",
                     "split": "v2_development_resources", "review_status": "schema_authored_guard; no_human_approval_claim"})
    output = ROOT / "data/questions/v2_resources.jsonl"
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("Wrote %s schema-authored resource development checks" % len(rows))


if __name__ == "__main__":
    main()
