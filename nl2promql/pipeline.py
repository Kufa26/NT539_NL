"""Single-question NL-to-PromQL execution with bounded, evidence-driven repair."""
from datetime import datetime, timezone
import time

from . import answer
from .common import fingerprint, utc
from .examples import rank_examples
from .executor import QueryError
from .generator import Generation, build_messages, prompt_version
from .llm import ModelError
from .rules import generate as rules_generate
from .validation import validate_query

MODES = {"B1", "B2", "B3", "B4a", "B4b", "Full"}


def ask(question, eval_time, registry, *, mode="Full", model=None, prometheus=None, examples=(), max_repairs=3, execute=True,
        initial_response=None, exclude_example_id=None):
    if mode not in MODES:
        raise ValueError("Unknown configuration: " + mode)
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError("Question must contain 1-4000 characters")
    if type(max_repairs) is not int or not 0 <= max_repairs <= 3:
        raise ValueError("Repair limit must be from 0 through 3")
    if registry.frozen and not registry.available():
        raise ValueError("Capture schema contains no observed metrics")
    selected = registry.select(question)
    context = None if mode == "B1" else registry.context(None if mode == "B4b" else selected)
    few_shot = rank_examples(examples, selected, question, exclude_id=exclude_example_id) if mode in {"B3", "B4b", "Full"} else []
    repairs_allowed = mode in {"B4a", "B4b", "Full"}
    repair_budget = max_repairs if repairs_allowed else 0
    started = time.perf_counter()
    attempts, feedback = [], None
    client = model
    model_identity = None
    if mode != "B2":
        if client is None:
            raise ValueError("This configuration requires an Ollama model; configure NL_MODEL or choose B2")
        try:
            model_identity = client.identity()
        except ModelError as exc:
            return _result(question, eval_time, registry, mode, attempts, started, None,
                           error={"category": "model_unavailable", "message": str(exc)}, selected=selected)

    for attempt_number in range(repair_budget + 1):
        try:
            if mode == "B2":
                generation = rules_generate(question, registry)
                model_result = None
            else:
                messages = build_messages(question, eval_time, context, few_shot, feedback)
                message_hash = fingerprint(messages)
                if attempt_number == 0 and initial_response is not None:
                    if mode not in {"B3", "Full"} or initial_response["messages_sha256"] != message_hash:
                        raise ValueError("Shared initial response does not match this prompt")
                    model_result = initial_response["response"]
                    # Logical latency charges the original measured generation to both configurations.
                    started -= model_result["latency_seconds"]
                else:
                    model_result = client.generate(messages)
                attempt = {"attempt": attempt_number + 1, "messages_sha256": message_hash,
                           "model_call_attempted": True,
                           "model_response": model_result, "example_ids": [e.get("id") for e in few_shot],
                           "reused_initial": attempt_number == 0 and initial_response is not None,
                           "latency_seconds": model_result["latency_seconds"],
                           "prompt_tokens": model_result.get("prompt_tokens"),
                           "completion_tokens": model_result.get("completion_tokens")}
                attempts.append(attempt)
                try:
                    generation = Generation.parse(model_result["content"])
                except (ValueError, TypeError) as exc:
                    issue = {"category": "generation_output_error", "message": str(exc)[:1000]}
                    attempt.update(status="generation_error", error=issue)
                    if attempt_number < repair_budget:
                        feedback = {"kind": "output_contract", **issue, "previous_output": model_result["content"][:8000]}
                        continue
                    return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                                   error=issue, selected=selected)
            attempt = {"attempt": attempt_number + 1, "generation": generation.as_json(),
                       "latency_seconds": model_result["latency_seconds"] if model_result else 0.0,
                       "prompt_tokens": model_result.get("prompt_tokens") if model_result else 0,
                       "completion_tokens": model_result.get("completion_tokens") if model_result else 0}
            if mode == "B2":
                attempts.append(attempt)
            else:
                # Preserve the response and exact prompt hash recorded before parsing.
                attempts[-1].update(attempt)
                attempt = attempts[-1]
            if generation.needs_clarification:
                attempt["status"] = "needs_clarification"
                return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                               status="needs_clarification", answer_text=generation.message, generation=generation, selected=selected)
            unknown_claims = sorted(set(generation.metrics) - set(registry.metrics))
            if unknown_claims:
                issue = {"category": "unknown_metric_claim", "message": "Generated metric names are not in the schema: " + ", ".join(unknown_claims)}
            else:
                issues = validate_query(generation.query, registry)
                issue = issues[0].as_json() if issues else None
            if issue:
                attempt.update(status="schema_rejected", error=issue)
                if attempt_number < repair_budget and issue["category"] in {"unknown_metric", "unobserved_metric", "unknown_label", "unknown_label_value", "unknown_label_combination", "counter_required", "unknown_metric_claim", "selector_error"}:
                    feedback = {"kind": "schema_validation", "category": issue["category"], "message": issue["message"], "previous_query": generation.query}
                    continue
                return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                               error=issue, generation=generation, selected=selected)
            attempt["schema_validation"] = "passed"
            query_client = (prometheus or getattr(client, "prometheus", None)) if execute else None
            if query_client is None:
                return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                               status="generated_unexecuted", generation=generation, selected=selected,
                               answer_text="Đã tạo query; cần Prometheus để xác nhận và trả dữ liệu.")
            try:
                result = query_client.query(generation.query, eval_time)
                attempt["status"] = "executed"
                attempt["result_type"] = result["resultType"]
                attempt["result_count"] = len(result.get("result", [])) if result["resultType"] == "vector" else 1
                attempt["warnings"] = list(query_client.last_warnings)
                attempt["result"] = result
            except QueryError as exc:
                attempt.update(status="query_error", error=exc.as_json())
                if attempt_number < repair_budget and exc.repairable:
                    feedback = {"kind": "prometheus_error", **exc.as_json(), "previous_query": generation.query}
                    continue
                return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                               error=exc.as_json(), generation=generation, selected=selected)
            rendered = answer.render(result, generation.unit, utc(eval_time), query_client.last_warnings)
            return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                           status="success", generation=generation, selected=selected, rendered=rendered)
        except ModelError as exc:
            attempts.append({"attempt": attempt_number + 1, "status": "model_unavailable",
                             "model_call_attempted": True,
                             "error": {"category": "model_unavailable", "message": str(exc)[:1000]}})
            return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                           error={"category": "model_unavailable", "message": str(exc)[:1000]}, selected=selected)
        except Exception as exc:
            if attempts and attempts[-1]["attempt"] == attempt_number + 1:
                attempts[-1].update(status="generation_error", error=str(exc)[:1000])
            else:
                attempts.append({"attempt": attempt_number + 1, "status": "generation_error", "error": str(exc)[:1000],
                                 "model_call_attempted": mode != "B2"})
            return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                           error={"category": "generation_error", "message": str(exc)[:1000]}, selected=selected)
    return _result(question, eval_time, registry, mode, attempts, started, model_identity,
                   error={"category": "repair_limit", "message": "Repair budget exhausted"}, selected=selected)


def _result(question, eval_time, registry, mode, attempts, started, model_identity, *, status=None, error=None,
            generation=None, selected=None, rendered=None, answer_text=None):
    return {"question": question, "eval_time": eval_time, "eval_time_utc": utc(eval_time), "mode": mode,
            "status": status or ("failed" if error else "unknown"), "answer": rendered or {"message": answer_text or ""},
            "query": generation.query if generation else "", "unit": generation.unit if generation else "unknown",
            "metrics": generation.metrics if generation else [], "window_seconds": generation.window_seconds if generation else 0,
            "selected_metrics": selected or [], "attempts": attempts, "repairs": max(0, len(attempts) - 1),
            "error": error, "model": model_identity, "schema_version": registry.version, "schema_sha256": registry.digest,
            "prompt_sha256": prompt_version(), "latency_seconds": time.perf_counter() - started}
