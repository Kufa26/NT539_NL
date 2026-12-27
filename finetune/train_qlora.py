"""QLoRA NF4 trainer for typed intent JSON. Run on a CUDA T4 notebook."""
import argparse, json, math
from pathlib import Path
import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainingArguments, DataCollatorForSeq2Seq


def load_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]

def make_dataset(rows, tokenizer, max_length):
    examples=[]
    for row in rows:
        messages=row["messages"]
        prompt=tokenizer.apply_chat_template(messages[:2], tokenize=False, add_generation_prompt=True)
        full=tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
        prompt_ids=tokenizer(prompt, truncation=True, max_length=max_length, add_special_tokens=False)["input_ids"]
        full_ids=tokenizer(full, truncation=True, max_length=max_length, add_special_tokens=False)["input_ids"]
        labels=list(full_ids); labels[:min(len(prompt_ids),len(labels))]=[-100]*min(len(prompt_ids),len(labels))
        examples.append({"input_ids":full_ids,"attention_mask":[1]*len(full_ids),"labels":labels})
    return Dataset.from_list(examples)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--train",default="finetune/data/train.jsonl"); parser.add_argument("--val",default="finetune/data/val.jsonl")
    parser.add_argument("--output",default="finetune/output/adapter"); parser.add_argument("--model",default="Qwen/Qwen2.5-3B-Instruct")
    parser.add_argument("--epochs",type=float,default=3); parser.add_argument("--max-length",type=int,default=1536)
    args=parser.parse_args(); out=Path(args.output); out.mkdir(parents=True,exist_ok=True)
    if not torch.cuda.is_available(): raise SystemExit("CUDA GPU required. Use the Colab T4 notebook.")
    dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quant=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type="nf4",bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=dtype)
    tokenizer=AutoTokenizer.from_pretrained(args.model, use_fast=True); tokenizer.padding_side="right"
    if tokenizer.pad_token is None: tokenizer.pad_token=tokenizer.eos_token
    model=AutoModelForCausalLM.from_pretrained(args.model,quantization_config=quant,device_map="auto",torch_dtype=dtype)
    model=prepare_model_for_kbit_training(model)
    model=get_peft_model(model,LoraConfig(r=16,lora_alpha=32,lora_dropout=0.05,bias="none",task_type="CAUSAL_LM",target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"]))
    train=make_dataset(load_rows(args.train),tokenizer,args.max_length); val=make_dataset(load_rows(args.val),tokenizer,args.max_length)
    trainable=sum(p.numel() for p in model.parameters() if p.requires_grad); total=sum(p.numel() for p in model.parameters())
    training=TrainingArguments(output_dir=str(out/"checkpoints"),num_train_epochs=args.epochs,learning_rate=2e-4,per_device_train_batch_size=2,per_device_eval_batch_size=2,gradient_accumulation_steps=8,gradient_checkpointing=True,logging_steps=10,eval_strategy="epoch",save_strategy="epoch",save_total_limit=2,load_best_model_at_end=True,metric_for_best_model="eval_loss",greater_is_better=False,fp16=dtype==torch.float16,bf16=dtype==torch.bfloat16,optim="paged_adamw_8bit",report_to="none",seed=41)
    trainer=Trainer(model=model,args=training,train_dataset=train,eval_dataset=val,data_collator=DataCollatorForSeq2Seq(tokenizer,padding=True,label_pad_token_id=-100))
    trainer.train(); metrics=trainer.evaluate(); trainer.model.save_pretrained(out/"adapter"); tokenizer.save_pretrained(out/"adapter")
    predictions=trainer.predict(val); pred=predictions.predictions[0] if isinstance(predictions.predictions,tuple) else predictions.predictions
    labels=predictions.label_ids; mask=labels!=-100; accuracy=float(((pred.argmax(-1)==labels)&mask).sum()/max(1,mask.sum()))
    report={"base_model":args.model,"train_examples":len(train),"val_examples":len(val),"epochs":args.epochs,"trainable_parameters":trainable,"total_parameters":total,"trainable_percent":100*trainable/total,"validation_loss":metrics.get("eval_loss"),"token_accuracy":accuracy,"training_log":trainer.state.log_history,"training_status":"COMPLETED"}
    (out/"training_metrics.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    try:
        import matplotlib.pyplot as plt
        history=trainer.state.log_history; tr=[x for x in history if "loss" in x and "eval_loss" not in x]; ev=[x for x in history if "eval_loss" in x]
        plt.figure(figsize=(8,5)); plt.plot([x.get("step",i) for i,x in enumerate(tr)],[x["loss"] for x in tr],label="Training Loss"); plt.plot([x.get("step",i) for i,x in enumerate(ev)],[x["eval_loss"] for x in ev],marker="o",label="Validation Loss"); plt.xlabel("Step"); plt.ylabel("Loss"); plt.legend(); plt.tight_layout(); plt.savefig(out/"qlora_loss_curve.png",dpi=300); plt.close()
    except ImportError: print("Install matplotlib to save the loss curve")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
