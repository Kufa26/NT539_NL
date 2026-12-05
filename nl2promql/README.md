# NL → PromQL pipeline

This package converts a Vietnamese monitoring question into a structured PromQL candidate, validates it against a schema, executes it at one fixed time and renders an evidence-bound Vietnamese answer. The pipeline supports:

- `B1`: model without schema;
- `B2`: deterministic rules/templates, no model;
- `B3`: selected schema + development examples, no repair;
- `B4a`: selected schema + repair, no examples;
- `B4b`: full schema + examples + repair;
- `Full`: selected schema + examples + repair.

The repair budget is at most three corrections after the first candidate. A schema rejection or repairable Prometheus parse/execution error can trigger a correction. Connection errors, service failures and legitimate empty results are returned without changing the question's meaning.

## Before a capture

Use the catalog only to develop the pipeline:

```bash
python3 -m nl2promql schema
python3 -m nl2promql ask --mode B2 --no-execute \
  --question 'Tốc độ gửi trung bình 5 phút qua của eth2 trên R1 là bao nhiêu bit mỗi giây?'
```

To prepare a candidate offline, add `--no-execute`. The output is `generated_unexecuted` and contains no fabricated metric value:

```bash
python3 -m nl2promql ask --mode B2 --no-execute \
  --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

The output is explicitly marked `catalog_unverified`. B2 prepares a query and requires Prometheus only when it needs actual data; a failed connection does not fabricate a result.

## With a verified capture

`nl_lab/labctl.py capture` writes `manifest.json`, native samples and a frozen `schema.json` obtained from Prometheus SNMP series/metadata. The application checks that the capture is complete, passed collection checks, contains observed series and that the schema hash matches the manifest:

```bash
python3 -m nl2promql schema \
  --capture-dir nl_lab/runtime/<capture_id>
python3 nl_lab/labctl.py replay --capture-dir nl_lab/runtime/<capture_id>
python3 -m nl2promql ask --mode B2 \
  --capture-dir nl_lab/runtime/<capture_id> \
  --prometheus-url http://127.0.0.1:9091 \
  --question 'Những interface nào trong lab không ở trạng thái up?'
```

The lab scrapes on port 9090; snapshot replay serves on port 9091 with scraping disabled. The application defaults to 9091. Every query uses the capture's fixed evaluation time unless another time within the capture is deliberately supplied. A one-hour query at an earlier time still needs a full preceding hour of samples.

## Local model

The only model adapter currently included is Ollama. Install and start Ollama separately, install a model yourself, then set `NL_MODEL` or pass `--model`:

```bash
export NL_MODEL='your-installed-model'
python3 -m nl2promql ask --mode Full \
  --capture-dir nl_lab/runtime/<capture_id> \
  --question 'Tải CPU của các router là bao nhiêu phần trăm?'
```

The adapter records model name, available digest, fixed seed/options, prompt hash, token counts when Ollama supplies them and latency. It does not manage model installation. If no model is configured, use B2 or receive a clear configuration error.

## Evaluation

The evaluator needs JSONL rows with `id`, `level`, `question` and `gold_query`; optional `epsilon_abs` is the absolute tolerance for that unit. Gold queries must be reviewed and executable on the frozen capture. Use the benchmark only after the 20 development questions have been reviewed and the 80 test questions have been locked:

```bash
python3 -m nl2promql evaluate \
  --capture-dir nl_lab/runtime/<capture_id> \
  --input data/questions/test.jsonl \
  --output-dir nl_lab/runtime/evaluation/main_01 \
  --modes B1 B2 B3 B4a B4b Full \
  --model your-installed-model
```

Outputs contain one JSONL file per configuration, `summary.json`, and `run_manifest.json`. The summary reports initial and final EX, results by L1–L5, query errors, repair rescues, corruption after repair, mean/p95 latency and error categories. Empty vectors are valid comparisons; metric `__name__` is ignored for vector identity while every other label must match. The evaluator uses the capture's fixed time and records schema/capture/input hashes.

Do not put a live API key, private prompt, unreviewed capture or large TSDB in Git. Keep the capture local until it has been reviewed; publish a reviewed bundle through Git LFS or a release artifact if the team needs to share it.
