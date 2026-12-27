# NT539.R11 — Hỏi metric mạng bằng tiếng Việt

Chuyển câu hỏi tiếng Việt về metric mạng thành PromQL và chạy trên snapshot Prometheus cố định `nl_lab/runtime/datasetfnl` (đã có sẵn trong repo).

## Yêu cầu

- Windows 10/11 x64, PowerShell 5.1, [Ollama](https://ollama.com/) đã cài và đang mở.
- Khoảng **4 GB** dung lượng trống cho 2 model Ollama và bản sao snapshot replay. *(Launcher tự dùng Python 3.10+ có sẵn hoặc tải Python portable vào `nl_lab/runtime/windows/`.)*

## Bước 1 — Tải và import model fine-tuned

Tải [model-Q4_K_M.gguf](https://github.com/Kufa26/NT539_NL/releases/download/v4-ft-gguf/model-Q4_K_M.gguf) (~1.8 GiB) và đặt cạnh `Modelfile` trong thư mục `finetune/output/gguf/`.

Sau đó chạy tại thư mục gốc repo:

```powershell
ollama create nt539-intent-qwen25-3b-ft -f finetune/output/gguf/Modelfile
```

## Bước 2 — Khởi chạy ứng dụng (đủ cả 3 chế độ)

Chạy lệnh sau tại thư mục gốc repo. Launcher tự tải model base `qwen2.5:3b-instruct-q4_k_m` (~1.9 GB) nếu chưa có, khởi động Prometheus replay và mở Web UI.

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -Model qwen2.5:3b-instruct-q4_k_m -ModelFt nt539-intent-qwen25-3b-ft
```

- Web UI: `http://127.0.0.1:8765/`
- Prometheus replay: `http://127.0.0.1:9091`

## Bước 3 — Kiểm thử trên Web UI

Trên dropdown **Cách hiểu câu hỏi**, đổi qua lại cả 3 chế độ mà không cần khởi động lại:

| Chế độ | Mô tả |
|---|---|
| `Hiểu theo schema` (`semantic`) | Parser luật, không gọi model |
| `Mở rộng cách diễn đạt bằng model Ollama` (`hybrid`) | Fallback sang `qwen2.5:3b-instruct-q4_k_m` |
| `Model fine-tune QLoRA qua Ollama` (`hybrid_ft`) | Fallback sang `nt539-intent-qwen25-3b-ft` |

### Câu hỏi thử nhanh

- **Trong luật (cả 3 chế độ đều trả lời được):**
  - `Trạng thái vận hành của eth1 trên R3 là gì?`
  - `Trong 5 phút gần nhất, tốc độ nhận trên eth0 của R2 là bao nhiêu Mbps?`
  - `CPU của R4 hiện đang tải bao nhiêu phần trăm?`
- **Ngoài luật (để thử fallback Ollama giữa base và fine-tuned):**
  - `Phân vùng /dev trên R1 đã tiêu thụ bao nhiêu phần trăm?`
  - `Bộ đếm octet đầu vào của eth0 trên R2 hiện là bao nhiêu byte?`
- **Ngoài schema (kỳ vọng từ chối):**
  - `Độ trễ ping và jitter giữa R1 và R4 trong 5 phút là bao nhiêu?`

### Đối chiếu trên Prometheus UI (`http://127.0.0.1:9091`)

Dữ liệu là snapshot cố định nên nếu dán query thẳng vào Prometheus UI, hãy đặt ô **Evaluation time** theo mốc UTC hiển thị trong mục **Ý định và thông tin kiểm tra** (ví dụ `2026-12-07 04:33:19`) hoặc thêm `@ <eval_time>` sau metric (ví dụ `@ 1796617999`). Nếu để mặc định giờ hiện tại sẽ báo `Empty query result`.

## Quản lý dịch vụ

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```
