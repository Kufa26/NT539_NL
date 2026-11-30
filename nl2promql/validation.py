"""Conservative semantic checks. Prometheus remains the PromQL syntax authority."""
from dataclasses import asdict, dataclass
import json
import re

TOKEN = re.compile(r'\s+|"(?:\\.|[^"\\])*"|`[^`]*`|(?:\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:ms|[smhdwy])?|[a-zA-Z_:][a-zA-Z0-9_:]*|=~|!~|!=|==|>=|<=|[{}\[\](),+*/%^<>=!@-]|\S')
IDENT = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*\Z")
GROUPS = {"by", "without", "on", "ignoring", "group_left", "group_right"}
KEYWORDS = GROUPS | {"and", "or", "unless", "bool", "atan2"}


@dataclass
class Issue:
    category: str
    message: str

    def as_json(self):
        return asdict(self)


def selectors(expression):
    """Extract explicit selectors from the project's PromQL subset, respecting strings."""
    tokens = [t for t in TOKEN.findall(expression) if not t.isspace()]
    result, index = [], 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"offset", "@"}:
            raise ValueError("offset and @ are outside this version's fixed-evaluation-time scope")
        if token == "[":
            while index < len(tokens) and tokens[index] != "]":
                index += 1
        elif token in GROUPS and index + 1 < len(tokens) and tokens[index + 1] == "(":
            index += 2
            while index < len(tokens) and tokens[index] != ")":
                index += 1
        elif (IDENT.fullmatch(token) and token not in KEYWORDS
              and not (index + 1 < len(tokens) and (tokens[index + 1] == "(" or tokens[index + 1] in {"by", "without"}))):
            name, matchers = token, []
            if index + 1 < len(tokens) and tokens[index + 1] == "{":
                index += 2
                while index < len(tokens) and tokens[index] != "}":
                    if tokens[index] == ",":
                        index += 1
                        continue
                    if index + 2 >= len(tokens) or tokens[index + 1] not in {"=", "!=", "=~", "!~"}:
                        raise ValueError("Malformed label matcher")
                    key, op, literal = tokens[index:index + 3]
                    if not IDENT.fullmatch(key) or not literal.startswith('"'):
                        raise ValueError("Label values must use double-quoted PromQL strings")
                    try:
                        value = json.loads(literal)
                    except ValueError as exc:
                        raise ValueError("Unsupported string escape in label matcher") from exc
                    matchers.append((key, op, value))
                    index += 3
                if index >= len(tokens):
                    raise ValueError("Unclosed metric selector")
            result.append((name, matchers))
        elif token == "{":
            raise ValueError("Use explicit metric names; bare label-only selectors are unsupported")
        index += 1
    return result


def validate_query(expression, registry):
    issues = []
    try:
        extracted = selectors(expression)
    except ValueError as exc:
        return [Issue("unsupported_query", str(exc))]
    for name, matchers in extracted:
        if name not in registry.metrics:
            issues.append(Issue("unknown_metric", "Metric does not exist in schema: " + name))
            continue
        if name not in registry.available():
            issues.append(Issue("unobserved_metric", "Metric has no samples in capture: " + name))
        allowed = registry.labels(name)
        item = registry.metrics[name]
        for label, op, value in matchers:
            if label == "__name__":
                continue
            if label not in allowed:
                issues.append(Issue("unknown_label", "%s has no label %s" % (name, label)))
            elif op == "=" and registry.frozen:
                values = item.get("label_values", {}).get(label)
                if values is not None and value not in values:
                    issues.append(Issue("unknown_label_value", "%s{%s=%r} was not observed" % (name, label, value)))
        equality = {key: value for key, op, value in matchers if op == "=" and key != "__name__"}
        observed = [s for s in registry.document.get("series", []) if s.get("__name__") == name]
        if equality and observed and not any(all(s.get(k) == v for k, v in equality.items()) for s in observed):
            issues.append(Issue("unknown_label_combination", "No observed series matches labels for " + name))
    for function, name in re.findall(r"\b(rate|irate|increase|resets)\s*\(\s*([a-zA-Z_:][a-zA-Z0-9_:]*)", expression):
        if name in registry.metrics and registry.metrics[name]["type"] != "counter":
            issues.append(Issue("counter_required", "%s requires a counter here; %s is %s" %
                                (function, name, registry.metrics[name]["type"])))
    return issues
