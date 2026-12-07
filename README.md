# Hỏi dữ liệu giám sát bằng tiếng Việt

Ứng dụng, mô hình, replay Prometheus và đánh giá chạy trên **Windows**. Linux chỉ dùng trong [`nl_lab/`](nl_lab/README.md) để tạo traffic và thu dataset. Capture `datasetfnl` đã có, không cần thu lại để cải thiện khả năng hiểu câu hỏi.

**V4 đã hoàn tất**: 198/198 câu trả lời đúng EX và đơn vị, 32/32 guard làm rõ
đúng trên sáu bộ đã dùng phát triển. Regression cũ đạt 80/80; challenge từng làm
v3 sai 11/20 nay đạt 20/20 sau khi thích nghi. Đây là kết quả parser/compiler
trên dữ liệu đã lộ, chưa phải test độc lập hoặc bằng chứng LLM đạt mục tiêu.
[Báo cáo v4](reports/datasetfnl/v4/REPORT.md) và [progress.md](progress.md) giữ
số đo; [lỗi v3](reports/datasetfnl/v3/postfreeze_challenge/REPORT.md) vẫn nguyên vẹn.

Mở PowerShell tại thư mục dự án trên ổ E, rồi chạy:

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/**. Script kiểm tra capture, chạy Prometheus native trên bản sao snapshot và mở giao diện phiên bản mới. Mặc định dùng nhánh `semantic`, **không cần model**. Muốn bật thêm `hybrid` dùng Ollama với model đã cài:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
```

Khi đổi giữa mặc định và `-WithModel`, dừng UI đã được launcher quản lý trước khi
khởi động lại. Launcher từ chối dùng lại UI đang chạy với cấu hình khác.

Các lệnh quản lý:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```

Binary, log, bản sao replay, cache và thư mục tạm do launcher tạo nằm dưới `nl_lab/runtime/` trên **ổ E**. Capture/snapshot/model không được đưa vào Git; `.gitignore` đã loại `runtime/`. Nếu clone repository sang máy Windows khác, chép riêng `nl_lab/runtime/datasetfnl/` vào đúng vị trí. Xem [hướng dẫn Windows](docs/NEXT_STAGE.md) để cài đặt và xử lý dịch vụ.

Phiên bản mới [`nl2promql_v4`](nl2promql_v4/README.md) tách việc hiểu câu hỏi thành ý định có kiểu: metric, thiết bị/interface, chiều nhận/gửi, cửa sổ thời gian, đơn vị, phép tổng hợp, điều kiện và xếp hạng. Chương trình biên dịch ý định sang PromQL và kiểm tra schema trước khi thực thi. Model tùy chọn chỉ phân loại family metric và trích bằng chứng khi cách gọi chưa rõ; parser xác định mọi slot thực thi. Dữ liệu trả lời luôn lấy từ Prometheus tại thời điểm cố định của capture.

Kế hoạch và tiến trình cập nhật ở [progress.md](progress.md). [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) giữ thiết kế nghiên cứu cùng kết quả các giai đoạn. [Schema thực tế](data/SCHEMA.md) ghi rõ giới hạn ý nghĩa metric; [kịch bản demo](docs/DEMO.md) dùng cùng capture.

Kết quả phiên bản v1 được giữ nguyên trong [reports/datasetfnl](reports/datasetfnl/README.md): Full đạt 16/80 (20%), B4b đạt 19/80 (23,75%); chưa đạt mục tiêu proposal. `nl2promql/` và `evaluation/` là mã thí nghiệm đã khóa, không dùng cải tiến mới để ghi lại điểm cũ. Sau khi đã xem test v1, đo phiên bản mới trên bộ đó chỉ được gọi là **regression**, không phải test độc lập mới. Gold vẫn chờ đối chiếu độc lập của hai thành viên.

V2 trung gian đã được giữ riêng: 20/20 development nhưng 26/80 (32,5%) regression.
V3 đã mở rộng grammar sau khi phân tích các lỗi đó; tiến trình và số đo
được ghi theo từng phiên bản trong [progress.md](progress.md).

Ứng dụng dùng Python 3.10 trở lên, không có thư viện Python ngoài bắt buộc. Các dịch vụ chỉ lắng nghe localhost theo cấu hình mặc định. Hướng dẫn thu metric mới duy nhất nằm ở [`nl_lab/README.md`](nl_lab/README.md).
