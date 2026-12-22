# Công cụ Windows và thực nghiệm

Mở PowerShell từ thư mục gốc dự án trên ổ E. Không cần Docker để replay hoặc chạy
ứng dụng với capture đã có. Công cụ thu dataset riêng nằm trong `nl_lab/`.

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
```

| Công cụ | Mục đích |
| --- | --- |
| `run_windows.ps1 prepare` | Kiểm capture, chuẩn bị binary Prometheus native Windows có checksum |
| `run_windows.ps1 start` | Chạy/reuse replay và mở UI v4 semantic, không cần model; `-WithModel` bật Ollama để dùng hybrid |
| `run_windows.ps1 status/check/stop` | Xem trạng thái, kiểm dữ liệu/dịch vụ và dừng process launcher quản lý |
| `windows_lab.py` | Triển khai Python tương ứng launcher; download/temp/log/model path mới trên E |
| `evaluate_v4.py` | Đo semantic/hybrid trên snapshot, phát triển và regression tách biệt kết quả v1 |
| `check_windows_ui.py` | Kiểm HTTP UI v4 thật, đối chiếu kết quả/đơn vị/time và guard với capture; không gọi model ở semantic |
| `validate_questions.py` | Kiểm contract JSONL, split và số lượng theo level; không chứng nhận ý nghĩa gold |
| `check_gold.py` | Kiểm hash, API/inventory, chạy gold hai lần và giá trị hữu hạn |
| `check_question_set.py` | Kiểm offline câu hỏi với schema versioned và hợp đồng thí nghiệm v1 |
| `prepare_gold_review.py` | Xuất hai phiếu trống không gold/dự đoán để người thật viết query độc lập |
| `prepare_architecture_data.py` | Kiểm tra gold development theo schema quan sát và xuất cùng 20 câu sang định dạng SFT Qwen causal và mT5 text-to-text; không xuất test |
| `evaluate_architecture_predictions.py` | Kiểm capture/replay Prometheus cố định rồi chấm hai file dự đoán trên cùng câu hỏi bằng EX và đơn vị; tách riêng lỗi schema, lỗi query và câu cần làm rõ |
| `preflight_model.py` | Sinh JSON thật để kiểm/nạp model trước vòng dài, không cộng điểm benchmark |
| `lock_experiment.py create/check` | Khóa v1 code/prompt/câu hỏi/model; không ghi đè khóa lịch sử khi cải tiến |
| `audit_benchmark.py` | Tính lại EX v1 từ log, đối chiếu summary/hash và ứng viên B3/Full |
| `report_benchmark.py` | Tạo báo cáo v1 từ lượt đã hoàn tất |
| `export_benchmark.py` | Xuất bundle v1 nhỏ cho Git; raw trace giữ runtime |
| `rescore_benchmark.py` | Chạy lại query v1 đã lưu trên replay, không gọi model |
| `analyze_benchmark.py` | Dấu hiệu khác metric/selector/window/function/aggregation/unit để người thật review |
| `check_ui.py` | HTTP smoke giao diện **v1**, không dùng để chứng nhận UI v4 |
| `exercise_repair.py` | Exercise repair **v1** với lỗi chủ động và model thật; tách EX tự nhiên |
| `plot_benchmark.py` | Xuất PNG/SVG, cần matplotlib tùy chọn |
| `export_slides.py` | Xuất PowerPoint từ nội dung slide v1, cần python-pptx tùy chọn |

Ví dụ đánh giá development v4, thư mục output phải mới:

```powershell
python -B -X utf8 tools/evaluate_v4.py --input data/questions/development.jsonl --output-dir nl_lab/runtime/v4/development_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic
python -B -X utf8 tools/check_windows_ui.py --input data/questions/development.jsonl --capture-dir nl_lab/runtime/datasetfnl --output nl_lab/runtime/windows/ui_check_01.json
```

Không tải model thêm nếu đã có Qwen 3B hoặc chỉ cần semantic. Đặt kho Ollama và
temp trên ổ E trước khi chạy server mới; hướng dẫn chi tiết ở
[docs/NEXT_STAGE.md](../docs/NEXT_STAGE.md). Kế hoạch và số đo v4:
[Proces.md](../Proces.md). Các Python script dùng thư viện chuẩn, trừ công
cụ biểu đồ/PowerPoint tùy chọn. Không tự thêm chữ ký duyệt gold.
