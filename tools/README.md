# Offline preparation tools

`validate_questions.py` checks the question JSONL contract and split/level counts. It does not validate a gold query's meaning; that requires a frozen capture and independent review:

```bash
python3 tools/validate_questions.py data/questions/development.jsonl
```
