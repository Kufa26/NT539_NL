"""Structured generation and versioned prompt assembly."""
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re

from .common import fingerprint
from .validation import selectors

PROMPT_DIR = Path(__file__).parent / "prompts"
UNITS = {"enum", "bytes", "megabits_per_second", "bits_per_second", "bytes_per_second", "packets", "errors",
         "ratio", "seconds", "milliseconds", "percent", "interfaces", "routers", "boolean", "info", "cpu_seconds",
         "cpu_cores", "packets_per_second", "errors_per_second", "unix_seconds", "count", "admin_status", "unknown"}

OUTPUT_SCHEMA = {"type": "object", "additionalProperties": False,
                 "required": ["query", "unit", "metrics", "window_seconds", "needs_clarification", "message"],
                 "properties": {"query": {"type": "string"}, "unit": {"type": "string", "enum": sorted(UNITS)},
                                "metrics": {"type": "array", "items": {"type": "string"}},
                                "window_seconds": {"type": "integer", "minimum": 0, "maximum": 3600},
                                "needs_clarification": {"type": "boolean"}, "message": {"type": "string"}}}


@dataclass
class Generation:
    query: str = ""
    unit: str = "unknown"
    metrics: list = field(default_factory=list)
    window_seconds: int = 0
    needs_clarification: bool = False
    message: str = ""

    def as_json(self):
        return asdict(self)

    @classmethod
    def parse(cls, value):
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("```json") and text.endswith("```"):
                text = text[7:-3].strip()
            value = json.loads(text)
        if not isinstance(value, dict):
            raise ValueError("Model output must be a JSON object")
        required = {"query", "unit", "metrics", "window_seconds", "needs_clarification", "message"}
        if set(value) != required:
            raise ValueError("Model output fields must be exactly: " + ", ".join(sorted(required)))
        if not isinstance(value["query"], str) or len(value["query"]) > 16000:
            raise ValueError("query must be a string of at most 16000 characters")
        if value["unit"] not in UNITS:
            raise ValueError("Unsupported output unit")
        if not isinstance(value["metrics"], list) or not all(isinstance(v, str) for v in value["metrics"]):
            raise ValueError("metrics must be a string list")
        if type(value["window_seconds"]) is not int or not 0 <= value["window_seconds"] <= 3600:
            raise ValueError("window_seconds must be an integer from 0 through 3600")
        if type(value["needs_clarification"]) is not bool or not isinstance(value["message"], str):
            raise ValueError("Invalid clarification fields")
        if not value["needs_clarification"] and not value["query"].strip():
            raise ValueError("A query is required unless clarification is needed")
        if value["needs_clarification"] and not value["message"].strip():
            raise ValueError("Clarification must explain the missing information")
        return cls(**value)


def build_messages(question, eval_time, context=None, examples=(), feedback=None):
    system = (PROMPT_DIR / "generate.txt").read_text(encoding="utf-8")
    if context is not None:
        system += "\n" + (PROMPT_DIR / "schema.txt").read_text(encoding="utf-8")
    user = {"eval_time_unix_utc": eval_time}
    if context is not None:
        user["schema"] = context
    example_messages = []
    for item in examples:
        windows = re.findall(r"\[(\d+)([smh])\]", item["query"])
        seconds = max((int(n) * {"s": 1, "m": 60, "h": 3600}[u] for n, u in windows), default=0)
        demonstrated = Generation(query=item["query"], unit=item["unit"],
                                  metrics=sorted({name for name, _ in selectors(item["query"])}), window_seconds=seconds)
        example_messages.extend([
            {"role": "user", "content": json.dumps({"question": item["question"], "example_source": "development",
                "review_status": item.get("review_status", "unknown")}, ensure_ascii=False)},
            {"role": "assistant", "content": json.dumps(demonstrated.as_json(), ensure_ascii=False)}])
    if feedback is not None:
        user["repair_feedback"] = feedback
        system += "\n" + (PROMPT_DIR / "repair.txt").read_text(encoding="utf-8")
    user["question"] = question
    return [{"role": "system", "content": system}, *example_messages,
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


def prompt_version():
    return fingerprint({p.name: p.read_text(encoding="utf-8") for p in sorted(PROMPT_DIR.glob("*.txt"))})
