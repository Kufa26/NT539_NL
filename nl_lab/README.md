# Lab SNMP cho NL → PromQL

Thư mục này là lab Linux bám sát proposal: bốn router `R1–R4`, các metric interface được lấy bằng **SNMP Exporter → Prometheus**, sau đó schema được xuất từ dữ liệu Prometheus đã quan sát. Không dùng collector Python tự tạo để thay thế IF-MIB. Các metric qdisc, ping hoặc cgroup nếu có trong môi trường khác chỉ là dữ liệu vận hành phụ trợ và không được đưa vào schema NL chính thức.

## Thành phần

- `compose.yml`: bốn router Debian chạy `snmpd`, hai host tạo tải, SNMP Exporter và Prometheus.
- `config/snmp.yml`: module `if_mib` theo IF-MIB và module HOST-RESOURCES-MIB tùy chọn.
- `config/prometheus.yml`: scrape bốn router, gắn nhãn `device=R1..R4`.
- `catalog/metrics.json`: danh sách metric proposal được phép dùng; đây là catalog chưa xác minh cho tới khi có capture Linux.
- `labctl.py` và `run_lab.sh`: khởi động, kiểm tra target, tạo tải và xuất schema.

Metric interface chính gồm `ifHCInOctets`, `ifHCOutOctets`, `ifInErrors`, `ifOutErrors`, `ifInDiscards`, `ifOutDiscards`, `ifOperStatus`, `ifAdminStatus`, `ifHighSpeed`. CPU (`hrProcessorLoad`) và storage chỉ được dùng khi SNMP agent thực sự trả series. `ifInErrors` là lỗi tổng quát của IF-MIB, không được gọi là CRC.

Tên `ifName`/`ifIndex` phải đọc từ capture; không giả định nhãn hay giá trị từ file topology. Nhãn `device` do Prometheus gắn theo target. Interface Docker có thể là `eth0`, `eth1`…; schema thật là nguồn duy nhất để viết gold query.

## Chạy trên Linux

```bash
git clone https://github.com/OWNER/REPOSITORY.git
cd REPOSITORY/nl_lab
chmod +x run_lab.sh router/entrypoint.sh host/entrypoint.sh
docker info
docker compose version
./run_lab.sh up
./run_lab.sh verify
./run_lab.sh targets
```

Lệnh `up` build router/host image và tải image `prom/snmp-exporter` cùng Prometheus. Chờ đến khi `verify` báo bốn target `up`. Xem `http://127.0.0.1:9090/targets` nếu target lỗi. Lab này cần Docker Engine rootful trên Linux; Docker Desktop/Windows không phải môi trường xác nhận.

Tạo dữ liệu lưu lượng:

```bash
./run_lab.sh traffic --duration 600 --rate 2M
./run_lab.sh traffic --duration 600 --rate 35M
```

Chạy toàn bộ profile theo proposal (khoảng 80 phút, bao gồm warmup, normal, high-load, loss, delay, interface down, recovery và backup), rồi tự xuất capture:

```bash
chmod +x collect_dataset.sh
./collect_dataset.sh dataset
```

Để kiểm tra nhanh cấu hình với tám pha 30 giây:

```bash
CAPTURE_NAME=smoke_01 ./collect_dataset.sh smoke
```

Capture được tạo sau khi các pha hoàn tất. Nếu dừng bằng `Ctrl+C`, trap của script khôi phục route chính, interface và qdisc; kiểm tra lại bằng `./run_lab.sh verify` trước khi chạy lại.

Trong khi chạy tải, có thể tạo sự kiện mạng trên router bằng Docker, sau khi xem đúng tên interface từ Prometheus:

```bash
docker compose exec router-r2 tc qdisc replace dev eth1 root netem loss 10%
docker compose exec router-r3 ip link set eth0 down
```

Không gắn nhãn sự kiện vào metric và không khẳng định `tc netem loss` làm tăng IF-MIB error counter. Ghi thời điểm sự kiện để đối chiếu với dữ liệu Prometheus.

## Đóng băng schema

Sau ít nhất một giờ dữ liệu ổn định:

```bash
./run_lab.sh capture --history 3600 --name capture_01
cat runtime/capture_01/manifest.json
cat runtime/capture_01/schema.json
```

`schema.json` được tạo từ `/api/v1/series` và `/api/v1/metadata`, gồm metric thực sự có series, kiểu, source, nhãn và các giá trị nhãn quan sát được. Chỉ các metric `allowed_for_nl=true` trong catalog được đưa vào `series_inventory`. Dùng schema này làm đầu vào cho `nl2promql`; không dùng catalog tĩnh để báo cáo kết quả chính thức.

## Lưu trữ

`runtime/` chứa TSDB volume và capture, đã được gitignore. Không commit community, log hoặc dữ liệu capture nếu repository công khai. Có thể commit `schema.json` đã kiểm tra và dữ liệu ẩn danh/nhỏ nếu nhóm cần tái lập, nhưng snapshot Prometheus và raw series nên lưu ngoài GitHub (Git LFS hoặc kho lưu trữ riêng).

## Dừng lab

```bash
./run_lab.sh down
```

Chạy kiểm tra Python của phần NL từ thư mục gốc repository; lab thực tế chỉ được xác nhận sau khi chạy trên Linux và có capture hoàn chỉnh.
