from http.server import ThreadingHTTPServer
import json
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from nl2promql.common import ROOT
from nl2promql.schema import SchemaRegistry
from nl2promql_v4.web import create_handler


class WebContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")
        manifest = {"eval_time": 1796617999.0658598, "start_time": 1796610000, "end_time": 1796618000}
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(registry, manifest, True, "http://127.0.0.1:1"))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, path, body=None, origin=None):
        encoded = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(self.base + path, data=encoded, headers={"Content-Type": "application/json"})
        if origin:
            request.add_header("Origin", origin)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read())

    def test_status_identifies_v4_semantic_default(self):
        status, body = self.request("/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["engine_version"], "4.0.0")
        self.assertEqual(body["default_mode"], "semantic")
        self.assertFalse(body["model_configured"])

    def test_index_serves_expected_controls(self):
        with urlopen(self.base + "/", timeout=5) as response:
            self.assertEqual(response.status, 200)
            html = response.read().decode("utf-8")
        self.assertIn("Ctrl+Enter", html)
        self.assertIn("nguồn:", html)
        self.assertIn('value="hybrid_ft"', html)

    def test_clarification_is_valid_json_without_execution_result(self):
        status, body = self.request("/api/ask", {"question": "Độ trễ ping từ R1 tới R3 là bao nhiêu ms?"})
        self.assertEqual(status, 422)
        self.assertEqual(body["status"], "needs_clarification")
        self.assertEqual(body["query"], "")
        self.assertEqual(body["model_calls"], 0)

    def test_service_error_returns_pipeline_error(self):
        status, body = self.request("/api/ask", {"question": "R1 eth1 operational status"})
        self.assertEqual(status, 422)
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"]["category"], "connection_error")

    def test_nonobject_request_rejected(self):
        status, body = self.request("/api/ask", ["invalid"])
        self.assertEqual(status, 400)
        self.assertIn("JSON object", body["error"])

    def test_external_browser_origin_rejected(self):
        status, body = self.request("/api/ask", {"question": "R1 status"}, "https://example.com")
        self.assertEqual(status, 403)

    def test_capture_time_outside_recorded_window_rejected(self):
        status, body = self.request("/api/ask", {"question": "R1 status", "eval_time": 1})
        self.assertEqual(status, 400)
        self.assertIn("capture window", body["error"])

    def test_alternate_inside_capture_time_rejected(self):
        status, body = self.request("/api/ask", {"question": "R1 status", "eval_time": 1796617900})
        self.assertEqual(status, 400)
        self.assertIn("fixed manifest", body["error"])


class DualModelWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")
        manifest = {"eval_time": 1796617999.0658598, "start_time": 1796610000, "end_time": 1796618000}
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            create_handler(registry, manifest, True, "http://127.0.0.1:1", "base-model", "ft-model"),
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_status_and_routing_separate_base_and_ft_models(self):
        with urlopen(self.base + "/api/status", timeout=5) as response:
            status = json.loads(response.read())
        self.assertTrue(status["model_configured"])
        self.assertEqual(status["model_name"], "base-model")
        self.assertTrue(status["model_ft_configured"])
        self.assertEqual(status["model_ft_name"], "ft-model")
        captured_models = []

        def fake_client(model_name, _url):
            captured_models.append(model_name)
            return object()

        with patch("nl2promql_v4.web.IntentOllamaClient", side_effect=fake_client), patch(
            "nl2promql_v4.web.ask", return_value={"status": "needs_clarification", "answer": {"message": "ok"}}
        ):
            for mode in ("hybrid", "hybrid_ft", "semantic"):
                request = Request(
                    self.base + "/api/ask",
                    data=json.dumps({"question": "cau hoi test", "mode": mode}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                try:
                    response = urlopen(request, timeout=5)
                except HTTPError as exc:
                    response = exc
                with response:
                    self.assertEqual(response.status, 422)
        self.assertEqual(captured_models, ["base-model", "ft-model"])


if __name__ == "__main__":
    unittest.main()
