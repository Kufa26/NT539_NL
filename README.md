# Hỏi dữ liệu giám sát bằng tiếng Việt

Dự án nhận câu hỏi tiếng Việt về metric mạng, chuyển thành PromQL và thực thi trên Prometheus. Ứng dụng hiện tại là **v4**; dữ liệu trả lời lấy từ capture `datasetfnl` tại thời điểm cố định, không phải số đo mạng trực tiếp.

## Yêu cầu

- Windows 10/11, Git, Python 3.10 trở lên và PowerShell.
- Không cần Docker để chạy ứng dụng với capture đã có.
- Capture không được lưu trong Git. Cần nhận thư mục `datasetfnl` từ máy lưu dữ liệu và đặt tại `nl_lab/runtime/datasetfnl` sau khi clone.

## Clone và chạy localhost

Mở PowerShell tại thư mục muốn lưu dự án:

```powershell
git clone https://github.com/Kufa26/NT539_NL.git
Set-Location NT539_NL
python --version
```

Trước khi chạy, chép **toàn bộ** thư mục capture `datasetfnl` vào `nl_lab/runtime/datasetfnl`. Ví dụ, nếu capture đang ở ổ D:

```powershell
New-Item -ItemType Directory -Force .\nl_lab\runtime | Out-Null
Copy-Item -Recurse 'D:\duong-dan\datasetfnl' '.\nl_lab\runtime'
```

Sau đó chuẩn bị Prometheus và mở giao diện:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 prepare
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/**. Chế độ mặc định `semantic` không cần model. Dịch vụ Prometheus replay chạy tại `http://127.0.0.1:9091`.

## Bật model tùy chọn

Nếu Ollama và model đã được cài, dừng UI rồi khởi động lại với model muốn dùng:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
```

Trong UI, chọn `hybrid` để cho phép gọi model khi cách diễn đạt metric chưa được parser nhận diện. Model không tự tạo PromQL. Launcher không tự tải model.

## Quản lý dịch vụ

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```

Capture gốc không bị sửa khi chạy replay; các bản sao, log và tệp tạm nằm trong `nl_lab/runtime/`. Xem [`docs/NEXT_STAGE.md`](docs/NEXT_STAGE.md) để biết cấu hình chi tiết và [`nl2promql_v4/README.md`](nl2promql_v4/README.md) để xem phạm vi câu hỏi được hỗ trợ.
