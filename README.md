# NT539.R11 — Hỏi metric mạng bằng tiếng Việt

Ứng dụng chuyển câu hỏi tiếng Việt về metric mạng thành PromQL và chạy trên capture Prometheus cố định `nl_lab/runtime/datasetfnl`. Snapshot, schema và thời điểm đánh giá được kiểm tra bằng manifest trước khi truy vấn.

## Yêu cầu và dung lượng

- Windows 10/11 x64, PowerShell 5.1, Git và Internet cho lần chạy đầu.
- Chế độ `semantic` không cần Ollama hoặc model. Launcher dùng Python 3.10+ có sẵn hoặc tải Python portable 3.15.3 vào `nl_lab/runtime/windows/`.
- Chế độ `hybrid` cần Ollama và tự tải `qwen2.5:3b-instruct-q4_k_m` nếu chưa có, khoảng 1.9 GB.
- Chế độ `hybrid_ft` cần Ollama, `finetune/output/gguf/Modelfile` và `model-Q4_K_M.gguf`, khoảng 1.8 GiB. File GGUF được phân phối ngoài GitHub. Tải file từ **[Dán link tải GGUF sau khi đăng]**.
- Dành khoảng 2 GB trống trên ổ chứa model Ollama và ít nhất 512 MB cho bản sao snapshot replay. Nếu ổ C: còn ít chỗ, có thể chuyển model Ollama sang ổ khác rồi khởi động lại Ollama:

```powershell
New-Item -ItemType Directory -Force E:\OllamaModels
setx OLLAMA_MODELS E:\OllamaModels
```

`setx` có hiệu lực với tiến trình Ollama được mở sau đó. Ollama hiện có thể lưu model tại vị trí cấu hình trong ứng dụng, vì vậy hãy xác nhận vị trí model trong Ollama sau khi khởi động lại.

## Bước 1 — Clone repo

```powershell
git clone https://github.com/Kufa26/NT539_NL.git
cd NT539_NL
```

Capture `nl_lab/runtime/datasetfnl` đã nằm trong repository, gồm 42 file với tổng dung lượng hiện tại khoảng 13.36 MB. Không cần tải capture riêng.

## Bước 2 — Khởi chạy ứng dụng

Chạy một trong ba lựa chọn từ thư mục repo.

### Semantic — không cần Ollama

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 -NoModel
```

### Hybrid — dùng model Qwen base

Cài và mở Ollama trước, sau đó chạy launcher. Lần đầu launcher sẽ tải model nếu model chưa có.

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1
```

### Hybrid fine-tuned — dùng GGUF đã phát hành

Tải `model-Q4_K_M.gguf` từ link github release https://github.com/Kufa26/NT539_NL/releases/download/v4-ft-gguf/model-Q4_K_M.gguf và đặt cạnh `Modelfile` trong `finetune/output/gguf/`. Sau đó import model vào Ollama rồi khởi chạy UI.

```powershell
ollama create nt539-intent-qwen25-3b-ft -f finetune/output/gguf/Modelfile
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -Model nt539-intent-qwen25-3b-ft
```

Launcher tự tải model base mặc định khi cần. Với model fine-tuned hoặc model cục bộ khác, launcher báo cách import bằng `ollama create` và không gọi `ollama pull`.

UI mở tại `http://127.0.0.1:8765/`. Prometheus replay được phục vụ tại `http://127.0.0.1:9091`. Các file runtime, log và replay copy nằm dưới `nl_lab/runtime/windows/`.

`hybrid` và `hybrid_ft` giữ parser/compiler v4 làm đường chính. Ollama chỉ hỗ trợ phân loại họ metric khi parser không nhận diện được cách diễn đạt. Runtime gửi system prompt phân loại họ metric trong request, nên system prompt trong `Modelfile` bị ghi đè ở lượt gọi này. Bộ QLoRA được đánh giá riêng trên 198 mẫu validation bằng đầu ra Intent đầy đủ. Xem giới hạn diễn giải này trong [RESULTS_UPDATE.md](RESULTS_UPDATE.md).

