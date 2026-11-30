"""Compare instant-query results using the project's execution accuracy rules."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any


@dataclass(frozen=True)
class Comparison:
    matched: bool
    reason: str
    expected_series: int = 0
    actual_series: int = 0
    missing_series: tuple[dict[str, str], ...] = ()
    extra_series: tuple[dict[str, str], ...] = ()
    value_mismatches: tuple[dict[str, Any], ...] = ()

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def _value(pair: Any) -> Any:
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        raise ValueError("Prometheus sample must be a [timestamp, value] pair")
    return pair[1]


def _number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid Prometheus sample numbers")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Expected a numeric Prometheus sample, got %r" % (value,)) from exc


def _numbers_match(expected: Any, actual: Any, epsilon_abs: float) -> bool:
    left, right = _number(expected), _number(actual)
    if math.isnan(left) or math.isnan(right):
        return math.isnan(left) and math.isnan(right)
    if math.isinf(left) or math.isinf(right):
        return left == right
    return abs(right - left) <= max(epsilon_abs, 0.01 * abs(left))


def _series(result: Any) -> dict[tuple[tuple[str, str], ...], tuple[dict[str, str], Any]]:
    if not isinstance(result, list):
        raise ValueError("Prometheus vector result must be a list")
    indexed: dict[tuple[tuple[str, str], ...], tuple[dict[str, str], Any]] = {}
    for row in result:
        if not isinstance(row, dict) or not isinstance(row.get("metric"), dict):
            raise ValueError("Prometheus vector row must contain a metric label object")
        labels = {str(key): str(value) for key, value in row["metric"].items() if key != "__name__"}
        key = tuple(sorted(labels.items()))
        if key in indexed:
            raise ValueError("Vector contains duplicate series after ignoring __name__")
        indexed[key] = (labels, _value(row.get("value")))
    return indexed


def compare_results(expected: dict[str, Any], actual: dict[str, Any], epsilon_abs: float = 1e-9) -> Comparison:
    """Compare Prometheus instant-query ``data`` objects.

    Vector order and metric names do not affect identity; all other labels do.
    Numeric samples use ``max(epsilon_abs, 1% of |expected|)``. NaN matches NaN,
    infinities match only the same signed infinity, and empty vectors match.
    """
    if not math.isfinite(epsilon_abs) or epsilon_abs < 0:
        raise ValueError("epsilon_abs must be a finite, non-negative number")
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        raise ValueError("Expected and actual must be Prometheus data objects")

    expected_type, actual_type = expected.get("resultType"), actual.get("resultType")
    if expected_type != actual_type:
        return Comparison(False, "result_type_mismatch")

    if expected_type == "vector":
        left, right = _series(expected.get("result")), _series(actual.get("result"))
        missing_keys, extra_keys = left.keys() - right.keys(), right.keys() - left.keys()
        mismatches = []
        for key in left.keys() & right.keys():
            labels, expected_value = left[key]
            actual_value = right[key][1]
            if not _numbers_match(expected_value, actual_value, epsilon_abs):
                mismatches.append({"labels": labels, "expected": str(expected_value), "actual": str(actual_value)})
        missing = tuple(left[key][0] for key in sorted(missing_keys))
        extra = tuple(right[key][0] for key in sorted(extra_keys))
        if missing or extra or mismatches:
            return Comparison(False, "vector_contents_mismatch", len(left), len(right), missing, extra,
                              tuple(sorted(mismatches, key=lambda item: tuple(sorted(item["labels"].items())))))
        return Comparison(True, "exact_match", len(left), len(right))

    if expected_type == "scalar":
        try:
            left, right = _value(expected.get("result")), _value(actual.get("result"))
        except ValueError as exc:
            return Comparison(False, "invalid_scalar_result: " + str(exc))
        if _numbers_match(left, right, epsilon_abs):
            return Comparison(True, "exact_match", 1, 1)
        return Comparison(False, "scalar_value_mismatch", 1, 1,
                          value_mismatches=({"expected": str(left), "actual": str(right)},))

    if expected_type == "string":
        try:
            left, right = _value(expected.get("result")), _value(actual.get("result"))
        except ValueError as exc:
            return Comparison(False, "invalid_string_result: " + str(exc))
        matched = str(left) == str(right)
        return Comparison(matched, "exact_match" if matched else "string_value_mismatch", 1, 1)

    return Comparison(False, "unsupported_result_type: %s" % expected_type)
