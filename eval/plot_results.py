"""Generate requested figures only from completed, measured training/benchmark records."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    import matplotlib.pyplot as plt
    out=ROOT/"eval/figures"; out.mkdir(parents=True,exist_ok=True)
    metrics_path=ROOT/"finetune/output/training_metrics.json"
    if metrics_path.exists():
        metrics=json.loads(metrics_path.read_text(encoding="utf-8")); history=metrics.get("training_log",[])
        train=[x for x in history if "loss" in x and "eval_loss" not in x]; val=[x for x in history if "eval_loss" in x]
        fig,ax=plt.subplots(figsize=(8,5)); ax.plot([x.get("step",i) for i,x in enumerate(train)],[x["loss"] for x in train],label="Training Loss"); ax.plot([x.get("step",i) for i,x in enumerate(val)],[x["eval_loss"] for i,x in enumerate(val)],marker="o",label="Validation Loss"); ax.set(xlabel="Bước huấn luyện",ylabel="Loss"); ax.legend(); fig.tight_layout(); fig.savefig(out/"qlora_loss_curve.png",dpi=300); plt.close(fig)
    comparison=ROOT/"finetune/output/base_vs_qlora.json"
    if comparison.exists():
        data=json.loads(comparison.read_text(encoding="utf-8")); keys=["Valid JSON Rate","Exact Metric/Family Acc","Slot Acc","Guard Acc"]
        fig,ax=plt.subplots(figsize=(9,5)); x=range(len(keys)); ax.bar([i-.18 for i in x],[data["base"].get(k,0) or 0 for k in keys],width=.36,label="Base"); ax.bar([i+.18 for i in x],[data["qlora"].get(k,0) or 0 for k in keys],width=.36,label="QLoRA"); ax.set_xticks(list(x),keys,rotation=12); ax.set_ylim(0,1); ax.legend(); fig.tight_layout(); fig.savefig(out/"base_vs_qlora_intent.png",dpi=300); plt.close(fig)
    bench=ROOT/"eval/results/benchmark_results.json"
    if bench.exists():
        data=json.loads(bench.read_text(encoding="utf-8")); groups=data.get("by_level",{}); modes=data.get("modes",{}); names=list(modes)
        fig,ax=plt.subplots(figsize=(10,5)); ax.bar(names,[modes[n].get("EX",0) or 0 for n in names]); ax.set_ylabel("EX"); ax.tick_params(axis="x",rotation=18); fig.tight_layout(); fig.savefig(out/"blind_test_comparison.png",dpi=300); plt.close(fig)
        fig,ax=plt.subplots(figsize=(8,5)); levels=["L1","L2","L3","L4","L5"]
        for name in names: ax.plot(levels,[groups.get(level,{}).get(name,{}).get("EX",0) or 0 for level in levels],marker="o",label=name)
        ax.set(xlabel="Mức câu hỏi",ylabel="EX"); ax.legend(); fig.tight_layout(); fig.savefig(out/"ex_by_level_blind.png",dpi=300); plt.close(fig)
    print("Figures are written only for completed measured runs. Missing runs remain pending.")
if __name__=="__main__":main()
