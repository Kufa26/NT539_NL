# Natural-language PromQL project

This repository contains a Linux telemetry lab, a Vietnamese NL-to-PromQL pipeline and a reproducible evaluator. The `datasetfnl` capture has been verified and the 100 development/test gold queries have been executed on its frozen snapshot.

Start with [the next-stage runbook](docs/NEXT_STAGE.md) and [the observed schema](data/SCHEMA.md). Existing captures can be reused; these steps do not collect another dataset.

Implementation evidence and measured results are indexed in [reports/datasetfnl](reports/datasetfnl/README.md). The [technical report](reports/datasetfnl/FINAL_REPORT.md), [demo script](docs/DEMO.md) and [slide source](docs/SLIDES.md) describe the current implementation and its limits.

The locked provisional test contains 480 results. Qwen 3B Full scored 16/80 (20%); B4b scored 19/80 (23.75%). Query generation still falls short of the proposal's accuracy goal. All archived scores were reproduced on replay with zero model calls; independent human gold review remains pending.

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

GitHub Actions runs these offline suites and question/shell checks on Python 3.10, 3.12 and 3.14. The CI jobs do not require the local capture, Docker or a model; live query verification uses the replay runbook.

The application uses `data/questions/development.jsonl` (20 questions) for few-shot examples and excludes the current question during development evaluation. `data/questions/test.jsonl` contains 80 technically checked, frozen test questions. Independent review by two team members remains pending, so model results before that review are provisional. The old catalog examples are retained as lab design examples and are not loaded by the application. See [`DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md) for the experimental protocol.
