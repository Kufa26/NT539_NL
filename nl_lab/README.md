# Lab dữ liệu cho NL → PromQL

Lab để dựng mạng, tạo sự kiện, thu metric thật và đóng gói dữ liệu cho phần NL trong proposal Nhóm 7. Chạy trên **Linux** và không cần LLM/API key.

Hệ thống gồm 4 router Linux trong network namespace, công cụ tạo tải `iperf3`, điều khiển liên kết bằng `tc` và thu thập dữ liệu qua Prometheus. Kiến trúc và quy tắc dữ liệu được trình bày tại [docs/DESIGN.md](docs/DESIGN.md).

## 1. Topology và dữ liệu thu được

```text
                      eth1 R2 eth2
                     /           \
H1 -- eth1 R1 eth2 --/             \-- eth1 R3 eth3 -- H2
             eth3 --\             /-- eth2
                     \           /
                      eth1 R4 eth2
```

- Tuyến chính: `H1 → R1 → R2 → R3 → H2`, hai liên kết giữa router giới hạn 10 Mbps.
- Tuyến dự phòng: `H1 → R1 → R4 → R3 → H2`, hai liên kết giữa router giới hạn 20 Mbps.
- Liên kết host–router giới hạn 100 Mbps. Mọi liên kết có netem shaper và độ trễ nền.
- 4 router, **10 interface router**; interface của H1/H2 dùng tạo tải/probe, không trộn vào metric router.
- Collector và Prometheus mặc định lấy mẫu mỗi 5 giây. Địa chỉ, nhãn interface, peer và route nằm trong [config/topology.json](config/topology.json).

| Nhóm | Metric | Nguồn và cách sử dụng |
| --- | --- | --- |
| Lưu lượng | `ifHCInOctets`, `ifHCOutOctets` | Counter byte thật từ kernel; dùng `8 * rate(...[5m])` cho bit/giây |
| Lỗi và discard | `ifInErrors`, `ifOutErrors`, `ifInDiscards`, `ifOutDiscards` | Counter lỗi/drop do kernel báo cáo, có thể bằng 0 suốt lượt chạy |
| Trạng thái | `ifOperStatus`, `ifAdminStatus` | Trạng thái vận hành và quản trị; up=1, down=2, xem thêm mã khác trong catalog |
| Inventory | `ifInfo`, `ifHighSpeed` | Peer của interface và dung lượng shaper danh định; không phải tốc độ NIC vật lý |
| Hàng đợi | `lab_qdisc_drops_total` | Gói bị root qdisc loại; phân biệt với lỗi RX/CRC |
| Probe H1 → H2 | `lab_probe_packet_loss_ratio`, `lab_probe_rtt_seconds`, `lab_probe_success` | Mất gói và RTT từ ping thật; không có phản hồi thì không xuất RTT giả |
| Tài nguyên lab | `lab_container_cpu_usage_seconds_total`, `lab_container_memory_usage_bytes`, `lab_container_memory_limit_bytes` | Toàn container chứa lab; **không phải CPU/RAM riêng từng router** |
| Chất lượng thu thập | `lab_device_collection_success`, `lab_probe_collection_success`, `lab_sample_timestamp_seconds`, `lab_collection_duration_seconds` | Phát hiện lỗi collector, dữ liệu cũ hoặc vòng đo quá chậm |

Metric interface có nhãn `device`, `ifName`, `ifIndex`; Prometheus bổ sung `job="nl_lab"`, `lab="nl-promql"`, `instance`. `ifInfo` có thêm `peer_device`, `peer_ifName`. `ifIndex` có thể thay đổi sau khi dựng lại lab, vì vậy câu hỏi/gold query nên ưu tiên `device` và `ifName`.

**Giới hạn cần giữ khi làm NL:** đây là router phần mềm dùng chung kernel/container, không phải image router thương mại hay bộ thu SNMP. Các tên `if...` được chuẩn hóa từ Linux để giữ ngữ nghĩa cần cho PromQL. `ifInErrors` không đo riêng CRC; `tc netem loss` không bảo đảm làm tăng `ifInErrors`. Dùng qdisc drop và probe loss cho kịch bản mất gói thật.

## 2. Yêu cầu Linux

- Khuyến nghị Ubuntu 22.04/24.04 hoặc Linux tương đương, Docker Engine với Docker Compose V2 hiện hành, hỗ trợ `cgroup: private`.
- Python 3.10+ trên máy chạy lệnh; không cần cài thư viện Python bằng pip.
- Docker daemon đang chạy và tài khoản có quyền dùng Docker. Kiểm tra `docker info`, `docker compose version`.
- Kernel có network namespace, veth và `sch_netem`. Nếu kernel không tự nạp module, chạy trên Linux host: `sudo modprobe veth` và `sudo modprobe sch_netem`.
- Dành khoảng 2 vCPU, 2 GB RAM và vài GB trống cho cả Docker/Prometheus/log. Container lab mặc định giới hạn 2 CPU, 512 MiB; Prometheus dùng tài nguyên riêng.

