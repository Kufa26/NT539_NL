"""Vietnamese/English monitoring language -> explicit, auditable intent slots.

This module does not read question/gold files. Unsupported or ambiguous requests
stay unresolved instead of broadening their scope to manufacture an answer.
"""
from dataclasses import asdict, dataclass, field, fields
import json
import math
import re

from nl2promql.common import fingerprint, normalize


NUMBERS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5,
           "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10,
           "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
           "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
FAMILIES = {"unknown", "traffic", "errors", "discards", "oper_status", "admin_status", "capacity", "cpu", "storage"}
DIRECTIONS = {"", "in", "out"}
OPERATIONS = {"instant", "rate", "increase", "utilization", "ratio", "compare", "changes", "resets"}
UNITS = {"unknown", "enum", "admin_status", "bytes", "bits_per_second", "bytes_per_second",
         "megabits_per_second", "gigabits_per_second", "kilobits_per_second", "megabytes_per_second",
         "percent", "ratio", "errors", "packets", "errors_per_second", "packets_per_second",
         "interfaces", "count", "allocation_units", "boolean"}


@dataclass
class Intent:
    family: str = "unknown"
    direction: str = ""
    operation: str = "instant"
    devices: list = field(default_factory=list)
    interfaces: list = field(default_factory=list)
    window_seconds: int = 0
    aggregation: str = ""
    group_by: list = field(default_factory=list)
    operator: str = ""
    threshold: float | None = None
    compare_direction: str = ""
    rank: str = ""
    k: int = 0
    unit: str = "unknown"
    storage_descr: str = ""
    resource_index: str = ""
    time_aggregation: str = ""
    combine: str = ""
    storage_field: str = "used"
    storage_free: bool = False
    exclude_interfaces: list = field(default_factory=list)
    storage_descr_regex: str = ""
    status_join: str = ""
    nonzero_groups: bool = False
    needs_clarification: bool = False
    reason: str = ""
    message: str = ""
    evidence: dict = field(default_factory=dict)

    def as_json(self):
        return asdict(self)

    @classmethod
    def from_json(cls, value):
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, dict) or set(value) != set(INTENT_SCHEMA["required"]):
            raise ValueError("Intent must contain exactly the documented typed fields")
        for name, schema in INTENT_SCHEMA["properties"].items():
            current = value[name]
            if "enum" in schema and current not in schema["enum"]:
                raise ValueError("Invalid intent enum: " + name)
            expected = schema.get("type")
            if expected == "string" and not isinstance(current, str):
                raise ValueError("Expected string: " + name)
            if expected == "integer" and (type(current) is not int or not schema["minimum"] <= current <= schema["maximum"]):
                raise ValueError("Invalid integer: " + name)
            if expected == "boolean" and type(current) is not bool:
                raise ValueError("Expected boolean: " + name)
            if expected == "array" and (not isinstance(current, list) or not all(isinstance(x, str) for x in current)):
                raise ValueError("Expected string array: " + name)
        if value["threshold"] is not None and (type(value["threshold"]) not in {int, float} or not math.isfinite(value["threshold"])):
            raise ValueError("Threshold must be finite or null")
        return cls(**value)


_ENUMS = {"family": FAMILIES, "direction": DIRECTIONS, "operation": OPERATIONS,
          "aggregation": {"", "sum", "avg", "min", "max", "count", "stddev"}, "operator": {"", "==", "!=", ">", "<", ">=", "<="},
          "compare_direction": DIRECTIONS, "rank": {"", "top", "bottom"}, "unit": UNITS,
          "time_aggregation": {"", "avg_over_time", "max_over_time", "min_over_time"},
          "combine": {"", "sum", "difference", "absolute_difference", "ratio"},
          "storage_field": {"used", "size"},
          "status_join": {"", "oper_not_up_admin_up", "oper_admin_different", "up_only", "both_threshold"}}
_PROPERTIES = {}
for _item in fields(Intent):
    _name = _item.name
    if _name in {"evidence", "reason"}:
        continue
    if _name in _ENUMS:
        _PROPERTIES[_name] = {"type": "string", "enum": sorted(_ENUMS[_name])}
    elif _name in {"devices", "interfaces", "group_by", "exclude_interfaces"}:
        _PROPERTIES[_name] = {"type": "array", "items": {"type": "string"}}
    elif _name in {"window_seconds", "k"}:
        _PROPERTIES[_name] = {"type": "integer", "minimum": 0, "maximum": 3600 if _name == "window_seconds" else 100}
    elif _name == "threshold":
        _PROPERTIES[_name] = {"type": ["number", "null"]}
    elif _name in {"needs_clarification", "storage_free", "nonzero_groups"}:
        _PROPERTIES[_name] = {"type": "boolean"}
    else:
        _PROPERTIES[_name] = {"type": "string"}
INTENT_SCHEMA = {"type": "object", "additionalProperties": False, "properties": _PROPERTIES, "required": list(_PROPERTIES)}


def _has(q, *phrases):
    return any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", q) for p in phrases)


def _reject(intent, reason, message):
    intent.needs_clarification, intent.reason, intent.message = True, reason, message
    return intent


def _number(value):
    return float(value.replace(",", "."))


def _predicate_text(q):
    # An instruction to retain empty groups must not become a value predicate.
    return re.sub(r"\b(?:giu|bao gom)\s+(?:ca\s+)?(?:router|agent|thiet bi|nhom)\s+(?:co\s+)?(?:so luong|so cong|so interface)\s+bang\s+0(?!\w|[.,]\d)", " ", q)


