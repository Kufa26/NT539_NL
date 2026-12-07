# Công cụ development và thực nghiệm

`validate_questions.py` checks the question JSONL contract and split/level counts. It does not validate a gold query's meaning; that requires a frozen capture and independent review:

```bash
python3 tools/validate_questions.py data/questions/development.jsonl
```

Từ thư mục gốc repository:

| Công cụ | Mục đích |
| --- | --- |
| `run_pipeline.sh prepare` | Replay, kiểm tra 100 gold và chạy B2 development; không thu metric |
| `run_pipeline.sh development` | Sáu cấu hình trên 20 development |
| `lock_experiment.py create/check` | Khóa và kiểm tra code/prompt/câu hỏi/model trước test |
| `run_pipeline.sh benchmark` | Sáu cấu hình trên 80 test, có `RESUME=1` |
| `check_gold.py` | Kiểm tra toàn bộ hash, API/inventory, gold hai lần và count/giá trị hữu hạn |
| `check_question_set.py` | Kiểm tra offline 100 câu với schema thật đã version trong Git; không cần capture hoặc model |
| `check_ui.py` | HTTP smoke B2 trên giao diện đang chạy: đối chiếu gold development, empty và câu chưa hỗ trợ; không gọi model |
| `prepare_gold_review.py` | Xuất hai phiếu trống, mỗi phiếu 100 câu, không chứa gold/dự đoán để hai thành viên viết query độc lập |
| `preflight_model.py` | Sinh JSON thật một lần để kiểm tra/nạp model trước benchmark; không tính vào điểm |
| `audit_benchmark.py` | Tính lại EX từ log, đối chiếu summary/hash và chia sẻ ứng viên B3/Full |
| `analyze_benchmark.py` | Xuất dấu hiệu khác metric/selector/window/function/aggregation/unit cho các câu EX sai; chưa phải nhãn lỗi do người duyệt |
| `report_benchmark.py` | Tạo báo cáo Markdown từ run đã hoàn tất |
| `export_benchmark.py` | Xuất bundle nhỏ cho Git, giữ raw trace trong runtime |
| `rescore_benchmark.py` | Chạy lại các query đã xuất trên replay, không gọi model |
| `plot_benchmark.py` | Xuất PNG/SVG bằng matplotlib tùy chọn |
| `export_slides.py` | Xuất `docs/SLIDES.md` thành PowerPoint, cần python-pptx và biểu đồ test đã tạo |
| `exercise_repair.py` | Đưa lỗi giả lập vào ứng viên đầu, dùng model thật để kiểm tra repair riêng ngoài benchmark |

Các script Python dùng thư viện chuẩn, trừ công cụ vẽ cần matplotlib và công cụ
xuất PowerPoint cần python-pptx. Quy trình và
biến môi trường: [docs/NEXT_STAGE.md](../docs/NEXT_STAGE.md). Đối chiếu hai người vẫn
là công việc của thành viên dự án; công cụ không tự ký duyệt ngữ nghĩa gold.
