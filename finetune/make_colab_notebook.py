"""Create a Colab notebook wrapper for the checked-in QLoRA scripts."""
import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
cells=[]
def code(text): cells.append({"cell_type":"code","execution_count":None,"metadata":{},"outputs":[],"source":text.splitlines(True)})
def markdown(text): cells.append({"cell_type":"markdown","metadata":{},"source":text.splitlines(True)})
markdown("# NT539 v4 typed-intent QLoRA\n\nThis notebook expects the repository folder in Google Drive at `MyDrive/NT539.R11`. Update `PROJECT_DIR` if your folder uses another name. It reads the checked-in `finetune/data/train.jsonl` and `val.jsonl`. Training and measured metrics run only after you execute the cells on a T4 runtime.")
code("%pip -q install -U transformers peft bitsandbytes trl accelerate datasets matplotlib\n")
code("from google.colab import drive\ndrive.mount('/content/drive')\nfrom pathlib import Path\nimport os, json, subprocess, sys\nPROJECT_DIR = Path('/content/drive/MyDrive/NT539.R11')\nassert (PROJECT_DIR / 'finetune/data/train.jsonl').is_file(), 'Set PROJECT_DIR to the repository folder in Drive'\nassert (PROJECT_DIR / 'finetune/data/val.jsonl').is_file()\n%cd $PROJECT_DIR\n")
code("!nvidia-smi\n")
code("!python finetune/validate_dataset.py\n")
code("!python finetune/train_qlora.py --train finetune/data/train.jsonl --val finetune/data/val.jsonl --output finetune/output --epochs 3\n")
code("!python finetune/evaluate_intent.py --val finetune/data/val.jsonl --adapter finetune/output/adapter --output finetune/output/base_vs_qlora.json\n")
code("from IPython.display import Image, display\nmetrics = json.loads(Path('finetune/output/training_metrics.json').read_text())\nprint({k: metrics[k] for k in ['train_examples','val_examples','trainable_percent','validation_loss','token_accuracy']})\ndisplay(Image(filename='finetune/output/qlora_loss_curve.png'))\nprint(Path('finetune/output/base_vs_qlora.json').read_text())\n")
markdown("## Export to Ollama\n\nThe export script merges the adapter, converts the merged model to GGUF and quantizes it as Q4_K_M. The script clones/builds llama.cpp and requires network access in the notebook runtime. Run it after training and review the output before importing the model.")
code("!bash finetune/export_ollama.sh\n")
notebook={"cells":cells,"metadata":{"colab":{"name":"qlora_intent_colab.ipynb","provenance":[]},"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python"}},"nbformat":4,"nbformat_minor":5}
(root/"finetune/qlora_intent_colab.ipynb").write_text(json.dumps(notebook,ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