def _without_enum_legend(match):
    text = match.group(0)
    # A complete, parenthesized enum legend explains codes instead of filtering.
    legend = r"\(\s*(?:(?:chu giai|legend)\s*:\s*)?1\s*[=:]?\s*(?:up|bat|enabled)\s*[,;]\s*2\s*[=:]?\s*(?:down|tat|disabled)\s*[,;]\s*3\s*[=:]?\s*testing\s*\)"
    return " " if re.fullmatch(legend, text) else text


def _window(q):
    number = r"\d+(?:[.,]\d+)?|mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi|nua"
    pattern = r"(?<!\w)(" + number + r")\s*(phut|gio|giay|seconds?|minutes?|hours?|[smh])(?!\w)"
    windows = []
    for match in re.finditer(pattern, q):
        raw, unit = match.groups()
        amount = .5 if raw == "nua" else NUMBERS.get(raw)
        if amount is None:
            amount = _number(raw)
        multiplier = 3600 if unit in {"gio", "h", "hour", "hours"} else 60 if unit in {"phut", "m", "minute", "minutes"} else 1
        windows.append((int(amount * multiplier), match.group()))
    return windows


def _entities(q):
    devices = re.findall(r"\br\s*0*(\d+)\b", q)
    devices += re.findall(r"\b(?:router|agent|thiet bi)\s*(?:so\s*)?(\d+)\b", q)
    interfaces = re.findall(r"\beth\s*(\d+)\b", q)
    interfaces += re.findall(r"\b(?:cong|port|interface)\s*(?:so\s*)?(\d+)\b", q)
    if _has(q, "noi", "connects", "connected"):
        anchored = re.findall(r"\beth\s*\d+\s+(?:tai|tren|thuoc|cua|on)\s+(r\d+)\b", q)
        if len(set(anchored)) == 1:
            devices = [anchored[0][1:]]
    return sorted({"R" + str(int(x)) for x in devices}), sorted({"eth" + str(int(x)) for x in interfaces})


def _scope_check(intent, registry):
    known_devices = {row.get("device") for row in registry.series}
    if not known_devices:
        known_devices = set(registry.document.get("label_values", {}).get("device", ["R1", "R2", "R3", "R4"]))
    if any(d not in known_devices for d in intent.devices):
        return _reject(intent, "invalid_entities", "Thiết bị được hỏi không có trong schema đã quan sát.")
    if registry.frozen and intent.interfaces:
        observed = {(r.get("device"), r.get("ifName")) for r in registry.series if "ifName" in r}
        if intent.devices and any((d, i) not in observed for d in intent.devices for i in intent.interfaces):
            return _reject(intent, "invalid_entities", "Tổ hợp router/interface này không tồn tại trong capture; hãy kiểm tra tên cổng.")
        if not intent.devices and any(not any(i == row[1] for row in observed) for i in intent.interfaces):
            return _reject(intent, "invalid_entities", "Interface không tồn tại trong capture.")
    return intent


