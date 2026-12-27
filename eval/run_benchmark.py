"""Run reviewed blind and legacy regression questions through v4 modes."""
import argparse,csv,json,statistics,time
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from nl2promql.capture import load_capture
from nl2promql.executor import PrometheusClient
from nl2promql.llm import ModelError
from nl2promql_v4.pipeline import IntentOllamaClient,ask
from evaluation.exact_match import compare_results

SLOTS=("direction","operation","devices","interfaces","window_seconds","aggregation","group_by","operator","threshold","compare_direction","rank","k","unit","storage_descr","resource_index","time_aggregation","combine","storage_field","storage_free","exclude_interfaces","storage_descr_regex","status_join","nonzero_groups")
MODES=("v4 semantic","v4 hybrid","v4 hybrid_ft")
def load_json(path): return json.loads(path.read_text(encoding="utf-8-sig"))
def _valid_model_json(attempt):
    try:
        payload=json.loads(attempt.get("model_response",{}).get("content",""))
        from nl2promql_v4.intent import Intent
        Intent.from_json(payload)
        return True
    except (ValueError,TypeError,KeyError,json.JSONDecodeError):
        return False

def score_rows(rows, registry, manifest, client, model_names, execute):
    results=[]
    for row in rows:
        gold_intent=row.get("gold_intent") or {}; gold_query=row.get("gold_query","")
        if not gold_query: continue
        try: gold_result=client.query(gold_query,manifest["eval_time"]) if execute else None
        except Exception as exc: gold_result=None; gold_error=str(exc)
        for name,mode,model_key in (("v4 semantic","semantic",None),("v4 hybrid","hybrid","base"),("v4 hybrid_ft","hybrid_ft","ft")):
            model=None
            if model_key: model=IntentOllamaClient(model_names[model_key])
            started=time.perf_counter()
            try:
                prediction=ask(row["question"],manifest["eval_time"],registry,mode=mode,model=model,prometheus=client if execute else None,execute=execute)
                elapsed=time.perf_counter()-started
                actual=prediction.get("execution_result")
                ex=compare_results(gold_result,actual,float(row.get("epsilon_abs",1e-9))).matched if execute and gold_result is not None and actual is not None else None
                intent=prediction.get("intent") or {}; family_ok=intent.get("family")==gold_intent.get("family") if gold_intent else None
                slot_ok=[intent.get(k)==gold_intent.get(k) for k in SLOTS if k in gold_intent] if gold_intent else []
                expected_guard=(row.get("expected_decision")=="OUT_OF_SCHEMA")
                decision_ok=(prediction.get("status")=="needs_clarification") == expected_guard if row.get("expected_decision") in {"OUT_OF_SCHEMA","IN_SCHEMA"} else None
                results.append({"id":row["id"],"level":row.get("level"),"mode":name,"status":prediction.get("status"),"valid_json":(mode=="semantic" or any(_valid_model_json(a) for a in prediction.get("attempts",[]) if a.get("stage")=="interpret" and a.get("source")=="model_intent")),"family_acc":family_ok,"slot_correct":sum(slot_ok),"slot_total":len(slot_ok),"guard_acc":decision_ok,"EX":ex,"EX_unit":(ex and prediction.get("unit")==row.get("expected_unit")) if ex is not None else None,"model_calls":prediction.get("model_calls",0),"latency_seconds":elapsed,"query":prediction.get("query"),"gold_query":gold_query})
            except Exception as exc: results.append({"id":row["id"],"level":row.get("level"),"mode":name,"status":"PENDING_OR_FAILED","error":str(exc),"latency_seconds":time.perf_counter()-started})
    return results

def summarize(results):
    output={}
    for mode in MODES:
        subset=[r for r in results if r["mode"]==mode]; numeric=lambda key:[r[key] for r in subset if isinstance(r.get(key),(int,float)) and not isinstance(r.get(key),bool)]
        boolean_rate=lambda key: statistics.mean([float(r[key]) for r in subset if isinstance(r.get(key),bool)]) if any(isinstance(r.get(key),bool) for r in subset) else None
        output[mode]={"status":"MEASURED" if subset else "PENDING","cases":len(subset),"Valid JSON Rate":boolean_rate("valid_json"),"Metric/Family Acc":statistics.mean(numeric("family_acc")) if numeric("family_acc") else None,"Slot Acc":sum(r.get("slot_correct",0) for r in subset)/sum(r.get("slot_total",0) for r in subset) if sum(r.get("slot_total",0) for r in subset) else None,"EX":boolean_rate("EX"),"EX + unit":boolean_rate("EX_unit"),"Guard Accuracy":boolean_rate("guard_acc"),"model_calls":sum(r.get("model_calls",0) for r in subset),"latency_mean_seconds":statistics.mean(numeric("latency_seconds")) if numeric("latency_seconds") else None}
    output["v1 Full"]={"status":"PENDING","note":"Use the locked v1 evaluator. This runner does not regenerate or relabel historical v1 outputs."}
    return output

def main():
    p=argparse.ArgumentParser(); p.add_argument("--blind",default="eval/blind_test_pending_review.json"); p.add_argument("--regression",action="store_true"); p.add_argument("--capture-dir",default="nl_lab/runtime/datasetfnl"); p.add_argument("--prometheus-url",default="http://127.0.0.1:9091"); p.add_argument("--model",default="qwen2.5:3b-instruct-q4_k_m"); p.add_argument("--model-ft",default="nt539-intent-qwen25-3b-ft"); p.add_argument("--output-dir",default="eval/results"); p.add_argument("--no-execute",action="store_true"); a=p.parse_args()
    rows=load_json(ROOT/a.blind); all_done=all(r.get("reviewer_1","").strip() and r.get("reviewer_2","").strip() and r.get("gold_query","").strip() and r.get("expected_decision") in {"OUT_OF_SCHEMA","IN_SCHEMA"} for r in rows)
    out=ROOT/a.output_dir; out.mkdir(parents=True,exist_ok=True)
    if not all_done:
        result={"status":"PENDING_HUMAN_DUAL_REVIEW","blind_items":len(rows),"reviewed_items":sum(bool(r.get("reviewer_1","").strip() and r.get("reviewer_2","").strip() and r.get("gold_query","").strip() and r.get("expected_decision") in {"OUT_OF_SCHEMA","IN_SCHEMA"}) for r in rows),"modes":summarize([]),"model":a.model,"model_ft":a.model_ft,"note":"No blind scores are computed before both reviewers complete the independent gold review."}
        (out/"benchmark_pending.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); print(json.dumps(result,ensure_ascii=False,indent=2)); return
    try: registry,manifest=load_capture(ROOT/a.capture_dir)
    except Exception as exc: print(json.dumps({"status":"PENDING_CAPTURE","error":str(exc)},ensure_ascii=False)); return
    client=PrometheusClient(a.prometheus_url); execute=not a.no_execute
    model_names={"base":a.model,"ft":a.model_ft}
    try: results=score_rows(rows,registry,manifest,client,model_names,execute)
    except Exception as exc: print(json.dumps({"status":"PENDING_RUNTIME","error":str(exc)},ensure_ascii=False)); return
    result={"status":"MEASURED","blind_items":len(rows),"schema_sha256":registry.digest,"eval_time":manifest["eval_time"],"execute":execute,"modes":summarize(results),"by_level":{level:summarize([r for r in results if r.get("level")==level]) for level in ("L1","L2","L3","L4","L5")}}
    (out/"benchmark_results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); (out/"benchmark_predictions.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in results),encoding="utf-8")
    with (out/"benchmark_results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        cols=sorted({k for row in results for k in row}); w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(results)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()



