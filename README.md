# Hỏi dữ liệu giám sát bằng tiếng Việt

Ứng dụng v4 chuyển câu hỏi tiếng Việt về metric mạng thành PromQL và chạy trên Prometheus. Dữ liệu đến từ capture `datasetfnl` tại thời điểm cố định.

## Chạy nhanh

### Cần có trước

- Windows 10/11 x64 và Windows PowerShell 5.1.
- Git và Internet để clone repository. Lần chạy đầu cũng cần Internet nếu launcher phải tải phần mềm hoặc model còn thiếu.
- Capture `datasetfnl` tại `nl_lab/runtime/datasetfnl`. Capture này cần có trong repository được clone.
- Khoảng 2 GB trống cho model Ollama, cộng dung lượng bản sao snapshot Prometheus và 512 MB dự phòng.

Không cần cài Python, Docker, Prometheus, Ollama hay model trước. Launcher tự chuẩn bị các thành phần còn thiếu. Nếu chọn `-NoModel`, launcher bỏ qua Ollama và model.

Chạy từ thư mục gốc dự án:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1
```

Launcher dùng Python 3.10+ có sẵn hoặc tải Python portable 3.15.3; chuẩn bị Prometheus replay; cài Ollama và tải model `qwen2.5:3b-instruct-q4_K_M` nếu chưa có. Model tải khoảng 1.9 GB. Sau đó UI mở tại **http://127.0.0.1:8765/** và Prometheus replay ở **http://127.0.0.1:9091**.

Trong UI, chọn một trong hai cách hiểu câu hỏi:

- `semantic`: parser theo schema, không gọi model.
- `hybrid`: dùng Ollama mở rộng nhận diện cách diễn đạt; model hỗ trợ nhận diện metric, không tự tạo PromQL.

Chỉ chạy semantic, không cài Ollama/tải model:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 -NoModel
```

## Quản lý dịch vụ

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```

Capture gốc được giữ nguyên; Prometheus replay chạy trên bản sao. Bản sao, log, Python portable và tệp tạm nằm trong `nl_lab/runtime/windows/`.
