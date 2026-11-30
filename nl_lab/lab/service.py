"""Topology, collector, cached exporter and scenario control in one Linux container."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time

from .common import ROOT, event, json_logger, load_json
from .metrics import CATALOG, Sample, container_samples, interface_samples, parse_ping, render
from .scenarios import PROFILES, SCENARIOS, ScenarioManager
from .topology import Network


class Collector:
    def __init__(self, network, network_lock, data_dir, manager):
        self.network, self.network_lock = network, network_lock
        self.manager = manager
        self.interval = float(os.getenv("LAB_SAMPLE_INTERVAL", "5"))
        self.logger = json_logger("samples", data_dir / "samples.jsonl")
        self.lock = threading.Lock()
        self.samples, self.errors, self.timestamp = [], [], 0

    def collect(self):
        started = time.time()
        samples, errors = [], []
        with self.network_lock:
            for device in self.network.config["routers"]:
                success = True
                try:
                    links = {link["ifname"]: link for link in self.network.links(device)}
                    for (node, iface), item in self.network.inventory.items():
                        if node == device:
                            samples.extend(interface_samples(item, links[iface], self.network.qdiscs(node, iface)))
                except Exception as exc:
                    success = False
                    errors.append({"device": device, "error": str(exc)})
                samples.append(Sample("lab_device_collection_success", {"device": device}, int(success)))
        probe = self.network.config["probe"]
        try:
            result = self.network.execute(probe["source"], "ping", "-n", "-c", str(probe["count"]),
                                          "-i", "0.2", "-W", "1", "-w", "4", probe["address"],
                                          check=False, timeout=6)
            if result.returncode not in (0, 1):
                raise RuntimeError(result.stderr or result.stdout)
            measurement = parse_ping(result.stdout)
            labels = {"source_device": probe["source"], "target_device": probe["target"]}
            samples.extend([Sample("lab_probe_packet_loss_ratio", labels, measurement["loss_ratio"]),
                            Sample("lab_probe_success", labels, measurement["success"])])
            if "rtt_seconds" in measurement:
                samples.append(Sample("lab_probe_rtt_seconds", labels, measurement["rtt_seconds"]))
            samples.append(Sample("lab_probe_collection_success", {}, 1))
        except Exception as exc:
            samples.append(Sample("lab_probe_collection_success", {}, 0))
            errors.append({"probe": "H1-H2", "error": str(exc)})
        try:
            samples.extend(container_samples())
        except Exception as exc:
            errors.append({"resource": "cgroup", "error": str(exc)})
        timestamp = time.time()
        samples.extend([Sample("lab_sample_timestamp_seconds", {}, timestamp),
                        Sample("lab_collection_duration_seconds", {}, timestamp - started)])
        # Validate before replacing the cached export; a collector bug must not expose partial text.
        render(samples)
        with self.lock:
            self.samples, self.errors, self.timestamp = samples, errors, timestamp
        state = self.manager.status()
        event(self.logger, "sample", collected_at=timestamp, run_id=state.get("run_id"),
              phase=state.get("current_phase"), samples=[s.as_dict() for s in samples], errors=errors)

    def cached(self):
        with self.lock:
            return list(self.samples), list(self.errors), self.timestamp

    def loop(self, stop):
        while not stop.is_set():
            started = time.monotonic()
            try:
                self.collect()
            except Exception as exc:
                event(self.logger, "collector_error", error=str(exc))
            stop.wait(max(0.1, self.interval - (time.monotonic() - started)))


def schema_document(collector, network):
    samples, errors, timestamp = collector.cached()
    observed, values = set(), {}
    for sample in samples:
        observed.add(sample.name)
        for key, value in sample.labels.items():
            values.setdefault(key, set()).add(value)
    document = json.loads(json.dumps(CATALOG))
    for spec in document["metrics"]:
        spec["observed"] = spec["name"] in observed
    document.update({"observed_at": timestamp, "label_values": {k: sorted(v) for k, v in values.items()},
                     "topology": network.config, "collection_errors": errors})
    return document


def handler_for(collector, manager, network):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, value, status=200, content_type="application/json; charset=utf-8"):
            body = value.encode("utf-8") if isinstance(value, str) else json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            samples, errors, timestamp = collector.cached()
            fresh = timestamp > 0 and time.time() - timestamp < max(15, 3 * collector.interval)
            if self.path == "/metrics":
                return self.reply(render(samples) if fresh else "Collector has no fresh data\n",
                                  200 if fresh else 503, "text/plain; version=0.0.4; charset=utf-8")
            if self.path == "/health":
                devices_ok = sum(s.value for s in samples if s.name == "lab_device_collection_success") == len(network.config["routers"])
                return self.reply({"fresh": fresh, "devices_ok": devices_ok, "errors": errors}, 200 if fresh and devices_ok else 503)
            if self.path == "/schema":
                return self.reply(schema_document(collector, network))
            if self.path == "/status":
                return self.reply(manager.status())
            if self.path == "/scenarios":
                return self.reply({"scenarios": sorted(SCENARIOS), "profiles": PROFILES})
            return self.reply({"error": "Not found"}, 404)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 8192:
                    raise ValueError("Invalid request size")
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object")
                if self.path == "/run":
                    return self.reply(manager.submit(body), 202)
                if self.path == "/cancel":
                    manager.cancel()
                    return self.reply({"status": "cancellation_requested"}, 202)
                return self.reply({"error": "Not found"}, 404)
            except (ValueError, TypeError, FileExistsError) as exc:
                self.reply({"error": str(exc)}, 400)
            except RuntimeError as exc:
                self.reply({"error": str(exc)}, 409)
    return Handler


def main():
    data_dir = Path("/data")
    data_dir.mkdir(parents=True, exist_ok=True)
    logger = json_logger("events", data_dir / "events.jsonl")
    network = Network(load_json(ROOT / "config" / "topology.json"))
    stop, network_lock = threading.Event(), threading.Lock()
    manager = ScenarioManager(network, network_lock, data_dir, logger)
    server, iperf_server, worker = None, None, None
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        network.setup()
        iperf_server = network.spawn("H2", ["iperf3", "-4", "-s"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.2)
        if iperf_server.poll() is not None:
            raise RuntimeError("iperf3 server did not start")
        collector = Collector(network, network_lock, data_dir, manager)
        worker = threading.Thread(target=collector.loop, args=(stop,), daemon=True)
        worker.start()
        server = ThreadingHTTPServer(("0.0.0.0", 8000), handler_for(collector, manager, network))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        event(logger, "lab_started", topology_version=network.config["version"])
        while not stop.wait(1):
            if iperf_server.poll() is not None:
                raise RuntimeError("iperf3 server exited unexpectedly")
    finally:
        stop.set()
        manager.cancel()
        if manager.thread:
            manager.thread.join(timeout=10)
        if server:
            server.shutdown()
            server.server_close()
        if worker:
            worker.join(timeout=8)
        if iperf_server and iperf_server.poll() is None:
            iperf_server.terminate()
            iperf_server.wait(timeout=3)
        network.close()
        event(logger, "lab_stopped")


if __name__ == "__main__":
    main()
