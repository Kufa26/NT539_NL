"""Directly label the supplied Vietnamese challenge set with typed v4 intents.

This utility intentionally does not import or call the semantic parser.
"""
import json
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "finetune/data"
sys.path.insert(0, str(ROOT))
SOURCE = DATA / "natural_vi_104_source.txt"
METRICS = {
    "traffic": {"in": "ifHCInOctets", "out": "ifHCOutOctets"},
    "errors": {"in": "ifInErrors", "out": "ifOutErrors"},
    "discards": {"in": "ifInDiscards", "out": "ifOutDiscards"},
    "oper_status": {"": "ifOperStatus"},
    "admin_status": {"": "ifAdminStatus"},
    "capacity": {"": "ifHighSpeed"},
    "cpu": {"": "hrProcessorLoad"},
    "storage": {"used": "hrStorageUsed", "size": "hrStorageSize"},
}
SYSTEM = "Trích xuất đúng một Intent JSON theo schema được cung cấp. Không tạo PromQL. Với yêu cầu ngoài schema, đặt needs_clarification=true và cung cấp message rõ ràng."


def blank():
    return {"family": "unknown", "direction": "", "operation": "instant", "devices": [], "interfaces": [],
            "window_seconds": 0, "aggregation": "", "group_by": [], "operator": "", "threshold": None,
            "compare_direction": "", "rank": "", "k": 0, "unit": "unknown", "storage_descr": "",
            "resource_index": "", "time_aggregation": "", "combine": "", "storage_field": "used",
            "storage_free": False, "exclude_interfaces": [], "storage_descr_regex": "", "status_join": "",
            "nonzero_groups": False, "needs_clarification": False, "message": ""}


def reject(message):
    value = blank()
    value["needs_clarification"] = True
    value["message"] = message
    return value


def entities(question):
    devices = sorted({"R" + str(int(number)) for number in re.findall(r"\bR\s*(\d+)\b", question, re.I)})
    interfaces = sorted({"eth" + str(int(number)) for number in re.findall(r"\beth\s*(\d+)\b", question, re.I)})
    windows = [(int(float(n) * (3600 if u.lower().startswith("h") or u in {"gio", "giờ"} else 60 if u.lower().startswith("m") or u in {"p", "phut", "phút", "gio", "giờ"} else 1)), u)
               for n, u in re.findall(r"(\d+(?:[.,]\d+)?)\s*(phút|phut|giờ|gio|giây|giay|[psmh])\b", question, re.I)]
    return devices, interfaces, windows