Lab container dùng `privileged` để tạo namespace/veth/tc bên trong nó. Các thao tác mạng và quản lý tiến trình được giới hạn trong container lab. Container giao tiếp với Prometheus qua mạng Docker và xuất endpoint ra localhost.

## 3. Lấy mã nguồn và khởi động trên Linux

Sau khi push repository lên GitHub, trên máy Linux clone repository và vào đúng thư mục lab. Thay URL và tên repository mẫu bằng địa chỉ repository của nhóm:

```bash
GITHUB_URL="https://github.com/OWNER/REPOSITORY.git"
REPOSITORY_DIRECTORY="REPOSITORY"
git clone "$GITHUB_URL"
cd "$REPOSITORY_DIRECTORY/nl_lab"
docker info
docker compose version
python3 --version
python3 -B -m unittest discover -s tests -v
python3 labctl.py up
python3 labctl.py verify
```

Chạy các lệnh trong đúng một working copy của repository trên Linux. Không cần ZIP, pip package, LLM hoặc API key. `up` sẽ build image collector, tải image Prometheus và chờ lab có dữ liệu cùng Prometheus scrape thành công. Docker daemon phải đang chạy và tài khoản cần quyền sử dụng Docker.

- Prometheus: `http://127.0.0.1:9090`, target tại `/targets`.
- Exporter: `http://127.0.0.1:8000/metrics`.
- Schema có mô tả tiếng Việt, kiểu, đơn vị và giá trị nhãn thật: `http://127.0.0.1:8000/schema`.

Nếu trùng cổng, đặt biến môi trường **trước** khi chạy CLI; giữ chúng cho các lệnh tiếp theo:

```bash
export LAB_PORT=18000
export PROMETHEUS_PORT=19090
python3 labctl.py up
```

## 4. Chạy kiểm tra nhanh trước

```bash
python3 labctl.py run --profile smoke --run-id smoke_01 --wait
python3 labctl.py capture --run-id smoke_01
```

Lượt smoke có 8 giai đoạn × 30 giây, tổng khoảng 4 phút cộng thời gian chuyển giai đoạn. Capture nằm tại `runtime/runs/smoke_01/`. Đây là kiểm tra cấu hình và định dạng dữ liệu; **chưa đủ lịch sử để đánh giá câu hỏi 1 giờ**. Những tên run/capture đã tồn tại không bị ghi đè; dùng `smoke_02` khi chạy lại.

`--wait` chỉ theo dõi; lượt chạy nằm trong container. Đóng terminal hoặc Ctrl+C ở CLI không tự dừng lượt chạy. Dùng `python3 labctl.py status` để xem tiếp và `python3 labctl.py cancel` để hủy, khôi phục interface/route/qdisc.

## 5. Thu dataset phục vụ NL

```bash
python3 labctl.py run --profile dataset --run-id dataset_01 --wait
python3 labctl.py capture --run-id dataset_01
```

| Giai đoạn | Thời lượng | Tác động |
| --- | --- | --- |
| Warmup | 10 phút | Tạo dữ liệu nền với UDP 2 Mbps |
| Normal | 10 phút | Tuyến chính, UDP 2 Mbps |
| High load | 15 phút | UDP chào tải 35 Mbps vào tuyến giới hạn 10 Mbps |
| Packet loss | 10 phút | Netem loss 10% ở `R2/eth2`, UDP 2 Mbps |
| Delay | 10 phút | Tăng delay mỗi chiều trên liên kết R2–R3 lên 120 ms |
| Interface down | 5 phút | Tắt quản trị `R3/eth1`, chưa đổi route, để quan sát mất kết nối |
| Recovery | 10 phút | Khôi phục interface, qdisc và tuyến chính |
| Backup | 10 phút | Đổi route hai chiều sang R4, tắt `R3/eth1`; lưu lượng vẫn có đường thay thế |

Tổng thời gian giữ kịch bản là **80 phút**, chưa tính thao tác chuyển giai đoạn. Không cam kết tỷ lệ mất gói đo được đúng 10% hoặc throughput bằng tốc độ chào tải: đó là số đo thực tế, phụ thuộc lấy mẫu, kernel và tài nguyên máy.

Mỗi giai đoạn bắt đầu từ cấu hình nền. Thay root qdisc có thể reset `lab_qdisc_drops_total`; PromQL `rate`/`increase` xử lý counter reset, nhưng số drop ở sát thời điểm thay qdisc có thể không được scrape kịp. Đây là giới hạn độ phân giải đo, không phải bộ đếm CRC.

