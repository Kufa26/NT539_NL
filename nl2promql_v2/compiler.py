"""Compile a constrained intent to PromQL; user/model text is never query code."""
import json
import math
import re

from nl2promql.generator import Generation
from nl2promql.validation import validate_query
from .intent import DIRECTIONS, FAMILIES, OPERATIONS, UNITS


def _duration(seconds):
    if type(seconds) is not int or not 10 <= seconds <= 3600:
        raise ValueError("A range operation requires a 10..3600 second window")
    return str(seconds // 3600) + "h" if seconds % 3600 == 0 else str(seconds // 60) + "m" if seconds % 60 == 0 else str(seconds) + "s"


def _literal(value):
    return json.dumps(value, ensure_ascii=False)


def _number(value):
    if type(value) not in {int, float} or not math.isfinite(value):
        raise ValueError("Comparison threshold must be a finite number")
    return format(value, ".15g")


def compile_intent(intent, registry):
    if intent.needs_clarification:
        return Generation(needs_clarification=True, message=intent.message or "Cần làm rõ câu hỏi.")
    if intent.family not in FAMILIES - {"unknown"} or intent.operation not in OPERATIONS or intent.direction not in DIRECTIONS:
        raise ValueError("Unsupported intent family/operation/direction")
    if intent.unit not in UNITS or intent.aggregation not in {"", "sum", "avg", "min", "max", "count"}:
        raise ValueError("Unsupported unit/aggregation")
    if intent.group_by not in [[], ["device"], ["ifName"], ["device", "ifName"]]:
        raise ValueError("Unsupported grouping labels")
    if intent.operator not in {"", "==", "!=", ">", "<", ">=", "<="} or intent.rank not in {"", "top", "bottom"}:
        raise ValueError("Unsupported comparator/ranking")
    if intent.time_aggregation not in {"", "avg_over_time", "min_over_time", "max_over_time"}:
        raise ValueError("Unsupported temporal aggregation")
    if intent.operator and intent.threshold is None and not intent.compare_direction:
        raise ValueError("Comparison requires a threshold or an explicit second direction")
    if intent.threshold is not None and not intent.operator:
        raise ValueError("A threshold without a comparator would silently lose a condition")
    if intent.compare_direction and (intent.family != "traffic" or intent.operation != "compare"):
        raise ValueError("A second direction is valid only in a traffic comparison")
    if intent.operation == "compare" and not intent.compare_direction:
        raise ValueError("Traffic comparison requires both directions")
    if intent.time_aggregation and intent.family != "cpu":
        raise ValueError("Temporal gauge aggregation currently supports CPU only")
    if intent.window_seconds and intent.operation == "instant" and not intent.time_aggregation:
        raise ValueError("An instant query cannot discard a stated time window")
    if intent.aggregation == "count" and intent.family not in {"oper_status", "admin_status"}:
        raise ValueError("Counting series is supported for interfaces, not summing counter values")
    if intent.rank and intent.group_by and not intent.aggregation:
        raise ValueError("Ranking grouped entities requires an explicit sum/average/count")
    for values, pattern in ((intent.devices, r"R\d+"), (intent.interfaces, r"eth\d+")):
        if not isinstance(values, list) or any(not isinstance(v, str) or not re.fullmatch(pattern, v) for v in values):
            raise ValueError("Invalid entity identity")
    if intent.resource_index and not re.fullmatch(r"\d+", intent.resource_index):
        raise ValueError("Resource index must be an observed numeric identity")
    resource = intent.family in {"cpu", "storage"}
    if resource and intent.interfaces:
        raise ValueError("CPU/storage cannot be filtered by an interface")
    if resource and intent.direction:
        raise ValueError("CPU/storage cannot have an interface traffic direction")
    matchers = ['job="%s"' % ("nl_lab_resources" if resource else "nl_lab")]
    for key, values in (("device", intent.devices), ("ifName", intent.interfaces)):
        if len(values) == 1:
            matchers.append(key + "=" + _literal(values[0]))
        elif values:
            matchers.append(key + "=~" + _literal("|".join(re.escape(v) for v in sorted(set(values)))))
    if intent.storage_descr:
        if intent.family != "storage":
            raise ValueError("Storage description on a different metric family")
        matchers.append("hrStorageDescr=" + _literal(intent.storage_descr))
    if intent.resource_index:
        if not resource:
            raise ValueError("Resource index cannot be applied to interface metrics")
        matchers.append(("hrDeviceIndex" if intent.family == "cpu" else "hrStorageIndex") + "=" + _literal(intent.resource_index))
    filters = "{" + ",".join(matchers) + "}"
    metrics = set()

    def selector(name):
        if name not in registry.available():
            raise ValueError("Metric is not observed/allowed: " + name)
        metrics.add(name)
        return name + filters

    def aggregate(expression, kind=None):
        reduction = intent.aggregation if kind is None else kind
        if not reduction:
            return expression
        group = " by (%s)" % ",".join(intent.group_by) if intent.group_by else ""
        return "%s%s (%s)" % (reduction, group, expression)

    def traffic(direction):
        name = "ifHCInOctets" if direction == "in" else "ifHCOutOctets"
        expression = selector(name)
        if intent.operation in {"rate", "compare", "utilization"}:
            expression = "rate(%s[%s])" % (expression, _duration(intent.window_seconds))
            scale = {"bits_per_second": 8, "bytes_per_second": 1, "megabits_per_second": .000008,
                     "gigabits_per_second": .000000008, "kilobits_per_second": .008,
                     "megabytes_per_second": .000001, "percent": 8, "ratio": 8}.get(intent.unit)
            if scale is None:
                raise ValueError("Invalid traffic rate unit")
            if scale != 1:
                expression = _number(scale) + " * " + expression
        elif intent.operation == "increase":
            if intent.unit != "bytes":
                raise ValueError("Counter increases are measured in bytes")
            expression = "increase(%s[%s])" % (expression, _duration(intent.window_seconds))
        elif intent.operation == "instant" and intent.unit != "bytes":
            raise ValueError("Raw octet counters are measured in bytes")
        elif intent.operation != "instant":
            raise ValueError("Unsupported traffic operation")
        if intent.operation == "utilization":
            if intent.unit not in {"percent", "ratio"}:
                raise ValueError("Nominal utilization is a percent or ratio")
            expression = "%s(%s) / (%s * 1000000)" % ("100 * " if intent.unit == "percent" else "", expression, selector("ifHighSpeed"))
        return expression

    if intent.family == "traffic":
        if intent.direction not in {"in", "out"}:
            raise ValueError("Traffic requires an explicit direction")
        expression = traffic(intent.direction)
        if intent.compare_direction:
            if intent.operation != "compare" or intent.compare_direction not in {"in", "out"} or not intent.operator or intent.threshold is not None:
                raise ValueError("Invalid traffic comparison")
            expression = "(%s) %s (%s)" % (aggregate(expression), intent.operator, aggregate(traffic(intent.compare_direction)))
        else:
            expression = aggregate(expression)
    elif intent.family in {"errors", "discards"}:
        if intent.direction not in {"in", "out"} or intent.operation not in {"instant", "rate", "increase"}:
            raise ValueError("Error/discard counters require a direction and counter operation")
        name = "if" + ("In" if intent.direction == "in" else "Out") + ("Errors" if intent.family == "errors" else "Discards")
        expected_unit = ("errors" if intent.family == "errors" else "packets") + ("_per_second" if intent.operation == "rate" else "")
        if intent.unit != expected_unit:
            raise ValueError("Counter operation and declared unit disagree")
        expression = selector(name)
        if intent.operation != "instant":
            expression = "%s(%s[%s])" % (intent.operation, expression, _duration(intent.window_seconds))
        expression = aggregate(expression)
    elif intent.family in {"oper_status", "admin_status"}:
        if intent.operation not in {"instant", "changes"}:
            raise ValueError("Status supports instant/changes only")
        expected_unit = "interfaces" if intent.aggregation == "count" else "count" if intent.operation == "changes" else "enum" if intent.family == "oper_status" else "admin_status"
        if intent.unit != expected_unit:
            raise ValueError("Status operation and declared unit disagree")
        expression = selector("ifOperStatus" if intent.family == "oper_status" else "ifAdminStatus")
        if intent.operation == "changes":
            expression = "changes(%s[%s])" % (expression, _duration(intent.window_seconds))
        if intent.aggregation == "count":
            if intent.operator:
                # Sum a boolean predicate so routers with zero matches stay visible.
                expression += " %s bool %s" % (intent.operator, _number(intent.threshold))
                expression = aggregate(expression, "sum")
            else:
                expression = aggregate(expression)
        else:
            expression = aggregate(expression)
    elif intent.family == "capacity":
        if intent.operation != "instant" or intent.window_seconds:
            raise ValueError("Nominal capacity is an instant gauge")
        expression = selector("ifHighSpeed")
        if intent.unit == "bits_per_second":
            expression += " * 1000000"
        elif intent.unit == "gigabits_per_second":
            expression += " / 1000"
        elif intent.unit != "megabits_per_second":
            raise ValueError("Unsupported nominal capacity unit")
        expression = aggregate(expression)
    elif intent.family == "cpu":
        if intent.operation != "instant" or intent.unit != "percent":
            raise ValueError("CPU is a percent gauge, never a counter rate")
        expression = selector("hrProcessorLoad")
        if intent.time_aggregation:
            expression = "%s(%s[%s])" % (intent.time_aggregation, expression, _duration(intent.window_seconds))
        expression = aggregate(expression)
    elif intent.family == "storage":
        if intent.operation != "ratio" or intent.unit not in {"percent", "ratio"}:
            raise ValueError("Storage supports used/size ratio without byte conversion")
        expression = "%s%s / %s" % ("100 * " if intent.unit == "percent" else "", selector("hrStorageUsed"), selector("hrStorageSize"))
        if intent.aggregation == "sum":
            raise ValueError("Summing storage ratios/overlapping areas is ambiguous")
        expression = aggregate(expression)
    if intent.operator and intent.threshold is not None and not (intent.family in {"oper_status", "admin_status"} and intent.aggregation == "count"):
        expression = "(%s) %s %s" % (expression, intent.operator, _number(intent.threshold))
    if intent.rank:
        if type(intent.k) is not int or not 1 <= intent.k <= 100:
            raise ValueError("Rank requires k from 1..100")
        expression = "%sk(%d, %s)" % ("top" if intent.rank == "top" else "bottom", intent.k, expression)
    issues = validate_query(expression, registry)
    if issues:
        raise ValueError("Compiled query violates schema: " + issues[0].message)
    return Generation(expression, intent.unit, sorted(metrics), intent.window_seconds, message="Semantic intent compiler v2")
