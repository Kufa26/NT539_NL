"""Evaluate base and QLoRA adapters on the fixed validation set."""
import argparse,json,sys
from pathlib import Path
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM,AutoTokenizer,BitsAndBytesConfig
from datasets import Dataset

def read(path): return [json.loads(x) for x in Path(path).read_text(encoding="utf-8-sig").splitlines() if x.strip()]
def load_model(name,adapter,tokenizer):
    quant=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type="nf4",bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.float16)
    model=AutoModelForCausalLM.from_pretrained(name,quantization_config=quant,device_map="auto")
    if adapter: model=PeftModel.from_pretrained(model,adapter)
    model.eval(); return model

def predict(model,tokenizer,row):
    prompt=tokenizer.apply_chat_template(row["messages"][:2],tokenize=False,add_generation_prompt=True)
    ids=tokenizer(prompt,return_tensors="pt").to(model.device)
    with torch.inference_mode(): output=model.generate(**ids,max_new_tokens=512,do_sample=False,pad_token_id=tokenizer.eos_token_id)
    return tokenizer.decode(output[0,ids["input_ids"].shape[1]:],skip_special_tokens=True).strip()
def score(model,tokenizer,rows):
    valid=family=guard=slot=slots=0
    fields=["direction","operation","devices","interfaces","window_seconds","aggregation","group_by","operator","threshold","compare_direction","rank","k","unit","storage_descr","resource_index","time_aggregation","combine","storage_field","storage_free","exclude_interfaces","storage_descr_regex","status_join","nonzero_groups"]
    for row in rows:
        expected=json.loads(row["messages"][2]["content"]); raw=predict(model,tokenizer,row)
        try: got=json.loads(raw); valid+=1
        except Exception: continue
        family+=got.get("family")==expected.get("family"); guard+=got.get("needs_clarification")==expected.get("needs_clarification")
        for key in fields:
            slots+=1; slot+=got.get(key)==expected.get(key)
    n=len(rows)
    return {"examples":n,"Valid JSON Rate":valid/n if n else None,"Exact Metric/Family Acc":family/n if n else None,"Slot Acc":slot/slots if slots else None,"Guard Acc":guard/n if n else None}
def main():
    p=argparse.ArgumentParser(); p.add_argument("--val",default="finetune/data/val.jsonl"); p.add_argument("--base",default="Qwen/Qwen2.5-3B-Instruct"); p.add_argument("--adapter",required=True); p.add_argument("--output",default="finetune/output/base_vs_qlora.json"); a=p.parse_args()
    rows=read(a.val); tok=AutoTokenizer.from_pretrained(a.base)
    base=load_model(a.base,None,tok); base_score=score(base,tok,rows); del base; torch.cuda.empty_cache()
    ft=load_model(a.base,a.adapter,tok); ft_score=score(ft,tok,rows)
    result={"base_model":a.base,"base":base_score,"qlora":ft_score,"status":"COMPLETED"}; Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8"); print(json.dumps(result,indent=2))
if __name__=="__main__": main()
