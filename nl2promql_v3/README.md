# NL → PromQL v3 trên Windows

**Phiên bản đã khóa, giữ để truy nguyên.** Kiểm 20 câu do agent khác soạn sau
khi khóa chỉ đạt 9/20 EX + đơn vị (10/20 EX), cùng 4/4 guard; mức 80/80 trên
regression đã thích nghi không đại diện mọi cách diễn đạt mới. V4 đang sửa
grammar ở package riêng; xem [progress.md](../progress.md). Lệnh launcher chung
sẽ dùng phiên bản ứng dụng hiện tại, không tự khôi phục UI v3 lưu trữ.

V3 chuẩn hóa câu hỏi, nhận diện **ý định có kiểu**, biên dịch PromQL bằng chương
trình và truy vấn snapshot. Mặc định `semantic` không cần model. Replay, CLI, UI,
Ollama tùy chọn và đánh giá chạy trên Windows; không cần Docker để dùng capture.

V3 đạt **80/80 EX và đơn vị trên regression đã lộ sau khi thích nghi**. Tổng năm
bộ phát triển/regression có 178/178 câu trả lời đúng và 28/28 guard làm rõ đúng.
Đây là kết quả parser/compiler trên các bộ đã dùng phát triển, chưa xác nhận
khả năng khái quát hoặc mục tiêu LLM của proposal. V1/v2 và các khóa cũ được giữ
nguyên. Chi tiết: [báo cáo v3](../reports/datasetfnl/v3/REPORT.md),
[progress.md](../progress.md).

## Khởi động

