"""Deterministic, evidence-bound Vietnamese result rendering."""
UNIT_NAMES = {
    "bytes": "byte", "megabits_per_second": "Mbps (dung lượng danh định)",
    "bits_per_second": "bit/giây", "bytes_per_second": "byte/giây", "packets": "gói",
    "errors": "lỗi", "ratio": "tỷ lệ (0–1)", "seconds": "giây", "milliseconds": "mili giây",
    "percent": "%", "interfaces": "interface", "routers": "router", "enum": "mã trạng thái",
    "cpu_seconds": "giây CPU", "cpu_cores": "lõi CPU", "packets_per_second": "gói/giây",
    "errors_per_second": "lỗi/giây", "unix_seconds": "Unix timestamp", "count": "đơn vị đếm", "boolean": "giá trị 0/1", "info": "metadata",
    "admin_status": "(quản trị)", "unknown": "(đơn vị gốc chưa quy đổi)"
}
STATUS = {"1": "up", "2": "down", "3": "testing", "4": "unknown", "5": "dormant", "6": "notPresent", "7": "lowerLayerDown"}
ADMIN_STATUS = {"1": "enabled", "2": "disabled", "3": "testing"}


def render(data, unit, eval_time, warnings=()):
    result_type, rows = data.get("resultType"), data.get("result")
    if result_type == "vector":
        if not rows:
            message = "Không có chuỗi metric khớp truy vấn tại thời điểm đã chọn. Kết quả rỗng được giữ nguyên; cần diễn giải theo điều kiện của câu hỏi."
        else:
            items = []
            for row in rows[:100]:
                labels = {k: v for k, v in row.get("metric", {}).items() if k != "__name__"}
                value = row.get("value", [None, ""])[1]
                if unit == "enum":
                    value = STATUS.get(str(value), str(value))
                elif unit == "admin_status":
                    value = ADMIN_STATUS.get(str(value), str(value))
                tags = ", ".join("%s=%s" % (key, val) for key, val in sorted(labels.items())) or "không có nhãn"
                suffix = UNIT_NAMES.get(unit, unit)
                items.append("• %s: %s %s" % (tags, value, suffix))
            message = "\n".join(items)
            if len(rows) > 100:
                message += "\nChỉ hiển thị 100 trong %d chuỗi." % len(rows)
    elif result_type in {"scalar", "string"}:
        value = rows[1] if isinstance(rows, list) and len(rows) > 1 else ""
        message = "%s %s" % (STATUS.get(str(value), value) if unit == "enum"
                               else ADMIN_STATUS.get(str(value), str(value)) if unit == "admin_status" else value,
                               UNIT_NAMES.get(unit, unit))
    else:
        message = "Prometheus trả kiểu dữ liệu chưa được hỗ trợ để trình bày."
    return {"message": message, "eval_time": eval_time, "warnings": list(warnings)}