`manifest.eval_time` được chọn trong giai đoạn cuối, cách thời điểm dự kiến khôi phục ít nhất hai scrape interval. Vì vậy ở thời điểm đánh giá này, tuyến dự phòng đang hoạt động, `R3/eth1` đang tắt và có lịch sử của các sự kiện trước đó. Sau khi kết thúc, lab tự khôi phục, nhưng truy vấn lịch sử tại `eval_time` vẫn thấy trạng thái của giai đoạn cuối.

Capture mặc định:

1. Xuất schema với nhãn quan sát được trong khoảng dữ liệu.
2. Xuất chuỗi thời gian bằng range-vector instant query, giữ **timestamp scrape gốc**, không resample bằng `query_range`.
3. Lưu log và kết quả iperf của lượt chạy.
4. Chạy 20 truy vấn ví dụ để kiểm tra schema/cú pháp; chúng là câu development ban đầu, chưa phải gold đã duyệt.
5. Tạo snapshot Prometheus **bao gồm head** và sao chép ra thư mục capture.
6. Lưu timestamp UTC, phiên bản Prometheus, cấu hình, hash nguồn và hash các file dữ liệu.

Chỉ coi bộ thu thập đủ điều kiện cho bước đánh giá tiếp theo khi manifest có `status="complete"`, `checks_passed=true`, `one_hour_history_available=true` và lượt chạy không có lỗi chất lượng chưa giải thích. `one_hour_history_available` kiểm tra lịch sử của cả 10 interface, không chỉ một mẫu bất kỳ. Vẫn cần hai thành viên rà soát gold query và phân bố câu hỏi độc lập.

## 6. Dữ liệu được quản lý ở đâu?

```text
nl_lab/
  compose.yml                    # Lab + Prometheus đang thu thập
  compose.replay.yml             # Prometheus riêng để phát lại snapshot
  config/                        # Topology, cấu hình scrape/replay
  lab/                           # Dựng mạng, collector, exporter, kịch bản
  catalog/
    metrics.json                 # Loại metric, đơn vị, mô tả, từ đồng nghĩa NL
    questions.examples.json      # 20 câu hỏi L1–L5 để bắt đầu development
  runtime/                       # Sinh khi chạy, được gitignore
    live/
      samples.jsonl              # Mẫu từ collector, nhãn, giá trị, lỗi, phase
      events.jsonl               # Bắt đầu/kết thúc/hủy/lỗi của kịch bản
      runs/<run_id>/
        run.json                 # Manifest lượt tạo dữ liệu
        *.iperf.json             # Kết quả từ client iperf3 thật
    runs/<capture_id>/
      manifest.json              # t_eval, lịch sử, trạng thái, hash file
      schema.json                # Context schema/label cho mô hình NL
      series.jsonl               # Nhãn + các cặp [timestamp, value] nguyên gốc
      prometheus_metadata.json   # Metadata do Prometheus cung cấp
      prometheus_build.json      # Phiên bản Prometheus
      checks.json                # Kiểm tra chất lượng tại t_eval
      example_results.jsonl      # Câu hỏi, PromQL ví dụ, kết quả thực thi
      scenario/                  # Thông tin lượt chạy và kết quả iperf
      logs/                      # Bản sao log collector/sự kiện
      snapshot/                  # TSDB dùng khôi phục và chạy lại PromQL
```

`schema.json` là đầu vào trực tiếp cho bước chọn metric/label và tạo prompt. `snapshot/` cung cấp môi trường thực thi gold và query sinh ra. `series.jsonl` phục vụ kiểm tra/xử lý dữ liệu ngoài Prometheus; nó **không tự thay thế được Prometheus để thực thi PromQL**. Log live có thể chứa nhiều lượt chạy; dùng `run_id` và timestamp để lọc.

Log collector/sự kiện xoay vòng ở 32 MiB/file, giữ tối đa 8 bản cũ cho mỗi loại. TSDB giữ 15 ngày. Capture và snapshot đã xuất không tự bị xóa; cần theo dõi dung lượng và giữ bản dataset dùng cho báo cáo. Với lượt chạy rất dài hơn cửa sổ log, một phần log đầu có thể đã xoay vòng; dữ liệu TSDB và native samples vẫn theo retention riêng.

Nếu capture bị lỗi, thư mục `<capture_id>.partial` được giữ để xem nguyên nhân trong `manifest.json`. Chạy lại với tên khác:

```bash
python3 labctl.py capture --run-id dataset_01 --name dataset_01_retry
```

Có thể dùng `--no-snapshot` để xuất nhẹ phục vụ debug, nhưng bundle này không có TSDB để replay. Capture là thao tác trên **cùng máy Linux chạy Docker và thư mục runtime**, không phải API export từ xa.

