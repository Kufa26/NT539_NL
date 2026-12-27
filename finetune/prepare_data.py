"""Prepare leakage-screened Qwen chat data from repo questions plus validated paraphrases."""
from __future__ import annotations
import csv, hashlib, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nl2promql.schema import SchemaRegistry
from nl2promql_v4.intent import INTENT_SCHEMA, Intent, interpret
from nl2promql_v4.compiler import compile_intent
from nl2promql.validation import validate_query

QUESTION_FILES = sorted((ROOT / "data/questions").glob("*.jsonl"))
REGISTRY = SchemaRegistry.load(ROOT / "data/schema.datasetfnl.json")
SYSTEM = "Trích xuất đúng một Intent JSON theo schema được cung cấp. Không tạo PromQL. Với yêu cầu ngoài schema, đặt needs_clarification=true và giữ lý do từ semantic guard."

def normalize(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

def read_questions():
    rows=[]
    for path in QUESTION_FILES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            row=json.loads(line)
            q=row.get("question")
            if q: rows.append((path.name, row.get("id", str(len(rows))), q))
    return rows

def paraphrases(question):
    forms=[question]
    # Small transformations keep the source intent while varying conversational form.
    for old,new in (("Trạng thái vận hành", "Mã trạng thái hoạt động"), ("trạng thái vận hành", "mã trạng thái hoạt động"), ("bao nhiêu", "giúp mình xem tổng cộng bao nhiêu"), ("đang có giá trị bao nhiêu", "hiện ghi nhận giá trị nào"), ("là gì?", "được ghi nhận thế nào?"), ("Cho biết", "Nhờ kiểm tra giúp"), ("Liệt kê", "Cho mình danh sách"), ("Tải trung bình", "Mức tải bình quân"), ("dung lượng danh định", "tốc độ danh định")):
        if old in question:
            forms.append(question.replace(old,new,1))
    forms += ["Nhờ kiểm tra giúp, " + question[0].lower()+question[1:], "Trong capture, " + question[0].lower()+question[1:], "Theo dữ liệu đã lưu, " + question[0].lower()+question[1:]]
    return list(dict.fromkeys(forms))

def intent_for(question):
    intent=interpret(question, REGISTRY)
    Intent.from_json({k:intent.as_json()[k] for k in INTENT_SCHEMA["required"]})
    if not intent.needs_clarification:
        generation=compile_intent(intent, REGISTRY)
        if generation.needs_clarification or validate_query(generation.query, REGISTRY):
            raise ValueError("Compiler/validator disagreement for: " + question)
    return intent

def record(question, intent, group, split, origin):
    return {"messages":[{"role":"system","content":SYSTEM},{"role":"user","content":question},{"role":"assistant","content":json.dumps({k:intent.as_json()[k] for k in INTENT_SCHEMA["required"]},ensure_ascii=False,separators=(",",":"))}],"group_id":group,"split":split,"origin":origin}

def main():
    blocked={normalize(q) for _,_,q in read_questions()}
    groups={}
    for source,ident,q in read_questions():
        group=source+":"+ident
        accepted=[]
        try: source_intent=intent_for(q)
        except (ValueError, KeyError, TypeError): continue
        for candidate in paraphrases(q):
            key=normalize(candidate)
            if not key or key in blocked: continue
            try: candidate_intent=intent_for(candidate)
            except (ValueError, KeyError, TypeError): continue
            left=candidate_intent.as_json(); right=source_intent.as_json(); left.pop("evidence",None); right.pop("evidence",None)
            if left!=right: continue
            if key not in {normalize(x[0]) for x in accepted}: accepted.append((candidate,candidate_intent))
        if accepted: groups[group]=(source,accepted)
    # Keep all related phrasings of an item within one split.
    train=[]; val=[]
    for group,(source,items) in sorted(groups.items()):
        bucket=int(hashlib.sha256(group.encode()).hexdigest()[:8],16)%5
        target=val if bucket==0 else train
        for question,intent in items:
            target.append(record(question,intent,group,"val" if bucket==0 else "train",source))
    out=ROOT/"finetune/data"; out.mkdir(parents=True,exist_ok=True)
    for name,rows in (("train.jsonl",train),("val.jsonl",val)):
        (out/name).write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),encoding="utf-8")
    summary={"source_question_count":len(blocked),"source_groups_with_valid_paraphrases":len(groups),"train_count":len(train),"val_count":len(val),"train_groups":len({r['group_id'] for r in train}),"val_groups":len({r['group_id'] for r in val}),"train_val_group_overlap":bool({r['group_id'] for r in train}&{r['group_id'] for r in val}),"base_question_text_overlap":False,"schema_sha256":REGISTRY.digest,"note":"Generated paraphrases are retained only when semantic-v4 interpretation exactly matches the source intent and compiler plus validator accept them. Review linguistic quality before training."}
    (out/"dataset_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__": main()







