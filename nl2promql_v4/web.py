"""Local Windows web interface for schema-bound semantic/hybrid v4 queries."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
from urllib.parse import urlsplit

from nl2promql.common import utc
from nl2promql.executor import PrometheusClient

from . import __version__
from .cli import evaluation_time, load_context
from .pipeline import IntentOllamaClient, ask


def create_handler(registry, manifest, captured, prometheus_url, model_name=None, model_ft_name=None):
    fixed_time = evaluation_time(None, manifest)
    effective_ft_model = model_ft_name if model_ft_name is not None else model_name

    class Handler(BaseHTTPRequestHandler):
        server_version = "nl-promql-v4/" + __version__

        def log_message(self, format, *args):
            pass

        def reply(self, value, status=200, content_type="application/json; charset=utf-8"):
            body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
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
                return self.reply({"engine_version": __version__, "schema_status": "capture_verified" if captured else "catalog_unverified",
                                   "schema_version": registry.version, "metric_count": len(registry.available()),
                                   "prometheus_url": prometheus_url, "eval_time": fixed_time, "eval_time_utc": utc(fixed_time),
                                   "model_configured": bool(model_name), "model_name": model_name,
                                   "model_ft_configured": bool(effective_ft_model), "model_ft_name": effective_ft_model,
                                   "default_mode": "semantic"})
            return self.reply({"error": "Not found"}, 404)

        def do_POST(self):
            if self.path != "/api/ask":
                return self.reply({"error": "Not found"}, 404)
            origin = self.headers.get("Origin")
            parsed = urlsplit(origin) if origin else None
            if parsed and (parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}):
                # Windows can reset a connection closed with an unread POST
                # body before the browser receives its 403 response. Consume
                # only a bounded, declared body; never parse or execute it.
                self.close_connection = True
                try:
                    denied_length = int(self.headers.get("Content-Length", "0"))
                    if 0 < denied_length <= 20000:
                        self.connection.settimeout(3)
                        self.rfile.read(denied_length)
                except (ValueError, OSError):
                    pass
                return self.reply({"error": "Cross-origin requests are not supported"}, 403)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 20000:
                    raise ValueError("Request body must contain 1-20000 bytes")
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("Request must be a JSON object")
                mode = body.get("mode", "semantic")
                selected_model = effective_ft_model if mode == "hybrid_ft" else model_name
                model = IntentOllamaClient(selected_model, os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")) if mode in {"hybrid", "hybrid_ft"} and selected_model else None
                # A client per request avoids sharing mutable warning state between browser requests.
                result = ask(body.get("question"), evaluation_time(body.get("eval_time"), manifest), registry,
                             mode=mode, model=model, prometheus=PrometheusClient(prometheus_url))
                result["schema_status"] = "capture_verified" if captured else "catalog_unverified"
                if (result.get("execution_result") or {}).get("resultType") == "vector":
                    result["execution_result"] = {**result["execution_result"],
                                                  "result": result["execution_result"]["result"][:100]}
                return self.reply(result, 200 if result["status"] == "success" else 422)
            except (ValueError, UnicodeDecodeError) as exc:
                return self.reply({"error": str(exc)}, 400)
            except Exception as exc:
                return self.reply({"error": str(exc)[:1000]}, 502)

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--capture-dir", default=os.environ.get("NL_CAPTURE_DIR"))
    parser.add_argument("--schema")
    parser.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9091"))
    parser.add_argument("--model", default=os.environ.get("NL_MODEL"))
    parser.add_argument("--model-ft", default=os.environ.get("NL_MODEL_FT"))
    args = parser.parse_args(argv)
    try:
        addresses = socket.getaddrinfo(args.host, None)
        if not addresses or any(item[4][0] not in {"127.0.0.1", "::1"} for item in addresses):
            parser.error("Web interface only binds to localhost/loopback")
        if not 1 <= args.port <= 65535:
            parser.error("Port must be 1-65535")
        registry, manifest, captured = load_context(args.capture_dir, args.schema)
        server = ThreadingHTTPServer((args.host, args.port), create_handler(registry, manifest, captured, args.prometheus_url, args.model, args.model_ft))
        print("Open http://%s:%s/ - v4 semantic default (Ctrl+C to stop)." % (args.host, args.port), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