## Bước 3 — Kiểm tra và hỏi thử

### Hỏi bằng UI

Mở `http://127.0.0.1:8765/`, chọn mode, rồi thử các câu sau.

- `Mã trạng thái hoạt động của eth1 trên R3 là gì?`
- `Trong 5 phút gần nhất, tốc độ nhận trên eth0 của R2 là bao nhiêu Mbps?`
- `CPU của R4 hiện đang tải bao nhiêu phần trăm?`
- `Độ trễ ping và jitter giữa R1 và R4 trong 5 phút là bao nhiêu?` Câu này nằm ngoài metric của capture và cần được từ chối.

### Hỏi bằng CLI

Cần Python 3.10+ trong PATH cho các lệnh CLI và kiểm thử. Chạy sau khi launcher đã khởi động replay.

```powershell
python -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question "Mã trạng thái hoạt động của eth1 trên R3 là gì?"
python -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode hybrid --model qwen2.5:3b-instruct-q4_k_m --question "Mã trạng thái hoạt động của eth1 trên R3 là gì?"
python -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode hybrid_ft --model nt539-intent-qwen25-3b-ft --question "Mã trạng thái hoạt động của eth1 trên R3 là gì?"
python -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question "Độ trễ ping và jitter giữa R1 và R4 trong 5 phút là bao nhiêu?"
```

Các lệnh trên thực hiện truy vấn vào Prometheus replay. Thêm `--no-execute` nếu chỉ muốn kiểm tra Intent, PromQL đã compile và guard mà không gửi truy vấn.

### Dịch vụ và kiểm thử

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
python -m unittest discover -s nl2promql_v4/tests -p "test_*.py" -v
python finetune/validate_augmented.py
```

`validate_augmented.py` kiểm tra cấu trúc JSON Intent, refusal message, biên dịch và validator mà không gọi parser luật. `validate_dataset.py` là validator cũ so target với semantic-v4, vì vậy sẽ báo khác biệt có chủ đích cho các mẫu bổ sung ngoài luật.

## Kết quả và cấu trúc chính

- `nl2promql_v4/` chứa Intent, compiler, pipeline, CLI, UI và kiểm thử v4.
- `nl_lab/runtime/datasetfnl/` chứa snapshot/schema đã đóng băng.
- `finetune/data/` chứa dữ liệu train/validation và nguồn 104 câu tự nhiên.
- `eval/` chứa blind set đang chờ dual review, runner benchmark và plotting.
- `RESULTS_UPDATE.md` có bảng hồi quy v1 đã khóa và cập nhật quá trình QLoRA.
- `finetune/output/training_metrics.json` và `base_vs_qlora.json` ghi kết quả trên `val.jsonl` gồm 198 mẫu. Đây không phải blind test độc lập.

## Xử lý lỗi thường gặp

- Nếu cổng 8765 hoặc 9091 đã bận, dùng `status` để xem dịch vụ. Launcher không chiếm cổng của tiến trình không do nó quản lý. Dừng đúng ứng dụng đang chiếm cổng hoặc chọn `-Port`/`-ReplayPort` khác nhau.
- Nếu Ollama chưa chạy, mở Ollama rồi thử lại. Nếu PowerShell không nhận lệnh `ollama`, gọi `ollama.exe` bằng đường dẫn trong thư mục cài đặt hoặc thêm thư mục đó vào `PATH`.
- Nếu launcher báo model fine-tuned chưa được import, kiểm tra GGUF nằm cạnh `Modelfile`, chạy lệnh `ollama create` ở trên, rồi chạy lại launcher.
- Nếu PowerShell chặn script, dùng đúng `-ExecutionPolicy Bypass` trong các lệnh launcher ở README.
- Chạy lệnh từ thư mục gốc `NT539_NL` để các đường dẫn tương đối tới capture, model và dữ liệu được phân giải đúng.