Mở PowerShell tại thư mục gốc dự án:

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/**. Câu hỏi qua CLI:

```powershell
python -B -X utf8 -m nl2promql_v3 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Thêm `--no-execute` để xem ý định/query mà không tạo giá trị metric. Xem schema:

```powershell
python -B -X utf8 -m nl2promql_v3 schema --capture-dir nl_lab/runtime/datasetfnl
```

Thời điểm snapshot cố định `1796617999.0658598`, tức 07/12/2026 11:33:19 +07.
Hỏi “hiện tại” vẫn trả snapshot lịch sử và nêu cảnh báo. CLI/UI khóa theo
`manifest.eval_time`, không đo mạng đang hoạt động và không đổi sang giờ khác.

## Phạm vi ngôn ngữ và phép toán

Parser hỗ trợ tiếng Việt có dấu/không dấu, chữ hoa/thường, khoảng trắng và alias
tiếng Anh trong phạm vi 12 metric thực tế. Các slot thiết bị/interface, chiều,
cửa sổ, đơn vị, phép toán, lọc, nhóm và xếp hạng được trích trước khi compiler
tạo truy vấn. Không có bảng tra câu hỏi sang gold.

| Ý nghĩa | Cách gọi điển hình |
| --- | --- |
| Thiết bị/interface | R3, router 3, thiết bị 3; eth1, cổng 1, port 1; phải có trong schema |
| Chiều nhận/gửi | nhận/đầu vào/inbound/ingress/rx; gửi/đầu ra/outbound/egress/tx |
| Trạng thái | vận hành/operational status; quản trị/admin status; up/down/testing |
| Counter | Giá trị tích lũy, tốc độ `rate`, lượng tăng `increase`, số lần reset `resets` |
| Thời gian | 5 phút, mười phút, một giờ, 30s/5m/1h; range 10–3600 giây |
| Tốc độ | byte/s, bit/s, Kbps, Mbps, Gbps, MB/s; phân biệt bit với byte |
| Tổng hợp | Sum/avg/min/max/count/stddev, nhóm theo thiết bị/interface, top/bottom k |
| Điều kiện | Lớn hơn/nhỏ hơn/ít nhất/tối đa hoặc toán tử số; kết hợp trạng thái được định nghĩa |
| Hai chiều | Tổng, hiệu, trị tuyệt đối hiệu, tỷ số hoặc so sánh nhận/gửi khi nêu rõ |
| CPU | Theo processor/agent, trung bình/cực trị theo thời gian, xếp hạng và đếm |
| Storage | Used/size gốc, tỷ lệ/phần trăm dùng hoặc còn trống; tên/nhóm storage theo schema |

Một số phép kết hợp được hỗ trợ có chủ đích; câu chứa nhiều phạm vi hoặc điều
kiện chưa có quy tắc rõ vẫn được yêu cầu làm rõ. Hãy kiểm trường `intent`,
`evidence`, query và đơn vị hiển thị thay vì chỉ nhìn trạng thái chạy thành công.

Ví dụ thử:

- `R3 eth1 operational status?`
- `cho xem trang thai hoat dong cong eth1 router R3`
- `Những interface nào trong lab không ở trạng thái up?`
- `Tốc độ gửi của eth1 trên R4 trong 5 phút qua, tính Mbps?`
- `eth1 trên R4 đã gửi thêm bao nhiêu byte trong 10 phút qua?`
- `Tải CPU của từng processor do agent R1 báo cáo là bao nhiêu phần trăm?`

`generated_unexecuted` nghĩa là query đã tạo/kiểm schema nhưng chưa có kết quả
metric. `success` nghĩa là query thực thi được; đúng ngữ nghĩa cần đối chiếu với
ý định/gold. Empty hợp lệ được giữ nguyên; không bỏ điều kiện để ép có dữ liệu.

## Hybrid tùy chọn

Nếu đã có Ollama và Qwen 3B:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
```

Khi đổi cấu hình mặc định/`-WithModel`, cổng hoặc capture, dừng UI launcher quản
lý trước khi chạy lại. Launcher từ chối dùng lại process có cấu hình khác. UI
bàn giao đang cho phép model nhưng vẫn chọn semantic làm mode mặc định.

Hybrid chỉ gọi model khi chưa nhận diện được cách gọi metric family. Model trả
family, đoạn bằng chứng trích nguyên văn và trạng thái cần làm rõ. **Model không
sinh PromQL, selector, đơn vị, ngưỡng, cửa sổ hay aggregation để thực thi.** Parser
xác định các slot từ câu gốc/schema, compiler tạo query. Thiếu dữ kiện hoặc
metric ngoài schema vẫn phải làm rõ. Ba probe phát triển thật có 2 câu đúng và
1 làm rõ an toàn; không cộng vào benchmark semantic.

Không cần tải model mới để chạy semantic. Download/temp/log/cache do launcher
tạo ở ổ E. Nếu cần cài model, đặt kho Ollama trên E trước khi chạy server theo
[runbook](../docs/NEXT_STAGE.md), tránh tải vào ổ C.

## Giới hạn metric

- Chỉ đọc dữ liệu, không cấu hình/restart/xóa thiết bị.
- Chưa đo CRC chuyên biệt, RTT/latency, jitter, loss đầu-cuối, traffic packet count hoặc nguyên nhân sự cố. Error/discard IF-MIB không thay thế các metric đó.
- Phạm vi router/interface phải tồn tại; R4 chỉ có eth0/eth1. Không đổi sang cổng khác khi tên được hỏi sai.
- `ifHighSpeed=10000` Mbps danh định, khác shaping. CPU/storage có thể dùng chung host; không coi là phần cứng độc lập mỗi router.
- Storage gốc chưa có allocation multiplier: giữ đơn vị gốc hoặc tỷ lệ, không tự đổi byte/GiB. Raw storage có thể được báo đơn vị `unknown`.
- Chưa hỗ trợ truy vấn `query_range`, hội thoại nhiều lượt hoặc hiểu không giới hạn mọi cấu trúc câu.

## Đánh giá và kiểm giao diện

```powershell
python -B -X utf8 tools/evaluate_v3.py --input data/questions/development.jsonl --output-dir nl_lab/runtime/v3/development_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic
python -B -X utf8 tools/check_windows_ui.py --input data/questions/development.jsonl --capture-dir nl_lab/runtime/datasetfnl --output nl_lab/runtime/windows/ui_check_01.json
```

Output đánh giá phải mới; giữ `data/experiment.v3.lock.json` và kết quả cũ khi
đổi phiên bản. Bộ test v1 đã lộ chỉ chạy với `--regression`; các bộ paraphrase,
resource và targeted cũng là dữ liệu phát triển. Gold chờ hai người review độc
lập. Muốn đánh giá độc lập cần giữ khóa hiện tại và dùng bộ câu mới chưa đọc để
chỉnh parser. EX trùng trên snapshot nhiều zero/empty chưa đủ chứng minh hai
query tương đương ý nghĩa; kiểm cả đơn vị và slot.

Đã qua 60 test v3, 12 test launcher và 66 kiểm tra HTTP thật. Toàn bộ dự án có
217 test offline đạt. Bằng chứng ở
[verification.json](../reports/datasetfnl/v3/verification.json).
