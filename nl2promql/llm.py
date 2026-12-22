"""Local Ollama HTTP adapter. No API credentials or automatic model downloads."""
import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from .generator import OUTPUT_SCHEMA


class ModelError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, model, base_url="http://127.0.0.1:11434", timeout=120, temperature=0, seed=7, num_predict=1024):
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Set NL_MODEL or --model to a model already available in Ollama")
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("Ollama URL must use HTTP(S) without embedded credentials")
        if not math.isfinite(timeout) or not 0 < timeout <= 600:
            raise ValueError("Ollama timeout must be between 0 and 600 seconds")
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout
        self.options = {"temperature": temperature, "seed": seed, "num_predict": num_predict, "num_ctx": 16384}
        self.digest = None
        self.server_version = None

    def _request(self, path, value=None):
        body = json.dumps(value, ensure_ascii=False).encode() if value is not None else None
        request = Request(self.base_url + path, data=body, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read(2_000_001)
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read(8192)).get("error", "")
            except (ValueError, OSError, AttributeError):
                detail = ""
            exc.close()
            raise ModelError("Ollama returned HTTP %s: %s" % (exc.code, str(detail)[:2000])) from exc
        except (URLError, OSError, TimeoutError) as exc:
            raise ModelError("Cannot reach Ollama: %s" % exc) from exc
        if len(raw) > 2_000_000:
            raise ModelError("Ollama response too large")
        try:
            result = json.loads(raw)
        except ValueError as exc:
            raise ModelError("Ollama returned invalid JSON") from exc
        if not isinstance(result, dict) or result.get("error"):
            raise ModelError("Ollama request failed: " + str(result.get("error") if isinstance(result, dict) else "invalid response"))
        return result

    def identity(self):
        if self.digest is not None:
            return {"provider": "ollama", "model": self.model, "digest": self.digest, "options": self.options,
                    "server_version": self.server_version, "output_contract": "json_schema"}
        data = self._request("/api/tags")
        candidates = {self.model.casefold(), (self.model + ":latest").casefold()}
        matches = [item for item in data.get("models", [])
                   if any(str(item.get(key, "")).casefold() in candidates for key in ("name", "model"))]
        if not matches:
            raise ModelError("Configured model is not installed in Ollama: " + self.model)
        canonical_name = matches[0].get("name") or matches[0].get("model")
        if isinstance(canonical_name, str) and canonical_name:
            self.model = canonical_name
        self.digest = matches[0].get("digest")
        self.server_version = self._request("/api/version").get("version")
        return {"provider": "ollama", "model": self.model, "digest": self.digest, "options": self.options,
                "server_version": self.server_version, "output_contract": "json_schema"}

    def generate(self, messages):
        started = time.perf_counter()
        payload = self._request("/api/chat", {"model": self.model, "messages": messages, "stream": False,
                                               "format": OUTPUT_SCHEMA, "options": self.options,
                                               "keep_alive": "30m"})
        content = payload.get("message", {}).get("content")
        if not isinstance(content, str):
            raise ModelError("Ollama response has no message.content")
        return {"content": content, "model": payload.get("model", self.model), "model_digest": self.digest,
                "prompt_tokens": payload.get("prompt_eval_count"), "completion_tokens": payload.get("eval_count"),
                "latency_seconds": time.perf_counter() - started, "options": self.options}
