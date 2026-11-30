from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from urllib.parse import parse_qs, urlparse

from labctl import Prometheus, export_raw, freeze_schema, request_json
from support import test_directory


class PrometheusFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        params = parse_qs(urlparse(self.path).query)
        query, timestamp = params["query"][0], float(params["time"][0])
        if "bad_query" in query:
            self.send_response(422)
            self.end_headers()
            self.wfile.write(b'{"status":"error","error":"invalid expression type"}')
            return
        milliseconds = int(query.rsplit("[", 1)[1].split("ms]", 1)[0])
        points = [[t, str(t * 2)] for t in [2, 7, 12, 17, 22, 27, 32] if timestamp - milliseconds / 1000 < t <= timestamp]
        body = {"status": "success", "data": {"resultType": "matrix", "result": [
            {"metric": {"__name__": "ifHCInOctets", "device": "R1", "ifName": "eth2", "ifIndex": "3"}, "values": points}]}}
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), PrometheusFixture)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.url = "http://127.0.0.1:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(timeout=2)

    def test_chunked_export_preserves_native_timestamps_without_resampling(self):
        with test_directory() as temporary:
            destination = Path(temporary) / "series.jsonl"
            result = export_raw(Prometheus(self.url), '{job="nl_lab"}', 0, 34, destination, chunk_seconds=15)
            rows = [json.loads(line) for line in destination.read_text().splitlines()]
        times = [point[0] for row in rows for point in row["values"]]
        self.assertEqual(times, [2, 7, 12, 17, 22, 27, 32])
        self.assertEqual(result["sample_count"], 7)
        self.assertEqual(len(result["series_coverage"]), 1)
        self.assertEqual(result["series_coverage"][0]["first_sample_at"], 2)

    def test_prometheus_rejection_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "HTTP 422"):
            request_json(self.url, "/api/v1/query", {"query": "bad_query", "time": 10})

    def test_schema_uses_observed_per_metric_labels(self):
        schema = {"metrics": [{"name": "ifInfo"}, {"name": "ifInErrors"}]}
        series = [{"__name__": "ifInfo", "device": "R1", "ifName": "eth1", "ifIndex": "8", "peer_device": "H1"}]
        frozen = freeze_schema(schema, series)
        self.assertTrue(frozen["metrics"][0]["observed_in_capture"])
        self.assertFalse(frozen["metrics"][1]["observed_in_capture"])
        self.assertEqual(frozen["metrics"][0]["label_values"]["device"], ["R1"])
        self.assertNotIn("H1", frozen["label_values"]["device"])


if __name__ == "__main__":
    unittest.main()
