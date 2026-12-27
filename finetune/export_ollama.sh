#!/usr/bin/env bash
set -euo pipefail
# Run after training in Colab or a Linux environment with llama.cpp checked out.
ADAPTER_DIR="${ADAPTER_DIR:-finetune/output/adapter}"
MERGED_DIR="${MERGED_DIR:-finetune/output/merged-hf}"
GGUF_DIR="${GGUF_DIR:-finetune/output/gguf}"
LLAMA_CPP_DIR="${LLAMA_CPP_DIR:-finetune/llama.cpp}"
BASE_MODEL="${BASE_MODEL:-Qwen/Qwen2.5-3B-Instruct}"
MODEL_NAME="${MODEL_NAME:-nt539-intent-qwen25-3b-ft}"
python -m pip install -U peft transformers accelerate sentencepiece
python - "$BASE_MODEL" "$ADAPTER_DIR" "$MERGED_DIR" <<'PY'
import sys
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer
base, adapter, output = sys.argv[1:]
model = AutoModelForCausalLM.from_pretrained(base, torch_dtype="auto", device_map="cpu")
model = PeftModel.from_pretrained(model, adapter).merge_and_unload()
model.save_pretrained(output, safe_serialization=True, max_shard_size="2GB")
AutoTokenizer.from_pretrained(base).save_pretrained(output)
PY
if [ ! -d "$LLAMA_CPP_DIR" ]; then git clone https://github.com/ggml-org/llama.cpp "$LLAMA_CPP_DIR"; fi
cmake -S "$LLAMA_CPP_DIR" -B "$LLAMA_CPP_DIR/build" -DLLAMA_CURL=OFF
cmake --build "$LLAMA_CPP_DIR/build" --config Release -j2
mkdir -p "$GGUF_DIR"
python "$LLAMA_CPP_DIR/convert_hf_to_gguf.py" "$MERGED_DIR" --outfile "$GGUF_DIR/model-f16.gguf" --outtype f16
"$LLAMA_CPP_DIR/build/bin/llama-quantize" "$GGUF_DIR/model-f16.gguf" "$GGUF_DIR/model-Q4_K_M.gguf" Q4_K_M
cat > "$GGUF_DIR/Modelfile" <<EOF
FROM ./model-Q4_K_M.gguf
PARAMETER temperature 0
PARAMETER num_ctx 8192
TEMPLATE """{{- if .Messages }}
{{- range .Messages }}
<|im_start|>{{ .Role }}
{{ .Content }}<|im_end|>
{{- end }}
<|im_start|>assistant
{{- else }}
{{- if .System }}<|im_start|>system
{{ .System }}<|im_end|>
{{- end }}
{{- if .Prompt }}<|im_start|>user
{{ .Prompt }}<|im_end|>
{{- end }}
<|im_start|>assistant
{{- end }}{{ .Response }}"""
PARAMETER stop "<|im_end|>"
PARAMETER stop "<|endoftext|>"
SYSTEM Trich xuat Intent JSON theo schema cua v4. Khong tao PromQL. Moi truy van phai duoc compiler va validator cua ung dung kiem tra.
EOF
printf 'Import with: ollama create %s -f %s\n' "$MODEL_NAME" "$GGUF_DIR/Modelfile"
