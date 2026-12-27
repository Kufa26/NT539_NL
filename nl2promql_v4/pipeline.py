"""Interpret intent, compile trusted PromQL and execute without query guessing."""
import json
import time

from nl2promql.common import fingerprint, timestamp, utc
from nl2promql.executor import QueryError
from nl2promql.llm import ModelError, OllamaClient
from nl2promql.validation import validate_query

from . import __version__, answer
from .compiler import compile_intent
from .intent import interpret, interpret_model

MODES = {"semantic", "hybrid", "hybrid_ft"}


class IntentOllamaClient(OllamaClient):
    """The optional model emits typed intent, never executable query text."""

    def identity(self):
        identity = super().identity()
        identity["output_contract"] = "typed_intent_json"
        return identity

    def generate_intent(self, messages, _schema):
        started = time.perf_counter()
        # The fine-tuned model was trained to emit the full typed intent. Keep
        # JSON syntax constrained here and validate the exact fields afterward.
        payload = self._request("/api/chat", {"model": self.model, "messages": messages, "stream": False,
                                              "format": "json", "options": self.options, "keep_alive": "30m"})
        content = payload.get("message", {}).get("content")
        if not isinstance(content, str):
            raise ModelError("Ollama response has no message.content")
        return {"content": content, "model": payload.get("model", self.model), "model_digest": self.digest,
                "prompt_tokens": payload.get("prompt_eval_count"), "completion_tokens": payload.get("eval_count"),
                "latency_seconds": time.perf_counter() - started, "messages_sha256": fingerprint(messages),
                "options": self.options, "output_contract": "typed_intent_json"}