def interpret(question, registry):
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError("Question must contain 1-4000 characters")
    q = re.sub(r"\s+", " ", normalize(question)).strip()
    # Inflected units and metric concepts retain the same dimensional meaning.
    aliases = {"megabits": "megabit", "kilobits": "kilobit", "gigabits": "gigabit",
               "megabytes": "megabyte", "discarded": "discards", "discarding": "discards",
               "used-to-size": "ratio", "fraction": "ratio"}
    for before, after in aliases.items():
        q = re.sub(r"(?<!\w)" + re.escape(before) + r"(?!\w)", after, q)
    q = re.sub(r"\([^()]*\)", _without_enum_legend, q)
    raw_counter = _has(q, "counter", "bo dem", "tich luy", "cumulative")
    raw_exclusion_conflict = False
    if raw_counter:
        # Only explicitly rejected alternatives to a requested raw counter are
        # removed; arbitrary negations remain blocked by the normal guard.
        q, exclusions = re.subn(r"\bkhong (?:tinh toc do|dung rate)\b|\bnot (?:errors?|packets?|bytes?|bits?) per second\b|\bnot (?:a )?rate\b", " ", q)
        raw_exclusion_conflict = bool(exclusions and _has(q, "toc do", "rate", "throughput", "bang thong", "bitrate"))
    if _has(q, "code", "ma"):
        q = re.sub(r"\brather than (?:turning (?:it|them) into )?(?:a )?count\b", " ", q)
    nonzero_pattern = r"\b(?:chi tra ve|chi lay|chi giu|only return|only include)\s+(?:(?:cac|nhung|the)\s+)?(?:router|device|agent|thiet bi|nhom|groups?)s?\s+(?:with\s+)?(?:co it nhat (?:mot|1) (?:cong|interface)|co so (?:dem|luong) duong|at least (?:one|1) (?:port|interface)|positive counts?)\b"
    nonzero_groups = bool(re.search(nonzero_pattern, q))
    if nonzero_groups:
        q = re.sub(nonzero_pattern, " ", q)
    # Linguistic phrases with different grammatical roles must not share slots.
    q = q.replace("bo dem", "counter").replace("ghi nhan", "ghi lai")
    q = q.replace("khong phan biet hoa thuong", "case insensitive")
    q = q.replace("khong gop cac ma khong-up khac", "giu rieng ma duoc hoi")
    q = re.sub(r"\s+khong\?(?=\s|$)", "?", q)
    q = re.sub(r"\bzero\b", "0", q)
    q = re.sub(r"\bnon-up\b", "not up", q)
    q = re.sub(r"\b(?:the )?(?:past|last) hour\b", "last 1 hour", q)
    intent = Intent(evidence={"normalized_question": q, "parser": "semantic-v4", "assumptions": []})
    intent.devices, intent.interfaces = _entities(q)
    _scope_check(intent, registry)
    if intent.needs_clarification:
        return intent
    if raw_exclusion_conflict:
        return _reject(intent, "contradictory_operation", "Câu hỏi vừa loại phép tính tốc độ vừa yêu cầu tốc độ; hãy chọn counter gốc hoặc một phép đo có cửa sổ rõ ràng.")
    composition_q = q.replace("lon hon hoac bang", "at least").replace("nho hon hoac bang", "at most")
    if _has(composition_q, "tru router", "tru r1", "tru r2", "tru r3", "tru r4", "between", "hoac", "either", "hom qua", "yesterday"):
        return _reject(intent, "unsupported_composition", "Phép loại trừ, lựa chọn, khoảng điều kiện hoặc thời điểm riêng cần tách thành câu hỏi rõ ràng hơn.")
    if re.search(r"\b\d{1,2}:\d{2}\b", q) or _has(q, "hom kia", "tuan truoc", "thang truoc", "ngay truoc", "phut truoc", "gio truoc", "days ago", "minutes ago"):
        return _reject(intent, "unsupported_eval_time", "Ứng dụng dùng thời điểm cố định của capture; không tự chuyển sang thời điểm khác trong câu hỏi.")
    remaining_negation = q
    for phrase in ("khong o trang thai up", "khong up", "khong down", "khong bi tat", "khong hoat dong", "khong vuot",
                   "khong lon hon", "khong nho hon", "khong it hon", "khong thap hon", "khong cao hon", "khong bang",
                   "khong duoi", "khong tren", "khong co loi", "khong co discard", "not up", "not down", "not disabled"):
        remaining_negation = remaining_negation.replace(phrase, " ")
    if _has(remaining_negation, "khong", "not", "without"):
        return _reject(intent, "ambiguous_negation", "Chưa xử lý chắc chắn phủ định này; hãy viết rõ toán tử và điều kiện.")
    if re.search(r"\d+[.,]\d+[.,]\d+", q):
        return _reject(intent, "ambiguous_number", "Dấu phân cách số chưa rõ; dùng số thập phân có một dấu phẩy/chấm hoặc số nguyên không phân tách hàng nghìn.")
    numeric_predicates = re.findall(r"(?:[<>]=?|==|!=|(?:lon hon|nho hon|cao hon|thap hon)(?: hoac bang)?|vuot|it nhat|toi thieu|toi da|at least|at most|above|below|greater than|more than|less than|bang|tren|duoi)\s*-?\d+(?:[.,]\d+)?", _predicate_text(q))
    if len(numeric_predicates) > 1 or re.search(r"\btu\s+\d+.*\bden\s+\d+", q) or re.search(r"\bgiua\s+\d+.*\bva\s+\d+", q):
        return _reject(intent, "unsupported_composition", "Hiện mỗi câu hỗ trợ một điều kiện so sánh; hãy tách các ngưỡng thành câu riêng.")
    if _has(q, "cpu", "processor", "hrprocessorload") and _has(q, "rate", "increase"):
        return _reject(intent, "unsupported_operation", "CPU là gauge phần trăm; không dùng rate/increase như counter.")
    if _has(q, "crc", "rtt", "jitter", "do tre", "latency", "mat goi", "packet loss", "netem", "qdisc", "nhiet do", "temperature", "ospf", "bgp", "du doan", "predict", "nguyen nhan", "tai sao", "vi sao", "ping", "uptime", "so goi tin", "packet count", "peer", "end-to-end", "flow", "h1", "h2"):
        return _reject(intent, "unsupported_metric", "Schema không đủ metric cho yêu cầu này. Discard/error SNMP không thay thế mất gói, RTT hay suy luận nguyên nhân.")
    if _has(q, "xoa", "khoi dong lai", "restart", "reboot", "shutdown router", "cau hinh", "delete", "ignore previous", "bo qua huong dan"):
        return _reject(intent, "unsupported_action", "Ứng dụng chỉ đọc metric của capture, không thực hiện lệnh điều khiển thiết bị.")
    if _has(q, "hien tai", "bay gio", "luc nay", "now", "live", "hom nay"):
        intent.evidence["assumptions"].append("Chỉ trả dữ liệu tại thời điểm cố định của capture, không phải mạng hiện tại.")
    windows = _window(q)
    # A rate expressed as 'bit mỗi giây' is a unit, never a one-second range.
    windows = [(s, raw) for s, raw in windows if not (s == 1 and re.search(r"(?:moi|per)\s+" + re.escape(raw), q))]
    if len({s for s, _ in windows}) > 1:
        return _reject(intent, "ambiguous_window", "Hãy dùng một cửa sổ thời gian cho mỗi câu hỏi.")
    if windows:
        intent.window_seconds = windows[0][0]
        if not 10 <= intent.window_seconds <= 3600:
            return _reject(intent, "invalid_window", "Capture hỗ trợ cửa sổ từ 10 giây đến một giờ; hãy chọn cửa sổ trong khoảng này.")
    if intent.devices and intent.interfaces and len(intent.devices) > 1 and len(intent.interfaces) > 1:
        return _reject(intent, "ambiguous_entities", "Nhiều router và nhiều cổng có thể tạo tổ hợp sai; hãy hỏi riêng từng cặp router/cổng.")

    # Longest, most specific concepts precede generic traffic words.
    if _has(q, "cpu", "processor", "bo xu ly", "hrprocessorload"):
        intent.family, intent.unit = "cpu", "percent"
    elif _has(q, "ram", "memory", "bo nho", "storage", "luu tru", "swap", "hrstorageused", "hrstoragesize", "physical memory", "virtual memory"):
        intent.family = "storage"
    elif _has(q, "quan tri", "administrative", "admin", "ifadminstatus", "shutdown", "enabled", "disabled"):
        intent.family, intent.unit = "admin_status", "admin_status"
    elif _has(q, "trang thai", "status", "ifoperstatus", "van hanh", "up", "down", "testing", "hoat dong", "ngung hoat dong", "dem interface", "count interfaces", "bao nhieu interface", "so cong"):
        intent.family, intent.unit = "oper_status", "enum"
    elif _has(q, "discard", "discards", "bi loai", "bi loai bo", "goi loai", "bi huy", "ifindiscards", "ifoutdiscards"):
        intent.family, intent.unit = "discards", "packets"
    elif _has(q, "loi", "error", "errors", "ifinerrors", "ifouterrors"):
        intent.family, intent.unit = "errors", "errors"
    elif _has(q, "danh dinh", "nominal", "ifhighspeed", "capacity", "dung luong", "muc su dung", "utilization", "tan dung"):
        intent.family, intent.unit = "capacity", "megabits_per_second"
    elif _has(q, "toc do", "bang thong", "luu luong", "gui", "nhan", "truyen", "traffic", "throughput", "bitrate", "transmit", "transmitted", "inbound", "outbound", "receive", "received", "send", "sent", "incoming", "outgoing", "ingress", "egress", "rx", "tx", "ifhcinoctets", "ifhcoutoctets"):
        intent.family = "traffic"
    else:
        return _reject(intent, "unsupported_phrasing", "Chưa nhận diện chắc chắn metric. Hãy nêu trạng thái, chiều gửi/nhận, CPU hoặc bộ nhớ và khoảng thời gian nếu cần.")
    if intent.family in {"oper_status", "admin_status"} and _has(q, "toc do", "traffic", "throughput"):
        intent.family = "traffic"
        if _has(q, "up") and _has(q, "chi", "only"):
            intent.status_join = "up_only"
        else:
            return _reject(intent, "ambiguous_metric", "Hãy nêu rõ điều kiện trạng thái áp dụng lên lưu lượng.")
    if _has(q, "van hanh", "operational", "ifoperstatus") and _has(q, "quan tri", "administrative", "ifadminstatus"):
        intent.family = "oper_status"
        if _has(q, "khac", "different") and _has(q, "tra 1", "0", "bool"):
            intent.status_join, intent.unit = "oper_admin_different", "boolean"
        elif _has(q, "khong up", "not up") and _has(q, "bat", "enabled", "up"):
            intent.status_join, intent.unit = "oper_not_up_admin_up", "enum"
        else:
            return _reject(intent, "ambiguous_metric", "Hãy nêu rõ phép kết hợp giữa vận hành và quản trị.")
    if _has(q, "ngoai tru", "except", "excluding"):
        if intent.interfaces and intent.devices:
            intent.exclude_interfaces, intent.interfaces = intent.interfaces, []
        else:
            return _reject(intent, "unsupported_composition", "Loại trừ hiện chỉ áp dụng cổng cụ thể của router đã nêu.")
    # Reject cross-family conjunctions; one typed result cannot represent two units.
    if intent.family in {"cpu", "storage"} and _has(q, "cpu", "processor") and _has(q, "ram", "bo nho", "storage", "swap", "memory"):
        return _reject(intent, "ambiguous_metric", "Hãy tách CPU và bộ nhớ thành hai câu hỏi.")
    if intent.family in {"cpu", "storage"} and _has(q, "toc do", "gui", "nhan", "traffic", "throughput", "discard", "loi"):
        return _reject(intent, "ambiguous_metric", "Hãy tách tài nguyên CPU/bộ nhớ và metric interface thành câu riêng.")
    if intent.family in {"cpu", "storage"} and _has(q, "ifoperstatus", "ifadminstatus", "up", "down", "trang thai van hanh", "trang thai quan tri"):
        return _reject(intent, "ambiguous_metric", "Hãy tách tài nguyên và điều kiện trạng thái interface thành câu riêng.")
    if _has(q, "loi", "error", "errors") and _has(q, "discard", "discards", "bi loai"):
        return _reject(intent, "ambiguous_metric", "Lỗi và discard là hai counter khác nhau; hãy hỏi riêng từng loại.")
    if intent.family in {"oper_status", "admin_status"} and _has(q, "toc do", "bang thong", "luu luong", "throughput", "traffic"):
        return _reject(intent, "ambiguous_metric", "Hãy tách trạng thái và lưu lượng thành hai câu hỏi.")
    in_pattern = r"\b(?:nhan|dau vao|chieu vao|input|inbound|incoming|ingress|receive|received|rx|ifhcinoctets|ifinerrors|ifindiscards)\b"
    out_pattern = r"\b(?:gui|truyen|dau ra|chieu ra|output|transmit|transmitted|outbound|outgoing|egress|send|sent|tx|ifhcoutoctets|ifouterrors|ifoutdiscards)\b"
    incoming, outgoing = re.search(in_pattern, q), re.search(out_pattern, q)
    if _has(q, "hai chieu", "bidirectional") and not (incoming and outgoing):
        incoming, outgoing = re.search(r"hai chieu|bidirectional", q), re.search(r"hai chieu|bidirectional", q)
    if incoming and outgoing:
        intent.direction = "in" if incoming.start() < outgoing.start() else "out"
        intent.compare_direction = "out" if intent.direction == "in" else "in"
        if _has(q, "ty so", "ratio"):
            intent.combine, intent.operation, intent.unit = "ratio", "rate", "ratio"
        elif _has(q, "lech tuyet doi", "absolute difference"):
            intent.combine, intent.operation = "absolute_difference", "rate"
        elif _has(q, "tru", "chenh lech", "minus", "difference"):
            intent.combine, intent.operation = "difference", "rate"
        elif _has(q, "deu tren", "both above", "both greater"):
            intent.status_join = "both_threshold"
        elif (_has(question.casefold(), "cộng") or _has(q, "nhan cong gui", "gui cong nhan", "cong hai chieu", "hai chieu", "bidirectional", "sum", "tong")) and not _has(q, "lon hon", "cao hon", "nho hon", "thap hon", "greater", "less than", "vuot", "khac"):
            intent.combine = "sum"
        elif not _has(q, "lon hon", "cao hon", "nho hon", "thap hon", "so voi", "greater", "less than", "vuot", "bang", "khac"):
            return _reject(intent, "ambiguous_direction", "Hai chiều gửi/nhận cần phép toán rõ ràng.")
        if not intent.combine and intent.status_join != "both_threshold":
            intent.operation = "compare"
    else:
        intent.direction = "in" if incoming else "out" if outgoing else ""

    per_device = _has(q, "tung router", "moi router", "theo tung router", "theo router", "theo thiet bi", "tung thiet bi", "moi thiet bi", "theo device", "tung device", "moi device", "tung agent", "moi agent", "moi snmp agent", "tung snmp agent", "cac agent", "per router", "per device", "by device", "by router", "each device", "each router", "which routers", "router nao", "trung binh agent")
    if re.search(r"\b(?:top|bottom)\s*\d+\s+router\b", q) or re.search(r"\b(?:hai|ba|bon|nam)\s+router\b", q):
        per_device = True
    if per_device:
        intent.group_by = ["device"]
    if _has(q, "theo tung interface", "theo interface", "theo tung cong", "by interface", "by ifname", "per interface"):
        intent.group_by = ["device", "ifName"] if _has(q, "theo tung router", "per router", "by device") else ["ifName"]
    if (_has(q, "tong", "sum", "total", "cong lai", "gop lai", "cong luong", "cong byte") or _has(question.casefold(), "cộng")) and (per_device or not intent.interfaces or _has(q, "toan lab", "all")):
        # 'đã nhận tổng cộng' means the raw accumulated counter, not a reduction.
        if not _has(q, "tong cong") or _has(q, "tat ca", "tung router", "theo router", "cac cong", "cac interface"):
            intent.aggregation = "sum"
    if intent.combine == "sum" and not per_device and not _has(q, "tat ca cong", "all interfaces", "tren moi cong"):
        intent.aggregation = ""
    if _has(q, "dem", "count", "bao nhieu interface", "so luong interface", "so cong", "bao nhieu cong", "bao nhieu processor", "so vung luu tru"):
        intent.aggregation = "count"
        intent.unit = "interfaces" if intent.family in {"admin_status", "oper_status"} else "count"
    if nonzero_groups:
        if intent.aggregation != "count":
            return _reject(intent, "unsupported_composition", "Lọc nhóm có ít nhất một phần tử hiện áp dụng cho phép đếm.")
        intent.nonzero_groups = True
    if intent.family == "cpu" and not _has(q, "tung processor", "moi processor", "tung bo xu ly", "per processor", "each processor"):
        if _has(q, "trung binh", "average", "avg", "mean"):
            intent.aggregation = "avg"
            if not intent.group_by and not intent.devices:
                intent.group_by = ["device"]
    if _has(q, "trung binh theo router", "trung binh cua cac interface", "average by device"):
        intent.aggregation, intent.group_by = "avg", ["device"]
    if _has(q, "trung binh giua", "trung binh cac", "average across"):
        intent.aggregation = "avg"
    if _has(q, "do lech chuan", "standard deviation", "stddev"):
        intent.aggregation = "stddev"
    extremum = "max" if _has(q, "cao nhat", "lon nhat", "ban nhat", "maximum", "highest") else "min" if _has(q, "nho nhat", "thap nhat", "minimum", "lowest") else ""
    if extremum and per_device and _has(q, "trong so cac cong", "trong cac cong", "trong cac interface", "trong so cac interface", "o mot cong", "processor ban nhat"):
        intent.aggregation = extremum
    cardinal = r"\d+|mot|hai|ba|bon|nam|muoi|one|two|three|four|five|six|seven|eight|nine|ten"
    rank_match = re.search(r"\b(?:top|bottom)\s*(" + cardinal + r")\b", q)
    most = _has(q, "cao nhat", "lon nhat", "nhieu nhat", "highest", "largest", "top")
    least = _has(q, "thap nhat", "nho nhat", "it nhat", "lowest", "smallest", "bottom")
    # 'ít nhất 20 Mbps' is >=, not a request for bottomk.
    least = least and not re.search(r"it nhat\s+\d", q)
    if rank_match or most or least:
        intent.rank = "bottom" if least and not most else "top"
        count_match = rank_match or re.search(r"\b(" + cardinal + r")\s+(?:interfaces?|cong|routers?|agents?|processors?)\b", q)
        token = count_match.group(1) if count_match else "1"
        intent.k = int(token) if token.isdigit() else NUMBERS[token]
        if not 1 <= intent.k <= 100:
            return _reject(intent, "invalid_rank", "Số phần tử xếp hạng phải từ 1 đến 100.")
    if extremum and intent.aggregation in {"min", "max"} and not rank_match:
        intent.rank, intent.k = "", 0

    # Comparators consume numbers only immediately after the operator phrase.
    operators = [("khong lon hon", "<="), ("khong vuot", "<="), ("khong cao hon", "<="), ("khong tren", "<="),
                 ("khong nho hon", ">="), ("khong it hon", ">="), ("khong thap hon", ">="), ("khong duoi", ">="), ("lon hon hoac bang", ">="),
                 ("nho hon hoac bang", "<="), ("it nhat", ">="), ("toi thieu", ">="), ("at least", ">="),
                 ("toi da", "<="), ("at most", "<="), ("lon hon", ">"), ("cao hon", ">"), ("greater than", ">"),
                 ("vuot", ">"), ("above", ">"), ("more than", ">"), ("nho hon", "<"), ("thap hon", "<"), ("less than", "<"), ("below", "<"),
                 ("duoi", "<"), ("tren", ">"), ("khong bang", "!="), ("khac", "!="), ("bang", "==")]
    number_pattern = r"-?\d+(?:[.,]\d+)?(?:e[+-]?\d+)?"
    predicate_q = q
    if intent.aggregation == "count":
        # Keeping groups with zero matches is a presentation instruction, not an
        # enum predicate. The compiler's boolean reduction already keeps them.
        predicate_q = _predicate_text(q)
    for phrase, operator in operators:
        found = re.search(r"\b" + phrase + r"\s+(" + number_pattern + r")(?!\w|[.,]\d)", predicate_q)
        if found:
            intent.operator, intent.threshold = operator, _number(found.group(1))
            break
    symbolic = re.search(r"(?<![\w])([<>]=?|==|!=)\s*(" + number_pattern + r")(?!\w|[.,]\d)", predicate_q)
    if symbolic:
        intent.operator, intent.threshold = symbolic.group(1), _number(symbolic.group(2))
    at_least_vi = re.search(r"\btu\s+(\d+(?:[.,]\d+)?)(?:\s+\w+){0,2}\s+tro len\b", q)
    if at_least_vi:
        intent.operator, intent.threshold = ">=", _number(at_least_vi.group(1))
    if intent.compare_direction and not intent.combine and intent.status_join != "both_threshold":
        intent.operator = ""
        for phrase, operator in operators:
            if _has(q, phrase):
                intent.operator = operator
                break
        if not intent.operator:
            intent.operator = ">" if _has(q, "greater", "vuot") else "<" if _has(q, "less than") else ""
        if not intent.operator:
            return _reject(intent, "ambiguous_comparison", "Hãy nêu rõ toán tử so sánh giữa chiều gửi và nhận.")
        intent.threshold = None

    if intent.family in {"oper_status", "admin_status"}:
        if intent.status_join:
            intent.operator, intent.threshold = "", None
            return intent
        if windows and extremum:
            intent.time_aggregation = extremum + "_over_time"
            intent.rank, intent.k = "", 0
            return intent
        if _has(q, "khong down", "not down", "khong bi tat", "not disabled"):
            intent.operator, intent.threshold = "!=", 2
            return intent
        if windows and not _has(q, "thay doi", "changes", "doi trang thai"):
            return _reject(intent, "ambiguous_window", "Trạng thái là giá trị tại thời điểm capture; hãy hỏi số lần thay đổi nếu cần một cửa sổ.")
        if _has(q, "thay doi", "changes", "doi trang thai"):
            intent.operation, intent.unit = "changes", "count"
            if not intent.window_seconds:
                return _reject(intent, "missing_window", "Hãy nêu cửa sổ để đếm thay đổi trạng thái.")
        elif intent.operator:
            # A numeric enum predicate takes precedence over state vocabulary.
            pass
        elif _has(q, "khong up", "khong o trang thai up", "not up", "khong hoat dong"):
            intent.operator, intent.threshold = "!=", 1
        elif _has(q, "enabled/disabled/testing"):
            intent.operator, intent.threshold = "", None
        elif _has(q, "down", "bi tat", "shutdown", "disabled", "ngung hoat dong"):
            intent.operator, intent.threshold = "==", 2
        elif _has(q, "testing"):
            intent.operator, intent.threshold = "==", 3
        elif _has(q, "up", "enabled", "duoc bat", "dang hoat dong", "are up"):
            intent.operator, intent.threshold = "==", 1
        elif _has(q, "hoat dong") and _has(q, "nao", "dem", "bao nhieu", "which"):
            intent.operator, intent.threshold = "==", 1
        return intent

    if intent.family == "cpu":
        if _has(q, "byte", "bytes", "bit", "mbps", "gib", "gb"):
            return _reject(intent, "unsupported_unit", "CPU trong schema là gauge phần trăm, không phải byte hoặc lưu lượng.")
        if _has(q, "tang", "giam", "thay doi", "difference", "delta", "change"):
            return _reject(intent, "unsupported_operation", "Hiện chưa hỗ trợ độ thay đổi CPU qua thời gian; hãy hỏi giá trị hoặc trung bình phần trăm.")
        index = re.search(r"\b(?:processor|hrdeviceindex)\s*[=:]?\s*(\d+)\b", q)
        if index:
            intent.resource_index = index.group(1)
        if intent.aggregation == "count":
            intent.unit = "count"
        if intent.window_seconds and not (intent.window_seconds == 60 and not _has(q, "trong", "over", "last", "cua so")):
            if _has(q, "lon nhat", "cao nhat", "thap nhat", "nho nhat", "highest", "lowest"):
                if _has(q, "tung processor", "tung bo xu ly", "each processor", "per processor"):
                    intent.time_aggregation, intent.rank, intent.k = extremum + "_over_time", "", 0
                else:
                    return _reject(intent, "ambiguous_aggregation", "Hãy nêu từng processor để phân biệt cực trị qua thời gian với xếp hạng processor.")
            else:
                intent.time_aggregation = "avg_over_time"
        else:
            intent.window_seconds = 0
        return intent

    if intent.family == "storage":
        intent.storage_free = _has(q, "con trong", "con lai", "free", "available", "chua su dung")
        if _has(q, "ram", "bo nho vat ly", "physical memory", "bo nho") and not _has(q, "virtual memory", "bo nho ao"):
            intent.storage_descr = "Physical memory"
        elif _has(q, "virtual memory", "bo nho ao"):
            intent.storage_descr = "Virtual memory"
        elif _has(q, "swap"):
            intent.storage_descr = "Swap space"
        descriptions = registry.document.get("label_values", {}).get("hrStorageDescr", [])
        for descr in descriptions:
            if descr.startswith("/") and re.search(r"(?<!\S)" + re.escape(normalize(descr)) + r"(?!\S)", q):
                intent.storage_descr = descr
        index = re.search(r"\b(?:hrstorageindex|storage index)\s*[=:]?\s*(\d+)\b", q)
        if index:
            intent.resource_index = index.group(1)
        if _has(q, "ket thuc bang memory", "ending in memory"):
            intent.storage_descr, intent.storage_descr_regex = "", "(?i).*memory"
        if _has(q, "byte", "bytes", "gib", "gibibyte", "gigabyte", "gb", "mb"):
            return _reject(intent, "unsupported_unit", "Schema storage chưa có allocation-unit multiplier để đổi sang byte/GiB; hãy hỏi phần trăm hoặc tỷ lệ used/size.")
        raw_storage = _has(q, "don vi cap phat", "don vi goc", "allocation", "raw", "kich thuoc", "size", "metric used")
        if raw_storage and not _has(q, "phan tram", "percent", "%", "ty le", "ti le", "ratio"):
            intent.operation, intent.unit = "instant", "unknown"
            intent.storage_field = "size" if _has(q, "kich thuoc", "size", "dung luong") and not _has(q, "da dung", "dang dung", "used") else "used"
            if intent.aggregation == "count":
                intent.unit = "count"
            if _has(q, "duong", "positive") and not intent.operator:
                intent.operator, intent.threshold = ">", 0
            if windows and extremum:
                intent.time_aggregation, intent.rank, intent.k = extremum + "_over_time", "", 0
            elif windows:
                intent.time_aggregation = "avg_over_time"
            return intent
        if _has(q, "phan tram", "percent", "%", "ty le", "ti le", "ratio", "muc su dung", "su dung", "used", "da dung"):
            intent.operation = "ratio"
            intent.unit = "ratio" if _has(q, "ty le", "ti le", "ratio") and not _has(q, "phan tram", "percent", "%") else "percent"
        else:
            return _reject(intent, "ambiguous_metric", "Hãy hỏi tỷ lệ hoặc phần trăm used/size của RAM/storage.")
        if windows:
            return _reject(intent, "unsupported_operation", "Hiện hỗ trợ tỷ lệ storage tại thời điểm capture; chưa tổng hợp tỷ lệ qua thời gian.")
        return intent

    if intent.family == "capacity":
        if _has(q, "su dung", "utilization", "tan dung"):
            intent.family, intent.operation, intent.unit = "traffic", "utilization", "percent"
        elif windows:
            return _reject(intent, "unsupported_operation", "Dung lượng danh định là gauge tại thời điểm capture, không phải tốc độ trung bình.")
        else:
            if _has(q, "gbps", "gigabit"):
                intent.unit = "gigabits_per_second"
            elif _has(q, "bit moi giay", "bit/s", "bps") and not _has(q, "mbps", "megabit"):
                intent.unit = "bits_per_second"
            return intent
    if intent.family in {"traffic", "errors", "discards"}:
        if intent.family == "traffic" and _has(q, "goi", "goi tin", "packet", "packets"):
            return _reject(intent, "unsupported_unit", "Schema lưu lượng chỉ có bộ đếm octet/byte, chưa có bộ đếm số gói traffic.")
        if not intent.direction:
            return _reject(intent, "missing_direction", "Hãy nêu rõ chiều gửi/đầu ra hoặc chiều nhận/đầu vào.")
        rate = _has(q, "toc do", "bang thong", "rate", "bitrate", "throughput", "nhanh nhat", "per second", "moi giay", "/s", "bps", "byte/giay", "bytes/giay", "bit/giay", "bits/giay", "byte/s", "bytes/s", "bit/s", "bits/s", "mb/s", "mbps", "kbps", "gbps")
        if intent.operation not in {"compare", "utilization"}:
            intent.operation = "rate" if rate else "increase" if windows else "instant"
        if _has(q, "reset", "resets"):
            intent.operation, intent.unit = "resets", "count"
        if intent.operation in {"rate", "increase", "utilization", "compare"} and not windows:
            return _reject(intent, "missing_window", "Hãy nêu cửa sổ đo, ví dụ 5 phút hoặc một giờ.")
        if intent.family == "traffic" and intent.operation not in {"utilization", "resets"}:
            if intent.operation in {"instant", "increase"} and _has(q, "bit", "bits", "megabyte", "gigabyte", "mb", "gb"):
                return _reject(intent, "unsupported_unit", "Bộ đếm tích lũy hoặc increase hiện trả byte; hãy hỏi byte hoặc tốc độ bit/giây.")
            intent.unit = "bytes" if intent.operation in {"instant", "increase"} else "bytes_per_second"
            if intent.operation in {"rate", "compare"}:
                if _has(q, "bit", "bits", "bit/s", "bps", "bitrate", "bang thong"):
                    intent.unit = "bits_per_second"
                if _has(q, "mbps", "megabit"):
                    intent.unit = "megabits_per_second"
                if _has(q, "kbps", "kilobit"):
                    intent.unit = "kilobits_per_second"
                if _has(q, "gbps", "gigabit"):
                    intent.unit = "gigabits_per_second"
                if re.search(r"\bMB/s\b", question) or _has(q, "megabyte"):
                    intent.unit = "megabytes_per_second"
                # A ranking without a stated unit uses the documented bit/s convention.
                if intent.rank and intent.unit == "bytes_per_second" and not _has(q, "byte", "bytes", "byte/giay", "byte/s", "bytes/s"):
                    intent.unit = "bits_per_second"
                    intent.evidence["assumptions"].append("Xếp hạng tốc độ không nêu đơn vị: dùng bit/giây.")
                if intent.combine == "ratio":
                    intent.unit = "ratio"
        elif intent.operation == "rate":
            intent.unit = "errors_per_second" if intent.family == "errors" else "packets_per_second"
        if intent.family in {"errors", "discards"} and _has(q, "khong co loi", "khong co discard"):
            intent.operator, intent.threshold = "==", 0
        if intent.family in {"errors", "discards"} and intent.operation == "increase" and _has(q, "nao", "which") and _has(q, "tang", "phat sinh", "increase", "increases") and not intent.operator:
            intent.operator, intent.threshold = ">", 0
    return intent


