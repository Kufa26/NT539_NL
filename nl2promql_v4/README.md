# NL → PromQL v4 trên Windows

V4 đã hoàn tất cải thiện parser/compiler sau khi v3 cho thấy giới hạn với cách
diễn đạt mới. Không sửa mã v1/v2/v3 đã khóa; mọi điểm và lỗi lịch sử giữ nguyên.
Mặc định `semantic` không gọi model. Tiến trình và số đo:
[progress.md](../progress.md).

## Chạy ứng dụng

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/**. Replay, UI, CLI, model tùy chọn và đánh giá chạy
native Windows. Download/temp/cache/log của launcher trên ổ E; không cần tải
model hoặc thu dataset mới cho nhánh semantic.

```powershell
python -B -X utf8 -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Thêm `--no-execute` để chỉ kiểm ý định/query mà không trả số liệu metric.
`--capture-dir` cung cấp schema thực tế và thời điểm khóa
`1796617999.0658598` (07/12/2026 11:33:19 +07); đây là dữ liệu snapshot,
không phải trạng thái mạng hiện tại.

## Hiểu câu hỏi và tạo query

Parser chuẩn hóa tiếng Việt có dấu/không dấu, chữ hoa/thường và alias tiếng Anh.
Ý định có kiểu giữ family metric, thiết bị/interface, chiều nhận/gửi, cửa sổ,
đơn vị, phép toán, lọc, nhóm và xếp hạng. Compiler tạo PromQL từ các slot đã
kiểm tra; không dùng bảng tra câu hỏi sang gold.

| Phạm vi | Cách gọi và phép toán điển hình |
| --- | --- |
| Định danh | R1–R4, router/thiết bị; ethN/cổng/port theo tổ hợp quan sát được |
| Trạng thái | Vận hành và quản trị, up/down/testing, mã enum, đếm/thay đổi |
| Lưu lượng | Gửi/nhận, inbound/outbound/rx/tx, counter gốc, rate/increase/resets |
| Thời gian | Số hoặc chữ, giây/phút/giờ, 30s/5m/1h; range 10–3600 giây |
| Đơn vị | Byte/s, bit/s, Kbps/Mbps/Gbps/MB/s; counter/increase theo byte |
| Tổng hợp | Sum/avg/min/max/count/stddev, theo thiết bị/interface, top/bottom k |
| Kết hợp | Tổng/hiệu/tỷ số hai chiều và phép kết hợp trạng thái được định nghĩa |
| Tài nguyên | CPU processor/agent, storage raw used/size hoặc tỷ lệ, phép thời gian hỗ trợ |

V4 mở rộng quy tắc tổng quát cho số nhiều tiếng Anh, dạng discard, đơn vị,
xếp hạng bằng số viết chữ, nhóm theo thiết bị, đếm giá trị khác 0 và phân biệt
counter gốc với tốc độ. Tập cách hiểu vẫn có giới hạn; xem `intent`, `evidence`,
PromQL và đơn vị để kiểm ý nghĩa. `success` chỉ xác nhận query chạy được.

Ví dụ:

- `cho xem trang thai hoat dong cong eth1 router R3`
- `Những interface nào trong lab không ở trạng thái up?`
- `Tốc độ gửi của eth1 trên R4 trong 5 phút qua, tính Mbps?`
- `eth1 trên R4 đã gửi thêm bao nhiêu byte trong 10 phút qua?`

## Hybrid tùy chọn

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
```

Đổi mặc định/`-WithModel`, cổng hoặc capture cần `stop` trước `start`; launcher
từ chối dùng lại UI có cấu hình khác. Mode mặc định vẫn semantic.

Hybrid chỉ hỏi model khi chưa nhận diện được cách gọi metric family. Model trả
family, evidence span trích nguyên văn và trạng thái làm rõ; **không nhận PromQL,
selector, đơn vị, ngưỡng/cửa sổ/aggregation từ model**. Parser xác định mọi slot
thực thi từ câu gốc và schema; compiler tạo query. Thiếu thông tin hoặc metric
ngoài schema không được model tự đoán.

## Giới hạn dữ liệu

- Chỉ đọc metric, không điều khiển thiết bị. Câu mơ hồ hoặc ngoài quy tắc được làm rõ.
- Chưa đo CRC chuyên biệt, latency/RTT, jitter, loss đầu-cuối hay nguyên nhân sự cố. Error/discard IF-MIB không thay thế các metric đó.
- `ifHighSpeed=10000` Mbps là danh định, khác shaping. CPU/storage có thể dùng chung host.
- Storage thiếu allocation multiplier: không tự đổi byte/GiB. Giữ đơn vị gốc hoặc tỷ lệ.
- Empty/zero hợp lệ được giữ; không bỏ điều kiện để ép có dữ liệu. Chưa có query_range hoặc hội thoại nhiều lượt.

## Đánh giá đúng phiên bản

```powershell
python -B -X utf8 tools/evaluate_v4.py --input data/questions/development.jsonl --output-dir nl_lab/runtime/v4/development_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic
```

Output phải mới. Khóa v4 dùng tên riêng `data/experiment.v4.lock.json`; không
resume phiên bản cũ bằng code mới. Bộ 80 test v1 và challenge sau khóa v3 đều
đã được xem khi phát triển v4: mọi đo lại là regression đã thích nghi, không
phải test độc lập. Gold chưa được hai người review. Muốn đo khái quát cần giữ
khóa hiện tại và dùng câu hỏi mới chưa được mở để chỉnh parser.

V3 đạt 80/80 regression đã thích nghi nhưng chỉ 9/20 EX + đơn vị ở challenge
mới; [bằng chứng](../reports/datasetfnl/v3/postfreeze_challenge/REPORT.md) giữ
toàn bộ lỗi để giải thích vì sao cần phiên bản này.

V4 đã đo sáu bộ, gồm 198/198 câu đúng EX + đơn vị và 32/32 guard đúng; regression
80/80 và challenge v3 đã lộ nay 20/20. Cả 153 kết quả khác rỗng/khác toàn 0 khớp.
Slot câu trả lời khớp 98/98; tính cả metadata guard dừng sớm là 98/102, vì bốn
guard hợp lệ chưa phân tích tiếp slot. 77 test v4, 294 test toàn bộ phiên bản
và 90 ca HTTP thật đạt. Đây là regression phát triển đã thích nghi, chưa phải
test độc lập hay đo chất lượng LLM. [Báo cáo v4](../reports/datasetfnl/v4/REPORT.md)
ghi provenance, khóa và số đo đầy đủ.
