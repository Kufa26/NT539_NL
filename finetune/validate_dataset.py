"""Validate Qwen chat JSONL against the real v4 intent, compiler and schema guard."""
import json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from nl2promql.schema import SchemaRegistry
from nl2promql_v4.intent import INTENT_SCHEMA, Intent, interpret
from nl2promql_v4.compiler import compile_intent
from nl2promql.validation import validate_query
REGISTRY=SchemaRegistry.load(ROOT/"data/schema.datasetfnl.json")

def validate(path):
    errors=[]; count=0
    for line_no,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
        if not line.strip(): continue
        count+=1
        try:
            row=json.loads(line); messages=row["messages"]
            if [m.get("role") for m in messages] != ["system","user","assistant"]: raise ValueError("expected system/user/assistant messages")
            question=messages[1]["content"]; value=json.loads(messages[2]["content"])
            intent=Intent.from_json(value); semantic=interpret(question,REGISTRY)
            expected={k:semantic.as_json()[k] for k in INTENT_SCHEMA["required"]}
            actual={k:intent.as_json()[k] for k in INTENT_SCHEMA["required"]}
            if actual!=expected: raise ValueError("target differs from semantic-v4 intent")
            if intent.needs_clarification:
                if not intent.message: raise ValueError("guard target missing message")
            else:
                generation=compile_intent(intent,REGISTRY)
                if generation.needs_clarification: raise ValueError("compiler requested clarification")
                issues=validate_query(generation.query,REGISTRY)
                if issues: raise ValueError("validator rejected query: "+issues[0].message)
        except Exception as exc: errors.append({"line":line_no,"error":str(exc)})
    return {"file":str(path),"count":count,"valid":not errors,"errors":errors[:100]}
if __name__=="__main__":
    results=[validate(Path(p)) for p in sys.argv[1:]] or [validate(ROOT/"finetune/data/train.jsonl"),validate(ROOT/"finetune/data/val.jsonl")]
    print(json.dumps({"schema_sha256":REGISTRY.digest,"results":results},ensure_ascii=False,indent=2))
    raise SystemExit(0 if all(r["valid"] for r in results) else 1)





