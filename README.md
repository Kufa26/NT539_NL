# Natural-language PromQL project

This repository contains a reproducible Linux telemetry lab and the application work that can be completed before a real capture exists.

The lab is in [`nl_lab/`](nl_lab/README.md). It requires Docker Engine on Linux. It runs four router containers with SNMP agents, SNMP Exporter and Prometheus. The live TSDB stays in a Docker named volume; exported JSONL, logs, snapshots and replay copies are written under `nl_lab/runtime/` and ignored by Git. Captures should remain local or in a reviewed artifact store.

The NL-to-PromQL pipeline is in [`nl2promql/`](nl2promql/README.md). It has no mandatory third-party Python dependency:

```bash
python3 -m nl2promql schema
python3 -m nl2promql ask --mode B2 --no-execute \
  --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

`B2` is the deterministic rule/template baseline and can prepare a query before Prometheus is available. `Full`, `B3`, `B4a` and `B4b` use a locally installed Ollama model; they do not download models or send data to an external service automatically. A verified capture is required before evaluation or before treating schema labels and values as real observations.

Restore a capture to an isolated Prometheus with no scraping, then run the local UI:

```bash
python3 nl_lab/labctl.py replay --capture-dir nl_lab/runtime/<capture_id>
python3 -m nl2promql.web --capture-dir nl_lab/runtime/<capture_id> \
  --prometheus-url http://127.0.0.1:9091
# open http://127.0.0.1:8765/
```

The UI binds only to loopback. It exposes the capture's fixed `eval_time`, generated PromQL, answer, warnings and bounded repair history. It does not expose API keys.

Install the repository as an optional local package:

```bash
python3 -m pip install -e .
```

Run all offline tests from the repository root:

```bash
python3 -B -m unittest discover -s nl_lab/tests -v
python3 -B -m unittest discover -s nl2promql/tests -v
python3 -B -m unittest discover -s evaluation/tests -v
```

The 20 questions in `nl_lab/catalog/questions.examples.json` are explicitly marked as unreviewed development candidates. They are useful for prompt and schema development, but they are not the official 80-question test set or validated gold until two people review them against a frozen capture. See [`DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md) for the experimental protocol.
