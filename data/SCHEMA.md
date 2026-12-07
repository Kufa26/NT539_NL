# Schema thực nghiệm datasetfnl

Capture gốc nằm trong `nl_lab/runtime/datasetfnl/`, không sửa khi phát triển ứng dụng.
Tham chiếu máy đọc: `data/capture_reference.json`. Thời điểm chung cho mọi câu chính:
`1796617999.0658598` (07/12/2026 11:33:19 +07). Mọi cửa sổ kết thúc tại thời điểm này.

[schema.datasetfnl.json](schema.datasetfnl.json) là bản sao nguyên vẹn schema trong
capture để kiểm tra offline và quản lý phiên bản. Hash file khớp tham chiếu capture;
nó không chứa raw samples hoặc TSDB. `python -B -X utf8 tools/check_question_set.py` kiểm tra
cả 100 câu theo inventory này mà không cần Docker/model/dataset local.

| Metric | Loại | Đơn vị và cách dùng |
| --- | --- | --- |
| ifHCInOctets, ifHCOutOctets | counter | Byte tích lũy; rate → byte/s; nhân 8 → bit/s; increase → byte tăng |
| ifInErrors, ifOutErrors | counter | Lỗi IF-MIB, không phải CRC; trong capture này luôn 0 |
| ifInDiscards, ifOutDiscards | counter | Gói bị loại tại interface; luôn 0, không phải loss iperf/netem |
| ifOperStatus | gauge | 1 up, 2 down, 3 testing, 4 unknown, 5 dormant, 6 notPresent, 7 lowerLayerDown |
| ifAdminStatus | gauge | 1 enabled, 2 disabled, 3 testing |
| ifHighSpeed | gauge | Mbps danh định; tất cả 10000; không phải shaping 10/20 Mbps |
| hrProcessorLoad | gauge | Phần trăm trung bình một phút theo processor; dùng avg by(device) nếu hỏi trung bình agent |
| hrStorageUsed, hrStorageSize | gauge | Allocation unit; chỉ dùng tỷ lệ used/size cùng định danh; chưa đổi byte/GiB |

IF-MIB có `job="nl_lab"`, nhãn `device,ifName,ifIndex,instance`. Tài nguyên có
`job="nl_lab_resources"`, thêm `hrDeviceIndex` cho CPU, `hrStorageIndex,hrStorageDescr`
cho storage. Lọc `hrStorageDescr="Physical memory"` khi hỏi RAM. CPU/storage là góc nhìn
SNMP agent lên host Linux dùng chung, không chứng minh phần cứng riêng từng router.

| Agent | Interface và đầu kia |
| --- | --- |
| R1 | eth0–H1; eth1–R2; eth2–R4 |
| R2 | eth0–R1; eth1–R3 |
| R3 | eth0–R4; eth1–H2; eth2–R2 |
| R4 | eth0–R1; eth1–R3 |

Schema có 12 metric / 194 series: 90 IF-MIB, 8 CPU, 48 size và 48 used.
Raw còn metric phụ trợ; chúng không được dùng làm schema NL.

Tại t_eval, pha cuối đi tuyến dự phòng; R3 eth2 không up. Các câu một giờ bao gồm nhiều
pha, còn câu 5 phút chủ yếu phản ánh tuyến dự phòng. Tổng lưu lượng các interface/hop
có thể đếm cùng gói nhiều lần, không gọi đó là thông lượng đầu-cuối duy nhất.
Không suy ra nguyên nhân sự cố từ trạng thái/lưu lượng đơn lẻ.

Kết quả rỗng là hợp lệ nếu điều kiện không có đối tượng thỏa mãn; không bỏ bộ lọc để
làm kết quả có dữ liệu. Counter lỗi bằng 0 vẫn là dữ liệu thật. Thống kê empty/zero
được báo riêng để tránh diễn giải EX quá mức trên capture ít lỗi SNMP.
