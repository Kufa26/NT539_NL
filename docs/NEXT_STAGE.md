# Chạy pipeline với dataset đã có

Không cần chạy lại collector hoặc tạo traffic. Giữ nguyên `nl_lab/runtime/datasetfnl/`.
Clone Git không mang theo runtime; chép capture local sang đúng vị trí khi đổi máy.

Từ thư mục gốc dự án trên Linux, kiểm tra gold và B2:

```bash
bash tools/run_pipeline.sh prepare
```

Lệnh khởi động replay trên 9091, kiểm tra hash toàn bộ capture, đối chiếu 90 series,
kiểm tra scraping tắt, thực thi 100 gold hai lần, rồi đánh giá B2 trên development.
Không có pha nào thu metric mới. Nếu đã có replay hoặc đang dùng API từ máy khác:

```bash
START_REPLAY=0 PROMETHEUS_URL=http://127.0.0.1:9091 \
  bash tools/run_pipeline.sh prepare
```

Model thực nghiệm local: `qwen2.5:3b-instruct-q4_k_m`, Q4_K_M, seed 7,
temperature 0, context 16384, output tối đa 1024 token. Cần Ollama đang phục vụ API;
model phải có sẵn (`ollama list`). Script không cài hoặc tải model tự động.
Nếu máy Linux chưa có Ollama, cài theo [hướng dẫn chính thức](https://ollama.com/download/linux).
Sau khi API Ollama hoạt động, có thể tải đúng model tham chiếu bằng:

```bash
ollama pull qwen2.5:3b-instruct-q4_k_m
ollama list
```

Model 3B này là cấu hình đã đo trên máy có GPU 4 GiB, chưa đạt mục tiêu EX. Nếu chỉ
kiểm tra lại kết quả bàn giao, dùng lệnh `rescore_benchmark.py` bên dưới; không cần
cài Ollama hoặc chạy inference lại.
Trước vòng dài, script thực hiện một lần sinh JSON thật để phát hiện model không chạy
được và nạp model; lần này được lưu riêng, không tính vào kết quả benchmark.

```bash
export NL_MODEL=qwen2.5:3b-instruct-q4_k_m
bash tools/run_pipeline.sh development
```

Sau khi chốt development, chạy 80 test × 6 cấu hình:

Khóa cấu hình từ lần development hoàn chỉnh (thay đường dẫn bằng output thực tế):

```bash
python3 tools/lock_experiment.py create \
  --development-run nl_lab/runtime/experiments/<development_run>/run \
  --output data/experiment.v2.lock.json
```

Bản khóa của lần chạy kèm dự án được tạo khi đủ kết quả development. Nếu code,
prompt hoặc câu hỏi đổi, công cụ yêu cầu chạy development và tạo bản khóa phiên bản mới.
Công cụ không ghi đè `data/experiment.lock.json` đã bàn giao. Model digest, options
và **phiên bản server Ollama** cũng thuộc khóa; nếu máy Linux dùng server khác
0.40.16 thì không resume vào lượt cũ. Chạy development và tạo bản khóa phiên bản
mới như ví dụ trên, rồi chỉ rõ khóa đó khi benchmark:

```bash
NL_MODEL=qwen2.5:3b-instruct-q4_k_m EXPERIMENT_LOCK=data/experiment.v2.lock.json \
  OUT_DIR=nl_lab/runtime/experiments/test_01 \
  bash tools/run_pipeline.sh benchmark
```

Nếu dừng giữa chừng, dùng đúng output cũ:

```bash
NL_MODEL=qwen2.5:3b-instruct-q4_k_m EXPERIMENT_LOCK=data/experiment.v2.lock.json \
  OUT_DIR=nl_lab/runtime/experiments/test_01 \
  RESUME=1 bash tools/run_pipeline.sh benchmark
```

Resume từ chối nếu code/prompt/data/model/options thay đổi; không ghi đè câu đã xong.
Mỗi mode có JSONL, kết quả cuối trong `summary.json`, `run_manifest.json`, `REPORT.md`.
Script tính lại điểm và kiểm tra provenance bằng `audit_benchmark.py` trước khi tạo báo cáo.
Theo dõi tiến độ bằng `wc -l <output>/run/*.jsonl`. Có thể mất nhiều phút tùy phần cứng.

`OFFICIAL=1` yêu cầu bộ test 80 câu đã được hai người đối chiếu; hiện trạng thái đó
chưa hoàn tất. Các lần chạy trước đối chiếu được ghi là tạm thời.

Giao diện demo:

```bash
NL_MODEL=qwen2.5:3b-instruct-q4_k_m python3 -m nl2promql.web \
  --capture-dir nl_lab/runtime/datasetfnl
# http://127.0.0.1:8765/
```

Ứng dụng không dùng dữ liệu test làm few-shot. Trạng thái `success` chỉ xác nhận query
được thực thi, không bảo đảm model đã hiểu đúng câu hỏi; EX/đơn vị được đánh giá riêng.

Kiểm tra lại kết quả đã xuất sang Linux mà không chạy LLM:

```bash
python3 tools/rescore_benchmark.py reports/datasetfnl/test \
  --capture-dir nl_lab/runtime/datasetfnl \
  --output nl_lab/runtime/rescore_test.json
```

Lệnh đối chiếu checksum bundle, capture, thời điểm và thực thi lại gold/prediction đã
có. Các câu bị pipeline từ chối vẫn giữ trạng thái đó, không bị loại khỏi mẫu số.

Xuất bundle của một lượt mới đã hoàn tất và audit (thư mục đích phải chưa tồn tại):

```bash
python3 tools/export_benchmark.py nl_lab/runtime/experiments/test_01/run \
  nl_lab/runtime/experiments/test_01/evidence
# Tùy chọn, cần matplotlib: tạo biểu đồ và thêm checksum vào bundle.
python3 tools/plot_benchmark.py nl_lab/runtime/experiments/test_01/evidence
python3 tools/analyze_benchmark.py nl_lab/runtime/experiments/test_01/evidence \
  --output nl_lab/runtime/experiments/test_01/error_signals.json
```

`error_signals.json` chỉ gợi ý những khác biệt cấu trúc để review; không tự gán
nguyên nhân lỗi ngữ nghĩa hoặc thay điểm benchmark.

Báo cáo kỹ thuật: [FINAL_REPORT.md](../reports/datasetfnl/FINAL_REPORT.md).
Kịch bản trình diễn/quay video: [DEMO.md](DEMO.md).
Nội dung slide Markdown tương thích Marp: [SLIDES.md](SLIDES.md).
Marp là tùy chọn để xuất PDF/PPTX; ứng dụng và benchmark không phụ thuộc vào nó.
Có thể xuất trực tiếp PowerPoint sau khi có biểu đồ test:

```bash
python3 -m pip install python-pptx
python3 tools/export_slides.py --output nl_lab/runtime/SLIDES.pptx
```

Đây là dependency tùy chọn cho trình chiếu; pipeline NL không cần cài nó.

Khi đổi sang Linux, chỉ cần chép nguyên `nl_lab/runtime/datasetfnl/` từ nơi lưu
local; không cần mang binary Windows, replay copy, cache hoặc các lượt pilot.
Giữ `datasetfnl.run/` tại nơi lưu ban đầu nếu muốn giữ đầy đủ log thu thập. Không
đưa cả runtime vào Git và không chạy collector lại để khởi động NL pipeline.

Đối chiếu gold: hai thành viên dùng hai phiếu ở
`reports/datasetfnl/review_templates/`, tự viết query trước khi xem gold. Sau khi
thống nhất, ghi review thật theo [quy trình](../data/questions/REVIEW.md). Nếu gold
hoặc metadata câu hỏi thay đổi, khóa/checkpoint hiện tại sẽ không được resume với
input mới; giữ các bằng chứng cũ và tạo phiên bản thí nghiệm mới.
