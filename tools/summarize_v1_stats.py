"""Summarize existing v1 generation logs without inventing missing mode records."""
import json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LOG=ROOT/"nl_lab/runtime/development_v1"
MODES=("B1","B2","B3","B4a","B4b","Full")
def read_json(path):
    try:return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError,json.JSONDecodeError):return None
def read_lines(path):
    if not path.exists(): return []
    out=[]
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try: out.append(json.loads(line))
        except json.JSONDecodeError: pass
    return out
def syntax_failure(rows):
    query=rows.get("predicted_query") or ""
    return rows.get("error",{}).get("category")=="parse_error" or "parse_error" in str(rows.get("error",{}))

def main():
    summary=read_json(LOG/"summary.json") or {}; output={"model":"qwen2.5:3b-instruct-q4_k_m","source":"nl_lab/runtime/development_v1/summary.json and mode JSONL files","scope":"development-only historical records","modes":{}}
    for mode in MODES:
        rows=read_lines(LOG/(mode+".jsonl")); saved=summary.get("modes",{}).get(mode)
        if saved is None and not rows:
            output["modes"][mode]={"status":"PENDING","reason":"No per-mode log found in repository"}; continue
        status=saved or {}; output["modes"][mode]={"status":"MEASURED_SUMMARY" if saved else "LOG_ONLY","n":status.get("total",len(rows)),"parse_error_rate_before":status.get("initial_parse_error_rate"),"parse_error_rate_after":status.get("final_parse_error_rate"),"repairs_mean":status.get("repairs_mean"),"latency_mean_seconds":status.get("latency_mean_seconds"),"repair_success_rate":None,"repair_success_rate_note":"PENDING: existing aggregate does not distinguish syntactic repair success from EX rescue; inspect raw attempt records.","initial_syntax_unassessed":status.get("initial_syntax_unassessed"),"final_syntax_unassessed":status.get("final_syntax_unassessed"),"error_categories":status.get("errors",{})}
        # The locked test summary is authoritative for reported historical values.
    test=read_json(ROOT/"reports/test/summary.json") or {}
    signals=read_json(ROOT/"reports/test_error_signals.json") or {}
    for mode,stats in test.get("modes",{}).items():
        item=output["modes"].setdefault(mode,{})
        item.update({"test_n":stats.get("total"),"test_parse_error_rate_before":stats.get("initial_parse_error_rate"),"test_parse_error_rate_after":stats.get("final_parse_error_rate"),"test_repairs_mean":stats.get("repairs_mean"),"test_latency_mean_seconds":stats.get("latency_mean_seconds"),"test_repair_rescued_ex":stats.get("rescued"),"test_final_ex_count":stats.get("matched"),"test_unit_correct_count":stats.get("answer_matched_with_unit")})
    for mode,stats in signals.get("modes",{}).items():
        item=output["modes"].setdefault(mode,{})
        structural=stats.get("structural_signals",{})
        item["test_structural_signals_not_human_labels"]={"metric_family":structural.get("different_metrics"),"selector_labels_scope":structural.get("different_selectors"),"functions_windows":(structural.get("different_calls",0)+structural.get("different_windows",0)),"aggregation_grouping":(structural.get("different_aggregations",0)+structural.get("different_groups",0))}
        item["test_pipeline_errors"] = stats.get("pipeline_error_categories",{})
    output["mode_definitions"]={"B1":"LLM zero-shot, no schema or examples","B2":"deterministic template, no LLM","B3":"LLM with selected schema and few-shot, no repair","B4a":"selected schema, no few-shot, repair enabled","B4b":"full schema and few-shot, repair enabled","Full":"selected schema plus few-shot and repair"}
    target=ROOT/"reports/v1_missing_stats.json"; target.write_text(json.dumps(output,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); print(json.dumps(output,ensure_ascii=False,indent=2))
if __name__=="__main__":main()