def direct_intent(number, question):
    devices, interfaces, windows = entities(question)
    bad_scope = bool(set(devices) - {"R1", "R2", "R3", "R4"} or set(interfaces) - {"eth0", "eth1", "eth2"})
    if bad_scope or re.search(r"\bH[12]\b", question, re.I):
        return reject("Thiết bị hoặc cổng không thuộc các nhãn SNMP đã quan sát (R1–R4, eth0–eth2).")
    if number in {19, 89, 90, 91, 92, 93, 94, 95, 96, 97, 100, 101, 103, 104}:
        return reject("Metric hoặc thao tác này không có trong schema datasetfnl. Hãy hỏi một trong 12 metric IF-MIB/HOST-RESOURCES-MIB đã quan sát.")
    if number in {99, 102}:
        return reject("Cần nêu rõ metric và định danh thiết bị/cổng có trong schema để tạo truy vấn.")
    if number == 98:
        return reject("Thiết bị/cổng được nêu không tồn tại trong các nhãn đã quan sát.")
    family = ""
    direction = ""
    operation = "instant"
    unit = "unknown"
    if number <= 18:
        family = "traffic"
        direction = "in" if re.search(r"nhận|vào|kéo dữ liệu về|hút về|đổ vào|nuốt vào", question, re.I) else "out"
        operation = "increase" if re.search(r"tổng cộng|tích lũy|cộng dồn|tăng thêm|xả thêm dữ liệu|tổng dữ liệu", question, re.I) else "rate"
        if re.search(r"\b(?:GB|MB)\b|megabyte|gigabyte", question, re.I) and operation == "increase":
            return reject("Compiler chỉ biểu diễn increase lưu lượng bằng byte; yêu cầu đổi sang MB/GB chưa được hỗ trợ.")
        unit = "bytes" if operation == "increase" else "bytes_per_second"
        if re.search(r"Mbps|Mb mỗi giây|megabit", question, re.I): unit = "megabits_per_second"
        elif re.search(r"Kbps|kilobit", question, re.I): unit = "kilobits_per_second"
        elif re.search(r"Gbps|gigabit", question, re.I): unit = "gigabits_per_second"
        elif re.search(r"bps", question, re.I): unit = "bits_per_second"
        elif re.search(r"byte/s|byte mỗi giây", question, re.I): unit = "bytes_per_second"
        if number in {17, 18}:
            return reject("Yêu cầu kết hợp nhiều cổng/chiều không thể biểu diễn chính xác trong một Intent đơn.")
        if number == 16 and not windows:
            windows = [(300, "default 5 phút")]
    elif number in {20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30}:
        family = "errors"
        direction = "in" if re.search(r"nhận|chiều nhận|đầu vào|RX", question, re.I) else "out" if re.search(r"gửi|phát|đầu ra|TX", question, re.I) else ""
        if number in {22, 23, 25, 26, 29, 30} or not direction:
            return reject("Câu hỏi gộp nhiều chiều/cổng hoặc thiếu chiều lỗi đơn nhất để ánh xạ vào Intent.")
        operation = "rate" if number == 27 else "increase" if windows else "instant"
        unit = "errors_per_second" if operation == "rate" else "errors"
    elif 31 <= number <= 40:
        family = "discards"
        direction = "in" if re.search(r"nhận|đầu vào|chiều nhận", question, re.I) else "out" if re.search(r"ra|gửi|chiều ra|chiều đi|gửi đi", question, re.I) else ""
        if number in {37, 39, 40} or not direction:
            return reject("Câu hỏi gộp nhiều thiết bị/cổng hoặc thiếu chiều discard đơn nhất.")
        operation = "rate" if number == 34 else "increase" if re.search(r"tích lũy|tổng số|tổng cộng", question, re.I) else "instant"
        unit = "packets_per_second" if operation == "rate" else "packets"
    elif 41 <= number <= 52:
        if number in {45, 47, 48, 50, 51}:
            return reject("Phép đối chiếu nhiều cổng/trạng thái hoặc đếm trạng thái tổng hợp vượt quá một phép đo đơn được nêu rõ.")
        family = "admin_status" if number in {43, 46, 49} else "oper_status"
        unit = "admin_status" if family == "admin_status" else "enum"
        if number == 44:
            return reject("Yêu cầu liệt kê trạng thái trên nhiều interface cần phép lọc trạng thái tường minh.")
        if number == 52:
            return reject("Thiếu định danh cổng cụ thể; không thể gán một trạng thái đơn cho toàn bộ các cổng.")
    elif 53 <= number <= 59:
        family, unit = "capacity", "megabits_per_second"
        if number in {55, 57, 59}:
            return reject("Yêu cầu tổng hợp/xếp hạng dung lượng nhiều cổng chưa xác định phép nhóm đơn trong Intent.")
        if re.search(r"Gbps|gigabit", question, re.I): unit = "gigabits_per_second"
    elif 60 <= number <= 62:
        if number == 62:
            return reject("Xếp hạng mức utilization nhiều cổng cần grouping rõ ràng mà câu hỏi chưa xác định.")
        family, direction, operation, unit = "traffic", ("out" if number == 60 else "in"), "utilization", "percent"
    elif 63 <= number <= 68:
        family, unit = "cpu", "percent"
        if number == 68:
            return reject("Câu hỏi nêu hai tiêu chí khác nhau (dưới 10% hoặc thấp nhất); hãy chọn một tiêu chí.")
    elif 69 <= number <= 76:
        family = "storage"
        if number in {69, 76}:
            return reject("Schema storage chỉ có allocation units và tỷ lệ used/size; chưa có multiplier đổi sang GB.")
        if number in {70, 73, 74, 75}:
            operation, unit = "ratio", "percent"
        else:
            operation, unit = "instant", "unknown"
        if number == 71:
            return reject("So sánh dung lượng lưu trữ nhiều agent cần phép xếp hạng/grouping rõ ràng.")
        if number == 74:
            return reject("Câu hỏi yêu cầu đồng thời nhiều storage area trên nhiều router mà không nêu phép tổng hợp.")
    elif 77 <= number <= 88:
        if number in {81, 84, 85}:
            return reject("Phép tính/tổng hợp nhiều counter hoặc trạng thái này không được biểu diễn chính xác trong Intent đơn.")
        if number == 83:
            family, unit, operation = "oper_status", "interfaces", "instant"
        elif number == 86:
            family, direction, operation, unit = "errors", "out", "increase", "errors"
        elif number == 82:
            family, direction, operation, unit = "discards", "in", "increase", "packets"
        else:
            family = "traffic"
            direction = "out" if number in {77, 80, 87, 88} else "in"
            operation, unit = "rate", "bytes_per_second"
            if number == 87:
                return reject("So sánh hai chiều có thể biên dịch, nhưng câu chưa xác định đơn vị đầu ra cho tốc độ đối chiếu.")
            if number == 80:
                return reject("Hai interface cụ thể cần hai selector độc lập, không thể nén vào một Intent.")
    else:
        return reject("Không thể ánh xạ câu hỏi vào một metric được hỗ trợ.")

    if len({seconds for seconds, _ in windows}) > 1:
        return reject("Câu hỏi chứa nhiều cửa sổ thời gian khác nhau.")
    window = windows[0][0] if windows else 0
    if operation in {"rate", "increase"} and window == 0:
        return reject("Cần nêu cửa sổ thời gian để tính rate hoặc increase.")
    if window and not 10 <= window <= 3600:
        return reject("Cửa sổ phải nằm trong khoảng 10 giây đến một giờ của capture.")
    intent = blank()
    intent.update(family=family, direction=direction, operation=operation, devices=devices, interfaces=interfaces,
                  window_seconds=window, unit=unit)
    if family == "cpu" and re.search(r"bình quân|trung bình", question): intent["aggregation"] = "avg"
    if family == "storage":
        intent["storage_field"] = "size" if re.search(r"dung lượng được cấp|kích thước|size", question, re.I) else "used"
        if "R1" in devices: intent["storage_descr"] = "Physical memory" if re.search(r"bộ nhớ|memory", question, re.I) else ""
        if "R3" in devices and re.search(r"bộ nhớ|memory", question, re.I): intent["storage_descr"] = "Physical memory"
        if re.search(r"phân vùng|toàn bộ", question): intent["aggregation"] = "avg" if operation == "ratio" else ""
    return intent


