# Chính sách schema theo proposal

Schema chính thức của nghiên cứu là một bản ghi quan sát từ Prometheus, không phải danh sách metric suy ra từ topology.

1. SNMP Exporter lấy IF-MIB từ từng router. Prometheus gắn `job=nl_lab`, `device=R1..R4` và giữ nhãn do exporter trả về (`ifIndex`, `ifName`).
2. `labctl.py capture` xuất mẫu gốc bằng range-vector instant query và đọc `/api/v1/metadata` trong khoảng đã chọn. Inventory được lập từ series thực sự có mẫu hữu hạn trong `series.jsonl`, tránh nhận nhầm series cũ chỉ vì `/series` còn liệt kê. Những metric không có mẫu bị đánh dấu `observed_in_capture=false`.
3. Chỉ metric có `allowed_for_nl=true` và có series mới được phép làm context chính thức. Metric phụ trợ không được sinh từ topology hay được dùng làm gold query.
4. Gold query chỉ được khóa sau khi chạy tại một `eval_time` cố định trên Prometheus snapshot. Tên interface và giá trị nhãn phải lấy từ `schema.json`.

## Phạm vi metric

| Nguồn | Được phép | Ghi chú |
|---|---|---|
| IF-MIB | octets, errors, discards, operational/admin status, speed | `ifInErrors` không đồng nghĩa CRC; counter có thể bằng 0 |
| HOST-RESOURCES-MIB | CPU/storage khi agent trả dữ liệu | ghi rõ scope router và đơn vị; không tự đổi allocation unit thành byte |
| qdisc/netem/ping/cgroup | Không thuộc schema NL chính | chỉ dùng để kiểm tra/sự kiện lab nếu cần |

`ifHighSpeed` là tốc độ danh định interface, không phải giới hạn tc/netem. CPU/storage của agent trong container có thể phản ánh tài nguyên Linux dùng chung; `device` xác định agent được scrape, không chứng minh tài nguyên phần cứng riêng của router.

Nếu SNMP Exporter không trả metric mong muốn, sửa exporter/module hoặc loại câu hỏi khỏi dataset. Không tạo metric giả để lấp schema.
