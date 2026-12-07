# Kịch bản demo trên capture đã có

Demo dùng `datasetfnl` tại `1796617999.0658598`, không phải mạng đang chạy trực tiếp.
Khởi động từ thư mục gốc repository:

```bash
python3 nl_lab/labctl.py replay --capture-dir nl_lab/runtime/datasetfnl
python3 tools/check_question_set.py
NL_MODEL=qwen2.5:3b-instruct-q4_k_m python3 -m nl2promql.web \
  --capture-dir nl_lab/runtime/datasetfnl
```

Mở `http://127.0.0.1:8765`. B2 không cần model. Full cần Ollama đang chạy và model
có sẵn. Nếu muốn đối chiếu lại toàn bộ kết quả trước buổi demo mà không chạy LLM:

```bash
python3 tools/rescore_benchmark.py reports/datasetfnl/test \
  --capture-dir nl_lab/runtime/datasetfnl \
  --output nl_lab/runtime/demo_rescore.json
```

## Trình tự trình bày 6–8 phút

| Thời gian | Thao tác | Điều cần giải thích |
| --- | --- | --- |
| 0:00–1:00 | Mở trang, chỉ schema/time/mode | 12 metric, snapshot cố định, dữ liệu được truy nguyên |
| 1:00–2:00 | B2: `Những interface nào trong lab không ở trạng thái up?` | Query `ifOperStatus != 1`; tại t_eval có R3 eth2 down |
| 2:00–3:00 | B2: `eth1 trên R4 đã gửi thêm bao nhiêu byte trong 10 phút qua?` | `increase` trên counter, chiều gửi, cửa sổ, byte |
| 3:00–4:00 | B2: `Interface nào trên R3 có lỗi đầu vào tăng trong một giờ qua?` | Empty hợp lệ; giữ bộ lọc, không bịa số liệu |
| 4:00–5:00 | Full: `Trạng thái vận hành của eth1 trên R3 là gì?` | Schema/few-shot → JSON → validator → Prometheus; hiển thị query và đơn vị |
| 5:00–6:00 | Mở báo cáo test và biểu đồ | Phân biệt status success với EX; nêu đúng độ chính xác đo được |
| 6:00–8:00 | Mở log exercise repair riêng | Ứng viên đầu được đưa lỗi chủ động; các lần sửa mới là phản hồi model thật |

Các câu demo lấy từ development, không phải câu test được chọn sau khi xem điểm.
Một lần Full trước đây trả lời đúng không bảo đảm mọi lần sinh đều đúng. Khi model
trả sai, giữ log và đối chiếu query; không đổi sang kết quả ghi sẵn mà gọi là live.
B2 chưa hỗ trợ câu `Interface nào trên R2 có discard đầu ra lớn hơn 0?`; UI trả
yêu cầu làm rõ. Có thể dùng câu đó để minh họa phạm vi baseline, không gọi là empty.

Kiểm tra HTTP của các câu B2 trên giao diện đang chạy:

```bash
python3 tools/check_ui.py --capture-dir nl_lab/runtime/datasetfnl \
  --output nl_lab/runtime/ui_check.json
```

Ca này kiểm tra bốn câu được hỗ trợ (gồm empty) và một câu bị từ chối rõ ràng;
không gọi model và không phải phép đo độ chính xác của Full.

## Các ý cần nói rõ

Query chạy được vẫn có thể bỏ điều kiện, nhầm metric, sai hướng lưu lượng, hàm,
đơn vị hoặc tổng hợp. Repair chỉ nhận lỗi contract/schema/API; nó không được xem
gold test để sửa ngữ nghĩa. Empty hợp lệ không tự kích hoạt repair. Tối đa ba lần
sửa sau lần sinh đầu, tức bốn ứng viên.

`ifHighSpeed` là 10000 Mbps danh định trong capture, không phải băng thông shaping.
`ifInErrors` không đồng nghĩa CRC. Counter lỗi/discard bằng 0 không chứng minh phát
hiện được một sự cố SNMP dương. CPU/storage là số agent nhìn thấy trên host dùng
chung; storage raw không có hệ số để tự đổi byte.

## Exercise repair riêng

```bash
python3 tools/exercise_repair.py --capture-dir nl_lab/runtime/datasetfnl \
  --model qwen2.5:3b-instruct-q4_k_m \
  --output nl_lab/runtime/repair_demo.json
```

Công cụ thử nhãn sai, metric sai, lỗi cú pháp và JSON không đủ trường. Kết quả có
thể sửa đúng hoặc thất bại; giữ cả hai. Không cộng các trường hợp này vào EX của
benchmark tự nhiên. Chạy riêng sau benchmark để tránh ảnh hưởng latency.

## Quay video và xử lý trục trặc

Quay toàn bộ cửa sổ UI và phần báo cáo; nói rõ ngày, capture, model và trạng thái
gold chưa được hai người đối chiếu. Có thể dùng công cụ quay màn hình của hệ điều
hành; repository chỉ cung cấp kịch bản, chưa có video được ghi.

Nếu 9091 từ chối kết nối, khởi động lại replay và kiểm tra `/-/ready` trước khi demo.
Nếu Ollama/model không sẵn, B2 và rescore vẫn dùng được; không trình bày nó thành
Full. Giữ capture gốc và chỉ chạy Prometheus trên bản sao replay.
