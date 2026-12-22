# Hỏi dữ liệu giám sát bằng tiếng Việt

Ứng dụng **v4** nhận câu hỏi tiếng Việt về metric mạng, chuyển thành PromQL và chạy trên Prometheus. Kết quả dùng capture `datasetfnl` tại thời điểm cố định, không phải số đo mạng trực tiếp.

## Yêu cầu

- Windows 10/11 x64, PowerShell và Internet ở lần chạy đầu nếu cần tải Python hoặc Prometheus.
- Chế độ mặc định `semantic` không cần cài Python trước, Docker, Ollama hay model.
- Repository cần có capture tại `nl_lab/runtime/datasetfnl`; nếu thiếu capture, ứng dụng không thể khởi động.

## Chạy nhanh

Mở PowerShell tại thư mục gốc dự án và chạy một lệnh:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1
```

Launcher dùng Python 3.10+ có sẵn hoặc tải Python portable 3.15.3 khi cần. Nó tự chuẩn bị Prometheus replay, khởi động ứng dụng v4 và mở trình duyệt. UI ở **http://127.0.0.1:8765/**; Prometheus replay ở **http://127.0.0.1:9091**. Capture chứa dữ liệu tại thời điểm cố định, không phải số đo mạng trực tiếp.

## Bật hybrid với Ollama

Sau khi cài Ollama và model, khởi động lại UI:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
```

Chọn `hybrid` trong UI để gọi model khi parser chưa nhận diện cách diễn đạt metric. Model hỗ trợ nhận diện metric, không tự tạo PromQL. Ollama và model vẫn cần được cài/tải riêng; launcher không tự tải chúng.

## Quản lý dịch vụ

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```

Capture gốc được giữ nguyên; Prometheus chạy trên bản sao. Bản sao, log, Python portable và tệp tạm nằm trong `nl_lab/runtime/windows/`.
