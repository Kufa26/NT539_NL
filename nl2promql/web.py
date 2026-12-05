"""Minimal local-only web UI using the Python standard library."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
from urllib.parse import urlsplit

from .capture import load_capture
from .common import ROOT, timestamp, utc
from .executor import PrometheusClient
from .examples import select_examples
from .llm import OllamaClient
from .pipeline import ask
from .schema import SchemaRegistry


def _loopback(host):
    try:
        return socket.getaddrinfo(host, None)[0][4][0] in {"127.0.0.1", "::1"}
    except OSError:
        return False


def create_handler(registry, manifest, captured, prometheus_url, model_name):
    prometheus = PrometheusClient(prometheus_url)
    model = None
    if model_name:
        model = OllamaClient(model_name, os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
                             float(os.environ.get("OLLAMA_TIMEOUT", "120")))
        model.prometheus = prometheus
    frozen_time = timestamp(manifest.get("eval_time") or datetime.now(timezone.utc).timestamp())
    example_path = ROOT / "nl_lab/catalog/questions.examples.json"
    examples = select_examples(example_path, set(registry.available()), registry=registry)

    class Handler(BaseHTTPRequestHandler):
        server_version = "nl-promql-local/0.1"

        def log_message(self, format, *args):
            pass

        def reply(self, value, status=200, content_type="application/json; charset=utf-8"):
            body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in {"/", "/index.html"}:
                return self.reply((Path(__file__).parent / "web/index.html").read_bytes(), content_type="text/html; charset=utf-8")
            if self.path == "/api/status":
                return self.reply({"schema_status": "capture_verified" if captured else "catalog_unverified",
                                   "schema_version": registry.version, "metric_count": len(registry.available()),
                                   "prometheus_url": prometheus_url, "eval_time": frozen_time, "eval_time_utc": utc(frozen_time),
                                   "model_configured": bool(model)})
            return self.reply({"error": "Not found"}, 404)

        def do_POST(self):
            if self.path != "/api/ask":
                return self.reply({"error": "Not found"}, 404)
            origin = self.headers.get("Origin")
            parsed_origin = urlsplit(origin) if origin else None
            if parsed_origin and (parsed_origin.scheme not in {"http", "https"} or parsed_origin.hostname not in {"127.0.0.1", "localhost", "::1"}):
                return self.reply({"error": "Cross-origin requests are not supported"}, 403)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 16_384:
                    return self.reply({"error": "Request body must be 1-16384 bytes"}, 413)
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Request must be a JSON object")
                question, mode = body.get("question"), body.get("mode", "B2")
                if mode not in {"B2", "Full"}:
                    raise ValueError("Web UI supports modes B2 and Full")
                if mode == "Full" and model is None:
                    raise ValueError("Set NL_MODEL to a model already available in local Ollama")
                eval_time = frozen_time if body.get("eval_time") is None else timestamp(body["eval_time"])
                if captured and not manifest.get("start_time", 0) <= eval_time <= manifest.get("end_time", frozen_time):
                    raise ValueError("Evaluation time must fall inside the capture window")
                result = ask(question, eval_time, registry, mode=mode, model=model, prometheus=prometheus,
                             examples=examples if mode == "Full" else [], max_repairs=3)
                result["schema_status"] = "capture_verified" if captured else "catalog_unverified"
                # Keep the HTTP/UI response bounded; detailed sample vectors remain inside the execution result only.
                result["attempts"] = [{k: v for k, v in row.items() if k not in {"result"}} for row in result.get("attempts", [])]
                return self.reply(result, 200 if result["status"] == "success" else 422)
            except (ValueError, json.JSONDecodeError) as exc:
                return self.reply({"error": str(exc)}, 400)
            except Exception as exc:
                return self.reply({"error": str(exc)[:1000]}, 502)

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--capture-dir", default=os.environ.get("NL_CAPTURE_DIR"))
    parser.add_argument("--schema", default=os.environ.get("NL_SCHEMA", str(ROOT / "nl_lab/catalog/metrics.json")))
    parser.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9091"))
    parser.add_argument("--model", default=os.environ.get("NL_MODEL"))
    args = parser.parse_args(argv)
    if not _loopback(args.host):
        parser.error("For safety, the web server only binds to localhost/loopback")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be 1-65535")
    if args.capture_dir:
        registry, manifest = load_capture(args.capture_dir)
        captured = True
    else:
        registry, manifest, captured = SchemaRegistry.load(args.schema), {}, False
    server = ThreadingHTTPServer((args.host, args.port), create_handler(registry, manifest, captured,
                                                                        args.prometheus_url, args.model))
    print("Open http://%s:%s/ (Ctrl+C to stop). Schema is %s." %
          (args.host, args.port, "capture verified" if captured else "catalog unverified"), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
