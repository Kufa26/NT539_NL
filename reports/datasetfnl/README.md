# Bằng chứng thực nghiệm datasetfnl

Các file trong thư mục này đủ nhỏ để đưa vào Git. Capture gốc và log đầy đủ vẫn ở
`nl_lab/runtime/` và được bỏ qua bởi Git.

Đây là bằng chứng **v1 đã khóa**, giữ nguyên điểm và dự đoán. Phiên bản ứng dụng
hiện tại là v4 đã hoàn tất; v2/v3 trung gian được giữ riêng. Xem [progress.md](../../progress.md) cho kế hoạch, kết quả mới và
phân biệt regression với test độc lập.

Bằng chứng mới:

- [Báo cáo v4](v4/REPORT.md): 230 quyết định, 198 câu đúng EX/đơn vị, 32 guard,
  294 test offline và 90 HTTP thật; sáu bộ đã dùng phát triển, không phải test độc lập.
- [Verification v4](v4/verification.json): kiểm hash 230 prediction, bốn phiên bản
  mã, 90 ca HTTP và 41 file capture gốc.
- [Cold start Windows v4](v4/windows_cold_start.json): replay 19093/UI 18767
  trên bản sao mới ở E, mặc định semantic không model, không tải thêm; các dịch vụ
  chính vẫn giữ nguyên.
- [Báo cáo v3](v3/REPORT.md): 206 quyết định, 178 câu đúng EX/đơn vị và 28 guard;
  regression 80/80 sau khi thích nghi với test đã lộ, không phải kiểm độc lập.
- [Verification v3](v3/verification.json): 217 test offline, 66 HTTP thật,
  41 hash capture nguyên vẹn, đối chiếu ba khóa mã và prediction.
- [Cold start Windows v3](v3/windows_cold_start.json): native replay/UI không model,
  không tải mới, 194 series chính đủ 720 mẫu.
- [V2 trung gian](v2/regression/REPORT.md): 26/80 regression, được giữ nguyên.
- [Challenge sau khóa v3](v3/postfreeze_challenge/REPORT.md): 10/20 EX,
  9/20 EX + đơn vị, 4/4 guard; giữ toàn bộ lỗi. V4 đo lại là regression đã thích nghi.

| Đường dẫn | Nội dung |
| --- | --- |
| `FINAL_REPORT.md` | Báo cáo triển khai, thiết kế thực nghiệm, bằng chứng và giới hạn |
| `DEVELOPMENT_ERRORS.md` | Ví dụ lỗi metric/label/hàm/đơn vị có bằng chứng từ development |
| `gold/summary.json` | 100/100 gold thực thi hai lần giống nhau, kiểm tra hash/replay |
| `gold/answers.jsonl` | Kết quả chuẩn của từng câu ở t_eval cố định |
| `environment.json` | Môi trường replay/model thực tế và checksum Prometheus native |
| `ui_smoke.json` | HTTP smoke của demo B2 với dữ liệu thật |
| `ui_full_demo.json` | Một câu Full development chạy qua HTTP, đúng kết quả và unit; không tính benchmark |
| `model_preflight.json` | Kiểm tra sinh JSON thật bằng model; thực hiện riêng sau benchmark |
| `repair_exercise.json` | Bốn ứng viên đầu đưa lỗi chủ động, model thật sửa đúng 1/4; tách khỏi EX tự nhiên |
| `development/` | 120 kết quả: 20 development × 6 mode, cùng cấu hình đã khóa |
| `development_rescore.json` | Chạy lại truy vấn development trên replay, không gọi LLM |
| `development_error_signals.json` | Dấu hiệu khác biệt cấu trúc cần người đọc kiểm tra; không phải nhãn lỗi đã đối chiếu |
| `test/` | Bundle 480/480 kết quả, audit đạt; không dùng để chỉnh prompt |
| `test_rescore.json` | 480/480 được chấm lại không sai lệch trên replay, 202 query duy nhất, 0 call LLM |
| `test_error_signals.json` | Dấu hiệu khác cấu trúc trên 411 bản ghi EX sai, cần review ngữ nghĩa |
| `SLIDES.pptx` | PowerPoint 11 slide, có biểu đồ thực tế và nhãn kết quả tạm thời |
| `verification.json` | Kiểm tra cuối: capture, khóa code/model/câu hỏi, bundle và Git ignore |
| `evidence_index.json` | Checksum và dung lượng các file bàn giao trong thư mục này |
| `review_templates/` | Hai phiếu trống độc lập cho 100 câu; không chứa gold hoặc dự đoán model |

Mỗi bundle có `REPORT.md`, `summary.json`, `audit.json`, `run_manifest.json`,
`results.jsonl`, `error_review.csv`, biểu đồ PNG/SVG và `bundle.json`. Index checksum
đối chiếu các file bằng chứng. Query có lỗi và câu chưa hỗ trợ vẫn nằm trong mẫu số EX.

`error_review.csv` phân loại lỗi có bằng chứng từ pipeline. Những trường hợp query
thực thi được nhưng sai câu hỏi để `semantic_review_pending`; thành viên dự án có
thể phân loại metric/label/filter/function/window/aggregation/unit khi viết báo cáo.
Không tự coi mọi lệch đáp án là cùng một lỗi cú pháp.
Chép CSV ra thư mục review riêng trước khi điền; giữ nguyên file nằm trong bundle
vì checksum của bằng chứng đã được khóa. Tương tự, không chỉnh trực tiếp summary,
query hoặc score trong các bundle đã xuất.

Hiện hai người chưa đối chiếu độc lập gold. Kết quả model là **tạm thời**, gồm một
lần chạy trên một capture và phần cứng được ghi lại; không suy ra ưu thế có ý nghĩa
thống kê hoặc khả năng khái quát cho mạng khác. Development cho thấy Qwen 3B còn sai
phạm vi nhãn, phép tổng hợp và cú pháp; dữ liệu đã đủ để kiểm tra những lỗi đó.

Xem [hướng dẫn Windows](../../docs/NEXT_STAGE.md) để kiểm tra lại bằng replay, không
phải thu dataset hoặc gọi model lại.

Full đạt **16/80 (20%)**, B4b cao nhất **19/80 (23,75%)**; chưa đạt mục tiêu của
proposal. Full không tăng EX so với B3 và không cứu được câu nào; B4b cứu ba câu.
Một timeout model B4b được giữ trong mẫu số và latency. Kết quả chi tiết nằm trong
[bảng test](test/REPORT.md) và [báo cáo kỹ thuật](FINAL_REPORT.md).
