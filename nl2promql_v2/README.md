# NL → PromQL v2 trên Windows

**Phiên bản trung gian đã khóa.** V2 đạt 20/20 development nhưng chỉ 26/80
(32,5%) regression trên test v1 đã lộ. Mã và bằng chứng được giữ nguyên trong
`data/experiment.v2.lock.json` và `reports/datasetfnl/v2/`. Ứng dụng hiện đang
chuyển sang `nl2promql_v3`; theo dõi [progress.md](../progress.md). Lệnh launcher
chung sẽ mở phiên bản hiện tại, không tự khôi phục giao diện v2 lưu trữ.

V2 chuyển câu hỏi thành **ý định có kiểu**, biên dịch PromQL bằng chương trình,
kiểm schema rồi thực thi trên snapshot. Mặc định `semantic` không dùng model.
V1 trong `nl2promql/` là thí nghiệm đã khóa, giữ nguyên mã và kết quả; v2 được đo
riêng. Kế hoạch và kết quả mới nhất nằm ở [progress.md](../progress.md).

## Chạy thử

Mở PowerShell từ thư mục gốc repository trên E:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/** hoặc hỏi qua CLI:

```powershell
python -B -X utf8 -m nl2promql_v2 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Thêm `--no-execute` để chỉ xem query và ý định, không tạo giá trị metric. Xem
schema thật:

```powershell
python -B -X utf8 -m nl2promql_v2 schema --capture-dir nl_lab/runtime/datasetfnl
```

Capture giữ thời điểm cố định `1796617999.0658598`, tức 07/12/2026 11:33:19 +07.
Câu hỏi “hiện tại” vẫn chỉ trả thời điểm snapshot, không đo mạng đang hoạt động.
CLI/UI không cho đổi sang thời điểm khác của capture trong phiên bản này.

## Cách diễn đạt đang hỗ trợ

Parser chuẩn hóa chữ hoa/thường, dấu tiếng Việt và khoảng trắng. Có thể dùng câu
tiếng Việt có dấu, không dấu hoặc các alias tiếng Anh sau trong phạm vi metric
hiện có. Đây là tập cách hiểu có giới hạn, không phải bộ hiểu mọi câu tự nhiên.

| Ý nghĩa | Cách gọi điển hình |
| --- | --- |
| Thiết bị | `R3`, `router 3`, `thiết bị 3`; chỉ R1–R4 đã quan sát |
| Interface | `eth1`, `cổng 1`, `port 1`, `interface 1`; phải tồn tại trên thiết bị |
| Chiều nhận | `nhận`, `đầu vào`, `inbound`, `ingress`, `receive`, `rx` |
| Chiều gửi | `gửi`, `đầu ra`, `outbound`, `egress`, `send`, `tx` |
| Trạng thái | `vận hành`, `operational status`; `quản trị`, `admin status`; up/down/testing |
| Bộ đếm | `đã nhận tổng cộng`, `đã gửi`, byte; lỗi/errors, discard; hỏi riêng từng loại |
| Cửa sổ | `5 phút`, `mười phút`, `một giờ`, `30s`, `5m`, `1h`; range 10–3600 giây |
| Phép toán | Tốc độ/rate, lượng tăng/increase, đếm thay đổi trạng thái, CPU trung bình qua cửa sổ |
| Đơn vị tốc độ | byte/s, bit/s, Kbps, Mbps, Gbps, MB/s; phân biệt bit với byte |
| Tổng hợp | Tổng, trung bình, đếm interface, nhóm theo router/interface; top/bottom k |
| Điều kiện | Lớn hơn/nhỏ hơn, ít nhất/tối đa, `>`, `<`, `>=`, `<=`, `==`, `!=`; một điều kiện mỗi câu |
| Tài nguyên | CPU theo processor hoặc trung bình agent; tỷ lệ/% used/size RAM, swap hoặc storage |

Ví dụ để thử trực tiếp:

- `R3 eth1 operational status?`
- `cho xem trang thai hoat dong cong eth1 router R3`
- `Những interface nào trong lab không ở trạng thái up?`
- `Tốc độ gửi của eth1 trên R4 trong 5 phút qua, tính Mbps?`
- `eth1 trên R4 đã gửi thêm bao nhiêu byte trong 10 phút qua?`
- `Tải CPU của từng processor do agent R1 báo cáo là bao nhiêu phần trăm?`

UI/CLI trả `intent` để kiểm thiết bị, interface, chiều, cửa sổ, phép toán, đơn vị,
lọc, nhóm và xếp hạng. `evidence` ghi chuẩn hóa và giả định. Câu đủ rõ nhưng chưa
thực thi có `generated_unexecuted`; query chạy được có `success`. Cả hai trạng
thái đều chưa tự chứng minh query đúng ý định của người hỏi.

## Hybrid tùy chọn

Nếu đã có Ollama và Qwen 3B, bật hỗ trợ model:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel -Model qwen2.5:3b-instruct-q4_k_m
python -B -X utf8 -m nl2promql_v2 ask --capture-dir nl_lab/runtime/datasetfnl --mode hybrid --model qwen2.5:3b-instruct-q4_k_m --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Hybrid chỉ gọi model khi chưa rõ cách gọi family metric. Model trả family, đoạn
bằng chứng trong câu và trạng thái cần làm rõ. **Model không sinh PromQL, chọn
selector/đơn vị hoặc viết các slot thực thi.** Parser xác định lại các slot từ câu
gốc và schema; compiler tạo truy vấn. Câu đã hiểu bằng semantic không gọi model.
Các trường hợp thiếu thông tin hoặc không hỗ trợ không được nhờ model tự điền.

Không cần tải model để dùng semantic. Nếu cần tải, dùng kho Ollama và temp trên E
theo [runbook Windows](../docs/NEXT_STAGE.md); không tải thêm vào ổ C.

## Giới hạn cần giữ khi kiểm thử

- Chỉ đọc dữ liệu; không cấu hình/restart/xóa thiết bị.
- Chưa có CRC chuyên biệt, RTT/latency, jitter, packet loss đầu-cuối, traffic packet count hoặc suy luận nguyên nhân. IF-MIB error/discard không thay thế các metric đó.
- Lưu lượng phải nêu chiều; rate/increase cần cửa sổ. Nhiều metric, nhiều ngưỡng, loại trừ hoặc các nhánh “hoặc” cần tách câu.
- R4 chỉ có eth0/eth1; R3 eth2 nối R2 và đang down ở t_eval. Không tự chọn cổng khác nếu cổng được hỏi không tồn tại.
- `ifHighSpeed=10000` Mbps là danh định, khác shaping. CPU/storage là góc nhìn agent trên tài nguyên host chung.
- Storage chưa có allocation multiplier để đổi byte/GiB; hỏi tỷ lệ hoặc phần trăm used/size. Empty và counter bằng 0 là kết quả hợp lệ.
- Chưa có truy vấn lịch sử `query_range`, hội thoại nhiều lượt hay khả năng hiểu không giới hạn ngoài các phép toán đã định nghĩa.

## Đánh giá

```powershell
python -B -X utf8 tools/evaluate_v2.py --input data/questions/development.jsonl --output-dir nl_lab/runtime/v2/development_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic
```

Output phải mới; giữ code lock và output cũ khi đổi phiên bản. Bộ test v1 đã lộ
chỉ dùng làm regression với `--regression`. Bộ paraphrase được tạo từ development
cũng là kiểm phát triển, không phải held-out độc lập. Cần đối chiếu EX, đơn vị và
các slot ý định vì nhiều query sai có thể cùng ra 0/empty trên snapshot. Gold vẫn
chờ hai thành viên duyệt độc lập; chưa tự coi tỷ lệ regression là chất lượng trên
mọi câu hỏi mới.