def ask(question, eval_time, registry, *, mode="semantic", model=None, prometheus=None, execute=True):
    if mode not in MODES:
        raise ValueError("Mode must be semantic, hybrid or hybrid_ft")
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError("Question must contain 1-4000 characters")
    eval_time = timestamp(eval_time)
    if registry.frozen and not registry.available():
        raise ValueError("Capture schema contains no observed metrics")
    started = time.perf_counter()
    intent = interpret(question, registry)
    attempts = [{"attempt": 1, "stage": "interpret", "source": "semantic", "intent": intent.as_json(),
                 "status": "needs_clarification" if intent.needs_clarification else "interpreted"}]
    source, model_calls, model_identity, generation, execution_result = "semantic", 0, None, None, None

    def result(status, *, error=None, message="", rendered=None):
        return {"engine_version": __version__, "question": question, "eval_time": eval_time,
                "eval_time_utc": utc(eval_time), "mode": mode, "source": source, "status": status,
                "answer": rendered or {"message": message}, "query": generation.query if generation else "",
                "unit": generation.unit if generation else "unknown",
                "metrics": generation.metrics if generation else [],
                "window_seconds": generation.window_seconds if generation else intent.window_seconds,
                "intent": intent.as_json(), "attempts": attempts, "repairs": 0, "error": error,
                "execution_result": execution_result, "model": model_identity, "model_calls": model_calls,
                "schema_version": registry.version, "schema_sha256": registry.digest,
                "latency_seconds": time.perf_counter() - started}

    if intent.needs_clarification and mode in {"hybrid", "hybrid_ft"} and intent.reason == "unsupported_phrasing":
        if model is None:
            return result("needs_clarification", message=intent.message + " Chế độ hybrid cần model Ollama đã được cấu hình.")
        attempt = {"attempt": 2, "stage": "interpret", "source": "model_intent", "model_call_attempted": False}
        attempts.append(attempt)
        try:
            model_identity = model.identity()
            model_calls += 1
            attempt["model_call_attempted"] = True
            source = "model_intent"
            intent, response = interpret_model(question, registry, model)
            attempt.update(intent=intent.as_json(), model_response=response,
                           status="needs_clarification" if intent.needs_clarification else "interpreted")
        except (ModelError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            issue = {"category": "intent_model_error", "message": str(exc)[:1000]}
            attempt.update(status="failed", error=issue)
            return result("failed", error=issue, message="Không thể xác nhận ý định từ model; chưa thực thi truy vấn.")

    if intent.needs_clarification:
        return result("needs_clarification", message=intent.message)
    try:
        generation = compile_intent(intent, registry)
    except (ValueError, TypeError, KeyError) as exc:
        issue = {"category": "intent_compile_rejected", "message": str(exc)[:1000]}
        attempts.append({"attempt": len(attempts) + 1, "stage": "compile", "status": "rejected", "error": issue})
        intent.needs_clarification, intent.reason = True, "compile_rejected"
        intent.message = "Ý định chưa đủ rõ hoặc không phù hợp schema: " + str(exc)[:500]
        return result("needs_clarification", error=issue, message=intent.message)
    compile_attempt = {"attempt": len(attempts) + 1, "stage": "compile", "source": "trusted_compiler",
                       "generation": generation.as_json()}
    attempts.append(compile_attempt)
    if generation.needs_clarification:
        compile_attempt["status"] = "needs_clarification"
        return result("needs_clarification", message=generation.message)
    issues = validate_query(generation.query, registry)
    if issues:
        issue = issues[0].as_json()
        compile_attempt.update(status="schema_rejected", error=issue)
        return result("failed", error=issue)
    compile_attempt.update(status="validated", schema_validation="passed")
    if not execute or prometheus is None:
        return result("generated_unexecuted", message="Đã tạo và kiểm tra schema; chưa thực thi trên Prometheus.")
    execution_attempt = {"attempt": len(attempts) + 1, "stage": "execute", "source": "prometheus"}
    attempts.append(execution_attempt)
    try:
        execution_result = prometheus.query(generation.query, eval_time)
    except QueryError as exc:
        execution_attempt.update(status="query_error", error=exc.as_json())
        return result("failed", error=exc.as_json())
    warnings = list(prometheus.last_warnings)
    if registry.frozen:
        warnings.append("Kết quả phản ánh snapshot tại %s, không phải trạng thái mạng đang chạy hiện tại." % utc(eval_time))
    if intent.family in {"cpu", "storage"}:
        warnings.append("CPU/storage là dữ liệu HOST-RESOURCES-MIB của SNMP agent, có thể dùng chung tài nguyên host; không phải phần cứng độc lập của từng router.")
    if intent.family == "storage":
        warnings.append("Dữ liệu lưu trữ không kèm kích thước đơn vị cấp phát: chỉ diễn giải tỷ lệ hoặc đơn vị gốc, không quy đổi sang byte.")
    if intent.operation == "utilization" or intent.family == "capacity":
        warnings.append("ifHighSpeed là dung lượng danh định của interface, không phải giới hạn shaping của tc/netem.")
    if intent.family == "errors":
        warnings.append("Đây là lỗi interface IF-MIB tổng quát; metric không xác định riêng lỗi CRC.")
    if intent.family == "discards":
        warnings.append("Discard IF-MIB không tương đương tỷ lệ mất gói end-to-end hoặc drop do netem.")
    warnings.extend(item for item in intent.evidence.get("assumptions", []) if isinstance(item, str))
    warnings = list(dict.fromkeys(warnings))
    execution_attempt.update(status="executed", result_type=execution_result["resultType"],
                             result_count=len(execution_result.get("result", []))
                             if execution_result["resultType"] == "vector" else 1, warnings=warnings)
    rendered = answer.render_natural(execution_result, generation.unit, utc(eval_time), warnings, metrics=generation.metrics, window_seconds=generation.window_seconds, query=generation.query)
    unit_labels = {"kilobits_per_second": "kbit/giây", "gigabits_per_second": "Gbit/giây",
                   "megabytes_per_second": "MB/giây", "allocation_units": "đơn vị cấp phát gốc"}
    if generation.unit in unit_labels:
        rendered["message"] = rendered["message"].replace(" " + generation.unit, " " + unit_labels[generation.unit])
    if generation.unit == "megabits_per_second" and intent.family == "traffic":
        rendered["message"] = rendered["message"].replace("Mbps (dung lượng danh định)", "Mbps")
    return result("success", rendered=rendered)
