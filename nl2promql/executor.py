"""Bounded, read-only Prometheus instant-query client with structured failures."""
import json
import math
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from .common import timestamp


class QueryError(RuntimeError):
    def __init__(self, category, message, *, repairable=False, http_status=None):
        super().__init__(message)
        self.category, self.repairable, self.http_status = category, repairable, http_status

    def as_json(self):
        return {"category": self.category, "message": str(self), "repairable": self.repairable,
                "http_status": self.http_status}


def classify_error(payload, status=None):
    message = str(payload.get("error", "Prometheus query failed"))[:4000]
    kind = payload.get("errorType", "")
    if "parse error" in message.casefold():
        return QueryError("parse_error", message, repairable=True, http_status=status)
    if kind == "bad_data" and status in (None, 400, 422):
        return QueryError("invalid_query", message, repairable=True, http_status=status)
    if kind == "execution":
        return QueryError("execution_error", message, repairable=True, http_status=status)
    if kind in {"timeout", "canceled"} or status in {429, 503, 504}:
        return QueryError("service_unavailable", message, http_status=status)
    return QueryError("http_error" if status else "api_error", message, http_status=status)


class PrometheusClient:
    def __init__(self, base_url="http://127.0.0.1:9091", timeout=15, max_bytes=8_000_000):
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("Prometheus URL must use HTTP(S), without embedded credentials")
        if not math.isfinite(timeout) or not 0 < timeout <= 120:
            raise ValueError("Query timeout must be between 0 and 120 seconds")
        self.base_url, self.timeout, self.max_bytes = base_url.rstrip("/"), timeout, max_bytes
        self.last_warnings = []
        self.last_api_warnings, self.last_infos = [], []

    def _request(self, path, params=None):
        body = urlencode(params).encode() if params is not None else None
        request = Request(self.base_url + path, data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urlopen(request, timeout=self.timeout + 3) as response:
                raw = response.read(self.max_bytes + 1)
        except HTTPError as exc:
            try:
                raw = exc.read(16384)
                payload = json.loads(raw)
            except (ValueError, OSError):
                payload = {"error": "HTTP %s from Prometheus" % exc.code}
            finally:
                exc.close()
            if not isinstance(payload, dict):
                payload = {"error": "Unexpected HTTP error response"}
            raise classify_error(payload, exc.code) from exc
        except (URLError, OSError, TimeoutError) as exc:
            raise QueryError("connection_error", "Cannot reach Prometheus: %s" % exc) from exc
        if len(raw) > self.max_bytes:
            raise QueryError("response_too_large", "Prometheus response exceeds configured byte limit")
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise QueryError("invalid_response", "Prometheus returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise QueryError("invalid_response", "Expected Prometheus response object")
        if payload.get("status") != "success":
            raise classify_error(payload)
        self.last_api_warnings, self.last_infos = payload.get("warnings", []), payload.get("infos", [])
        self.last_warnings = self.last_api_warnings + self.last_infos
        return payload.get("data")

    def query(self, expression, eval_time):
        if not isinstance(expression, str) or not expression.strip() or len(expression) > 16000:
            raise QueryError("invalid_query", "Query must contain 1-16000 characters", repairable=True)
        data = self._request("/api/v1/query", {"query": expression, "time": timestamp(eval_time),
                                               "timeout": "%ss" % self.timeout})
        if not isinstance(data, dict) or data.get("resultType") not in {"vector", "scalar", "string"}:
            raise QueryError("unsupported_result", "Only instant vector/scalar/string results are supported")
        return data

    def build_info(self):
        return self._request("/api/v1/status/buildinfo")