def norm(text):
    value = unicodedata.normalize("NFD", text.casefold())
    value = "".join(char for char in value if unicodedata.category(char) != "Mn").replace("đ", "d")
    return " ".join(re.findall(r"[a-z0-9]+", value))


def meaning_group(number):
    if number <= 18: return "traffic"
    if number <= 30: return "errors"
    if number <= 40: return "discards"
    if number <= 52: return "status"
    if number <= 62: return "capacity_utilization"
    if number <= 68: return "cpu"
    if number <= 76: return "storage"
    if number <= 88: return "composed_aggregations"
    return "out_of_scope_ambiguous"


def main():
    source_text = SOURCE.read_text(encoding="utf-8-sig")
    questions = [re.sub(r"^\s*\d+\.\s*", "", line.strip()) for line in source_text.splitlines() if re.match(r"^\s*\d+\.\s+", line)]
    if len(questions) != 104:
        raise SystemExit(f"Expected 104 numbered questions, found {len(questions)}")
    train_path, val_path = DATA / "train.jsonl", DATA / "val.jsonl"
    if not (DATA / "train_v0.jsonl").exists(): shutil.copy2(train_path, DATA / "train_v0.jsonl")
    if not (DATA / "val_v0.jsonl").exists(): shutil.copy2(val_path, DATA / "val_v0.jsonl")
    original_lines = {path: path.read_text(encoding="utf-8-sig").splitlines() for path in (train_path, val_path)}
    prior = [json.loads(line) for lines in original_lines.values() for line in lines if line.strip()]
    source_rows = [json.loads(line) for path in (ROOT / "data/questions").glob("*.jsonl") for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    blind_rows = json.loads((ROOT / "eval/blind_test_pending_review.json").read_text(encoding="utf-8-sig"))
    protected_questions = [row["question"] for row in source_rows] + [row["question"] for row in blind_rows]
    protected_norms = {norm(question) for question in protected_questions}
    protected_norms.update(norm(row["messages"][1]["content"]) for row in prior)
    protected_intents = set()
    for row in source_rows + prior:
        try:
            target = json.loads(row["messages"][2]["content"])
            protected_intents.add(tuple((key, json.dumps(target.get(key), ensure_ascii=False, sort_keys=True)) for key in ("family", "direction", "operation", "devices", "interfaces", "window_seconds", "unit", "storage_field", "storage_descr")))
        except Exception:
            pass

    additions, dropped_leakage, dropped_schema, clarification = [], 0, 0, 0
    groups = defaultdict(list)
    for number, question in enumerate(questions, 1):
        intent = direct_intent(number, question)
        if intent["needs_clarification"]: clarification += 1
        signature = tuple((key, json.dumps(intent.get(key), ensure_ascii=False, sort_keys=True)) for key in ("family", "direction", "operation", "devices", "interfaces", "window_seconds", "unit", "storage_field", "storage_descr"))
        exact_leak = norm(question) in protected_norms
        intent_leak = not intent["needs_clarification"] and signature in protected_intents
        similar_leak = any(SequenceMatcher(None, norm(question), norm(existing)).ratio() >= .90 for existing in protected_questions)
        if exact_leak or intent_leak or similar_leak:
            dropped_leakage += 1
            continue
        row = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question},
                            {"role": "assistant", "content": json.dumps(intent, ensure_ascii=False, separators=(",", ":"))}],
               "group_id": "natural_vi_" + meaning_group(number),
               "split": "", "origin": "natural_vi_out_of_grammar_104"}
        if not intent["needs_clarification"]:
            try:
                from nl2promql.schema import SchemaRegistry
                from nl2promql.validation import validate_query
                from nl2promql_v4.compiler import compile_intent
                from nl2promql_v4.intent import Intent as TypedIntent
                registry = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")
                generated = compile_intent(TypedIntent.from_json(intent), registry)
                issues = validate_query(generated.query, registry)
                if generated.needs_clarification or issues:
                    raise ValueError(issues[0].message if issues else "compiler requested clarification")
            except Exception as exc:
                row["messages"][2]["content"] = json.dumps(reject("Câu hỏi không biên dịch được an toàn theo schema thực tế: " + str(exc)), ensure_ascii=False, separators=(",", ":"))
                clarification += 1
                dropped_schema += 1
        additions.append(row)

    # Keep meaning groups together and choose the group subset nearest 20% validation.
    by_group = defaultdict(list)
    for row in additions: by_group[row["group_id"]].append(row)
    train_add, val_add = [], []
    target_val = round(len(additions) * .2)
    possible = {0: []}
    for group, rows in sorted(by_group.items()):
        for subtotal, selected in list(possible.items()):
            new_total = subtotal + len(rows)
            if new_total < len(additions) and new_total not in possible:
                possible[new_total] = selected + [group]
    val_count = min((count for count in possible if count > 0), key=lambda count: (abs(count - target_val), count))
    val_groups = set(possible[val_count])
    for group, rows in by_group.items():
        bucket = "val" if group in val_groups else "train"
        for row in rows:
            row["split"] = bucket
            (val_add if bucket == "val" else train_add).append(row)
    for path, rows in ((train_path, train_add), (val_path, val_add)):
        content = "\n".join(original_lines[path] + [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]) + "\n"
        path.write_text(content, encoding="utf-8")
    print(json.dumps({"input": len(questions), "original_questions": len(source_rows), "blind_questions": len(blind_rows),
                      "old_train": len(original_lines[train_path]), "old_val": len(original_lines[val_path]),
                      "new_train": len(train_add), "new_val": len(val_add), "leakage_dropped": dropped_leakage,
                      "schema_compile_refusals": dropped_schema, "needs_clarification": clarification,
                      "total_dropped_schema": dropped_schema}, ensure_ascii=False, indent=2))


if __name__ == "__main__": main()
