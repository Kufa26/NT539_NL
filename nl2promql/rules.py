"""Narrow, auditable B2 templates. Unsupported language is an explicit failure."""
import re

from .common import normalize
from .generator import Generation


def _window(question):
    match = re.search(r"\b(\d+|mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi)\s*(phut|gio|giay|second|minute|hour)s?\b", question)
    if not match:
        return None
    words = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}
    amount = int(match.group(1)) if match.group(1).isdigit() else words[match.group(1)]
    unit = match.group(2)
    seconds = amount * (3600 if unit in {"gio", "hour"} else 60 if unit in {"phut", "minute"} else 1)
    if not 1 <= seconds <= 3600:
        return None
    prom = (str(seconds // 3600) + "h" if seconds % 3600 == 0 else
            str(seconds // 60) + "m" if seconds % 60 == 0 else str(seconds) + "s")
    return seconds, prom


def generate(question, registry):
    q = normalize(question)
    device = re.search(r"\b(r[1-4])\b", q)
    interface = re.search(r"\beth\d+\b", q)
    filters = ['job="nl_lab"']
    if device:
        filters.append('device="%s"' % device.group().upper())
    if interface:
        filters.append('ifName="%s"' % interface.group())
    matcher = ','.join(filters)
    if any(word in q for word in ("quan tri", "shutdown", "bi tat ve mat quan tri")):
        metric = "ifAdminStatus"
        expression = 'ifAdminStatus{%s}' % matcher
        if any(word in q for word in ("tat", "disabled", "shutdown")):
            expression += " == 2"
        return Generation(expression, "enum", [metric], message="B2 template")
    if "khong o trang thai up" in q or "khong up" in q:
        selector = ('{%s}' % matcher) if matcher else ''
        return Generation('ifOperStatus%s != 1' % selector, "enum", ["ifOperStatus"], message="B2 template")
    status = "trang thai" in q or "operstatus" in q
    if status:
        if not device or not interface:
            return Generation(needs_clarification=True, message="Hãy nêu router và interface cụ thể để truy vấn trạng thái.")
        return Generation('ifOperStatus{%s}' % matcher, "enum", ["ifOperStatus"], message="B2 template")
    capacity = any(word in q for word in ("dung luong", "mbps", "danh dinh"))
    if capacity:
        selectors = ['job="nl_lab"']
        selectors += ['device="%s"' % device.group().upper()] if device else []
        selectors += ['ifName="%s"' % interface.group()] if interface else []
        expression = 'ifHighSpeed{%s}' % ','.join(selectors)
        threshold = re.search(r"\b(it nhat|vuot|hon)\s*(\d+(?:\.\d+)?)\s*(?:mbps|mbit|megabit)\b", q)
        if threshold:
            operator = ">=" if threshold.group(1) == "it nhat" else ">"
            expression += " %s %s" % (operator, threshold.group(2))
        return Generation(expression, "megabits_per_second", ["ifHighSpeed"], message="B2 template")
    loss = any(word in q for word in ("mat goi", "packet loss"))
    if loss:
        return Generation(needs_clarification=True,
                          message="Schema SNMP hiện không có metric mất gói đầu-cuối; hãy hỏi discard/error của interface.")
    window = _window(q)
    if any(word in q for word in ("trong", "qua", "trung binh", "tang", "toc do", "bao nhieu")) and window:
        seconds, prom_window = window
        if any(word in q for word in ("qdisc", "hang doi")):
            return Generation(needs_clarification=True,
                              message="Qdisc/netem không thuộc schema SNMP chính thức; hãy hỏi ifOutDiscards hoặc ifInDiscards.")
        direction = "ifHCInOctets" if any(word in q for word in ("nhan", "vao", "inbound")) else "ifHCOutOctets"
        if any(word in q for word in ("toc do", "trung binh", "bang thong")):
            unit = "bits_per_second" if any(word in q for word in ("bit", "bang thong")) else "bytes_per_second"
            expr = 'rate(%s{%s}[%s])' % (direction, matcher, prom_window)
            if unit == "bits_per_second":
                expr = "8 * " + expr
            return Generation(expr, unit, [direction], seconds, message="B2 template")
        if any(word in q for word in ("tang", "them", "qua", "trong")):
            unit = "bytes"
            metric = direction
            expr = 'increase(%s{%s}[%s])' % (metric, matcher, prom_window)
            if any(word in q for word in ("loi", "error")):
                metric = "ifInErrors" if any(w in q for w in ("loi dau vao", "loi nhan")) else "ifOutErrors"
                unit = "errors"
                expr = 'increase(%s{%s}[%s])' % (metric, matcher, prom_window)
            if not matcher:
                return Generation(needs_clarification=True, message="Hãy nêu router/interface để giới hạn truy vấn counter.")
            return Generation(expr, unit, [metric], seconds, message="B2 template")
    if "da nhan" in q and "byte" in q or "tong cong" in q and "nhan" in q:
        if not matcher:
            return Generation(needs_clarification=True, message="Hãy nêu router/interface để đọc bộ đếm byte.")
        return Generation('ifHCInOctets{%s}' % matcher, "bytes", ["ifHCInOctets"], message="B2 template")
    return Generation(needs_clarification=True,
                      message="B2 hiện chưa hỗ trợ cách hỏi này; baseline không tự đoán truy vấn.")