## 7. Phát lại dữ liệu cố định

```bash
python3 labctl.py replay --run-id dataset_01
```

Lệnh sao chép snapshot vào volume replay riêng và mở Prometheus tại `http://127.0.0.1:9091`. Bản này không scrape target nào. Có thể dừng lab đang thu bằng `python3 labctl.py down` mà vẫn dùng replay.

Khi gọi HTTP API, luôn truyền `time` từ manifest; không dùng thời gian hiện tại cho dữ liệu đã chụp:

```python
import json
from pathlib import Path
from labctl import Prometheus

manifest = json.loads(Path("runtime/runs/dataset_01/manifest.json").read_text())
data = Prometheus("http://127.0.0.1:9091").query(
    '8 * rate(ifHCOutOctets{job="nl_lab",device="R1",ifName="eth3"}[5m])',
    manifest["eval_time"],
)
print(data)
```

Muốn xem trong giao diện Prometheus, đặt thời điểm biểu thức bằng `eval_time_utc`. Muốn phát lại capture khác, dừng replay cũ trước hoặc đổi `REPLAY_PORT`.

```bash
python3 labctl.py replay-down --run-id dataset_01
```

Snapshot mang theo dữ liệu TSDB của Prometheus tại lúc chụp, có thể gồm các lượt trước. Dùng khoảng thời gian trong manifest và `job="nl_lab"` để chọn đúng dữ liệu.

## 8. Điều khiển thủ công và kiểm tra

```bash
python3 labctl.py status
python3 labctl.py logs
python3 labctl.py verify
python3 labctl.py schema > runtime/schema-live.json
python3 labctl.py scenario packet_loss --duration 120 --run-id loss_01 --wait
python3 labctl.py scenario backup --duration 120 --run-id backup_01 --wait
python3 labctl.py cancel
python3 labctl.py down
```

Chỉ một lượt kịch bản chạy tại một thời điểm. `down` giữ nguyên log/capture và volume TSDB; không tự xóa dữ liệu. Tên scenario hợp lệ: `normal`, `high_load`, `packet_loss`, `delay`, `interface_down`, `backup`, `recovery`.

Truy vấn kiểm tra trong Prometheus:

```promql
up{job="nl_lab"}
count(ifInfo{job="nl_lab"})
lab_device_collection_success{job="nl_lab"}
time() - lab_sample_timestamp_seconds{job="nl_lab"}
8 * rate(ifHCOutOctets{job="nl_lab",device="R1"}[1m])
increase(lab_qdisc_drops_total{job="nl_lab",device="R2",ifName="eth2"}[5m])
100 * lab_probe_packet_loss_ratio{job="nl_lab"}
ifOperStatus{job="nl_lab"} != 1
```

Lưu ý kết quả rỗng có thể đúng, đặc biệt câu hỏi về lỗi RX trên veth. Sau khi `cancel`, đợi status chuyển sang `cancelled` rồi mới bắt đầu lượt tiếp theo.

## 9. Xử lý lỗi và phạm vi đã kiểm tra

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Không kết nối Docker | Kiểm tra `docker info`, daemon và quyền tài khoản trên Linux |
| Không tạo được namespace/veth/netem | Xem `python3 labctl.py logs`; kiểm tra module kernel, Docker rootful và `privileged`. Rootless Docker không thuộc môi trường hỗ trợ của bản lab này |
| Target DOWN hoặc verify thất bại | Xem `/targets`, `/health`, `lab_device_collection_success`, độ tuổi mẫu và log container; không thay lỗi bằng giá trị mẫu |
| Không có CPU/memory metric | Kiểm tra cgroup trên máy Linux; catalog ghi `observed=false` nếu nguồn không có, không tự gán số |
| Counter lỗi không tăng | Bình thường với veth; xem qdisc drop và ping loss để đánh giá kịch bản mất gói |
| Run có cảnh báo iperf | Xem `scenario/*.iperf.json`; chỉ mất kết nối ở giai đoạn `interface_down` là dự kiến |
| Replay có dữ liệu nhưng query rỗng | Đặt `time=manifest.eval_time`; giao diện mặc định đang hỏi thời gian hiện tại |

Bản bàn giao đã kiểm tra bằng unit test cho chuyển đổi metric/đơn vị, ping loss, trạng thái interface, route hai chiều, khôi phục khi lỗi/hủy và HTTP export giữ timestamp gốc; hai file Compose được kiểm tra cấu hình. **Chưa chạy topology Linux, lưu lượng thật hoặc snapshot/replay thật trong phiên phát triển trên Windows.** Chạy smoke trên Linux trước, sau đó mới thu lượt dataset 80 phút.