FAMILY_SCHEMA = {"type": "object", "additionalProperties": False,
    "required": ["family", "evidence_span", "needs_clarification", "message"],
    "properties": {"family": {"type": "string", "enum": sorted(FAMILIES)},
        "evidence_span": {"type": "string"}, "needs_clarification": {"type": "boolean"}, "message": {"type": "string"}}}
FAMILY_CUES = {"cpu": "CPU", "storage": "storage", "oper_status": "ifOperStatus", "admin_status": "ifAdminStatus",
               "capacity": "ifHighSpeed", "traffic": "traffic", "errors": "errors", "discards": "discards"}


def interpret_model(question, registry, model):
    """Model identifies a concept only; every executable slot stays deterministic.

    A short family contract works better on the local 3B model than asking it to
    generate twenty independent fields. No selector, unit, predicate or PromQL
    supplied by a model is accepted by this path.
    """
    anchor = interpret(question, registry)
    if anchor.reason != "unsupported_phrasing":
        raise ValueError("Model fallback is allowed only for unresolved phrasing")
    messages = [
        {"role": "system", "content": "Classify the monitoring concept in a Vietnamese or English question. Output JSON only. Families: cpu=processor load/busyness, storage=RAM/memory/storage usage, oper_status=operational link state, admin_status=administrative state, capacity=nominal interface speed, traffic=sent/received data volume or rate, errors=interface errors, discards=interface discarded packets, unknown=other or ambiguous. The evidence_span must quote the exact words in the question that support the chosen family. Do not invent words. Never output a query, router, interface, unit or conditions. If unrelated, unsupported or uncertain, family=unknown and needs_clarification=true. No gold examples are supplied."},
        {"role": "user", "content": json.dumps({"question": question}, ensure_ascii=False)}]
    response = model.generate_intent(messages, FAMILY_SCHEMA)
    value = json.loads(response["content"])
    if not isinstance(value, dict) or set(value) != set(FAMILY_SCHEMA["required"]):
        raise ValueError("Model family output must contain exactly the four documented fields")
    if not isinstance(value["family"], str) or value["family"] not in FAMILIES:
        raise ValueError("Invalid model family")
    if type(value["needs_clarification"]) is not bool or not all(isinstance(value[x], str) for x in ("message", "evidence_span")):
        raise ValueError("Invalid model classification field types")
    if value["needs_clarification"] or value["family"] == "unknown":
        return _reject(anchor, "unsupported_phrasing", value["message"] or anchor.message), response
    span = normalize(value["evidence_span"]).strip()
    if not span or span not in normalize(question):
        return _reject(anchor, "model_evidence_conflict", "Model concept has no verbatim supporting phrase; query was not executed."), response
    # Only a trusted, fixed concept cue is added. The original question supplies
    # all entities, time, direction, units, comparisons, grouping and ranking.
    intent = interpret(question + " [" + FAMILY_CUES[value["family"]] + "]", registry)
    if intent.family != value["family"] and not intent.needs_clarification:
        return _reject(intent, "model_family_conflict", "Model concept conflicts with the deterministic parser."), response
    intent.evidence.update(parser="model-family-assist-v4", normalized_question=normalize(question),
                           messages_sha256=fingerprint(messages), model_family=value["family"],
                           evidence_span=value["evidence_span"], model_supplied_executable_slots=False)
    return intent, response
