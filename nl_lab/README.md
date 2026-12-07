# Lab SNMP cho NL → PromQL

Lab Linux theo proposal gồm bốn router R1–R4 chạy SNMP, hai host tạo traffic, SNMP Exporter và Prometheus. Schema NL chỉ lấy từ các mẫu SNMP thực sự thu được. Python yêu cầu **3.10 trở lên**, Docker Engine rootful trên Linux và Docker Compose plugin v2.

Capture `datasetfnl` hiện đã thu và kiểm tra xong. Để phát triển NL/query/evaluation từ dữ liệu này, đi thẳng tới [hướng dẫn giai đoạn tiếp theo](../docs/NEXT_STAGE.md) và [schema thực tế](../data/SCHEMA.md). Các bước đó chỉ dùng replay, không chạy lại traffic 80 phút. Capture/log/snapshot tiếp tục nằm local trong `runtime/`, được Git bỏ qua; bộ câu hỏi và báo cáo nhỏ nằm ngoài runtime để quản lý phiên bản.

## Cập nhật và khởi động

Chạy từ thư mục repository đã clone trên Linux:

```bash
git pull
cd nl_lab
chmod +x run_lab.sh collect_dataset.sh router/entrypoint.sh host/entrypoint.sh
python3 --version
docker info
docker compose version
./run_lab.sh up
./run_lab.sh verify
```

`up` build và recreate container để nạp lại cả các file cấu hình bind mount. Nó **giữ named volume Prometheus hiện có**. Không chạy `docker compose down -v`, `docker volume prune` hoặc xóa `runtime/` để sửa lỗi capture. Prometheus của lab ở `http://127.0.0.1:9090`; nếu đổi cổng, export `PROMETHEUS_PORT` trước mọi lệnh. Không nạp `.env.example` của ứng dụng vào shell chạy lab: `PROMETHEUS_URL` của ứng dụng trỏ đến replay 9091.

### Giữ dữ liệu từ lần chạy 80 phút trước

Nếu Prometheus hiện tại vẫn đang chạy sau capture cũ bị từ chối, **xuất dữ liệu volume ngay, trước khi gọi `up` hoặc tạo lại router**. Bản collector cũ xóa thư mục capture bị từ chối nhưng không xóa volume Prometheus; lịch sử scrape cũ vẫn có thể cứu được:

```bash
cd nl_lab
./run_lab.sh capture --history 4860 --name recovered_previous_run --require-one-hour
```

4860 giây = 81 phút, đủ biên scrape cho giờ yêu cầu. Cổng chất lượng mới đòi 9 metric IF-MIB trên 10 interface, mẫu đủ dày và mới. Nếu lệnh báo `quality_failed`, thư mục `runtime/recovered_previous_run/` giữ `series.jsonl`, `coverage.json`, `checks.json` và manifest để chẩn đoán; không chạy lại traffic, không xóa volume. Nếu đủ điều kiện, manifest sẽ ghi `status=complete` và bạn có thể chạy replay bên dưới. Khả năng phục hồi còn phụ thuộc retention 15 ngày và Prometheus/exporter hiện hữu.

Router chọn interface bằng IP local, không dựa vào thứ tự ethN. SNMP scrape dùng một địa chỉ cố định luôn còn up trong kịch bản tắt link chính R3. Xem ánh xạ thực tế trong `preflight.json`/`last_preflight.json`, rồi đối chiếu `schema.json` khi viết câu hỏi.

## Kiểm tra trước khi chạy dài

```bash
./run_lab.sh preflight
```

Preflight thường mất vài chục giây, lâu hơn nếu SNMP cập nhật chậm. Nó kiểm tra 4 target và 9 metric trên đủ **10 interface** (R1=3, R2=2, R3=3, R4=2), xác nhận cấu hình Prometheus bằng `promtool`, chạy traffic đường chính/backup và dưới qdisc loss/delay, thử link down/up, SNMP admin-down, raw sample, snapshot và chỗ đĩa cần cho capture/replay. Bản snapshot tạm được xóa sau preflight; chỉ snapshot của capture cuối được giữ. Sau đó khôi phục link, route, qdisc. Lỗi preflight làm dừng trước profile dài. Preflight không chứng minh các gold query hoặc chất lượng model.

Preflight có bước `preflight_recovery`: tắt/bật link chính R3, cài lại route rồi kiểm tra traffic. Linux có thể xóa route tĩnh qua interface bị tắt; vì vậy pha `recovery` cũng bật link và cài lại route chính trước khi chạy iperf. Nếu báo `Traffic failed during recovery`, giữ thư mục `.run` và đọc `recovery.iperf.json`, `recovery.iperf.stderr.log` cùng trường `error` trong `run.json`. Dòng `[cleanup]` cho biết đã khôi phục mạng sau lỗi; nó không có nghĩa capture đã hoàn tất.

Nên thử một vòng ngắn và khôi phục snapshot của nó trước lần thu chính thức:

```bash
CAPTURE_NAME=smoke_audit_01 ./collect_dataset.sh smoke
./run_lab.sh replay --capture-dir runtime/smoke_audit_01
```

Smoke có 8 pha × 30 giây, cộng preflight và thời gian xuất/copy snapshot. Nó chứng minh luồng thu/xuất/replay trên Linux của bạn; `one_hour_history_available=false` là bình thường. Lệnh replay phải hoàn tất, báo `scraping_disabled=true` và `verified_interface_series=90` với capture mới. Dữ liệu smoke không dùng để chạy benchmark một giờ.

## Thu dataset chính thức

Dùng tên mới mỗi lần, tránh ghi đè capture cũ:

```bash
CAPTURE_NAME=dataset_audit_01 ./collect_dataset.sh dataset
```

Script tự chạy preflight rồi thực hiện các pha sau; tổng traffic **4.800 giây = 80 phút**, cộng preflight, chờ scrape và xuất dữ liệu:

| Pha | Giây | Thiết lập |
|---|---:|---|
| warmup | 600 | 2M, đường chính |
| normal | 600 | 2M |
| high_load | 900 | 35M gửi vào đường được shape 10M |
| loss | 600 | 2M, netem loss 10% |
| delay | 600 | 2M, netem delay 120ms mỗi chiều trên link R2–R3 |
| link_down | 300 | tắt interface R3 nối R2, giữ nguyên route chính |
| recovery | 600 | bật lại link, đường chính |
| backup | 600 | chuyển route qua R4, tắt link R3–R2 |

Mỗi pha có log riêng; lỗi traffic ở pha bình thường làm dừng ngay. Riêng pha `link_down` cho phép lỗi kết nối và vẫn chờ đủ thời gian quan sát. Mỗi pha đều kiểm tra SNMP. `Ctrl+C`/SIGTERM chạy cleanup; SIGKILL hoặc tắt máy không thể chạy cleanup, vì vậy phải chạy lại preflight sau đó. Không chạy hai collection/preflight cùng lúc. File `runtime/.collection.lock` ngăn chạy trùng; chỉ xóa lock cũ sau khi chắc chắn process trước đã dừng.

Capture lưu **toàn bộ khoảng thu**, không chỉ 61 phút cuối. Tại thời điểm đánh giá mặc định cuối pha backup, link chính R3 vẫn down; cleanup diễn ra sau snapshot. Dùng `collection/events.jsonl` và `run.json` để chọn các thời điểm khác. Những câu có cửa sổ 1 giờ phải chọn thời điểm có đủ dữ liệu trước nó; chứng nhận một giờ ở cuối run không tự áp dụng cho đầu run.

Một dataset đạt cổng kiểm tra có `status=complete`, `checks_passed=true`, `one_hour_history_available=true` trong `manifest.json`. Với cả 9 metric IF-MIB, mỗi interface phải có span mẫu ≥ 3.600 giây, mẫu cuối cách eval_time ≤15 giây, ít nhất 95% số mẫu dự kiến trong giờ cuối, không gap quá 30 giây. CPU/storage đến muộn không làm hỏng kiểm tra IF-MIB. Một cửa sổ thủ công dài 3.660 giây có phần dự phòng scrape; đúng 3.600 giây có thể thiếu span giữa mẫu đầu/cuối.

## Các file nhận được

```text
runtime/dataset_audit_01.run/
  run.json, events.jsonl, preflight.json
  warmup.iperf.json, normal.iperf.json, ... backup.iperf.json
  *.stderr.log
runtime/dataset_audit_01/
  manifest.json                 # trạng thái, mốc thời gian, phiên bản, SHA-256
  schema.json                   # metric/label có mẫu thực tế
  series.jsonl                  # {labels, values:[[timestamp,value], ...]} mỗi chunk/series
  coverage.json, checks.json    # mật độ/gap và chẩn đoán
  reference_result.json         # nhãn và giá trị dùng xác minh replay
  prometheus_metadata.json
  config/                      # cấu hình thu đi cùng dữ liệu
  collection/                  # bản sao log và mốc thời gian của run
  snapshot/                    # block TSDB có cả dữ liệu head
```

TSDB đang scrape nằm trong **Docker named volume `prometheus_data`**, không nằm trong `runtime/`. Snapshot, raw JSONL, log và bản sao replay nằm trong `runtime/` và được gitignore. Giữ local hoặc kho artifact riêng; không push TSDB lớn lên Git thông thường. Chỉ công bố schema/câu hỏi/data đã kiểm tra và phù hợp dung lượng.

`ifInErrors` không phải CRC; IF-MIB discard không bằng mất gói đầu-cuối. Netem loss/delay không bảo đảm làm tăng error/discard SNMP. `ifHighSpeed` là tốc độ danh định veth, **không phải** tốc độ shape 10/20M. CPU/storage từ agent container có thể là tài nguyên dùng chung của máy Linux; không gọi là phần cứng riêng của từng router. Đây là giới hạn ngữ nghĩa, không được tạo metric giả để lấp khoảng trống.

## Nếu xuất capture lỗi: giữ dữ liệu và xuất lại

Bản mới giữ raw, manifest lỗi, diagnostics và các log đã tạo. Nếu đủ 8 pha và chỉ bước export lỗi, xuất lại bằng mốc thời gian cũ, **không chạy lại traffic**:

```bash
./run_lab.sh capture --from-run dataset_audit_01 \
  --name dataset_audit_01_recovered --require-one-hour
```

Nếu cần lấy dữ liệu đang còn trong Prometheus mà run cũ chưa có `run.json`:

```bash
# Xuất 81 phút gần nhất tính đến 10 giây trước hiện tại:
./run_lab.sh capture --history 4860 --name recovered_recent --require-one-hour
# Hoặc giữ đúng cửa sổ cũ bằng Unix timestamp cụ thể (thay START_UNIX/END_UNIX):
# ./run_lab.sh capture --start START_UNIX --end END_UNIX --name recovered_fixed --require-one-hour
```

Lệnh lấy gần nhất không tự tìm lại đúng profile cũ nếu đã đợi lâu. Dữ liệu ngoài retention 15 ngày hoặc đã xóa volume không thể khôi phục bằng lệnh capture. `--no-snapshot` chỉ dùng chẩn đoán/xuất raw; không tạo bản replay cho thực nghiệm.

## Khôi phục snapshot để hỏi và chấm

```bash
./run_lab.sh replay --capture-dir runtime/dataset_audit_01
cd ..
python3 -m nl2promql schema --capture-dir nl_lab/runtime/dataset_audit_01
python3 -m nl2promql ask --mode B2 \
  --capture-dir nl_lab/runtime/dataset_audit_01 \
  --prometheus-url http://127.0.0.1:9091 \
  --question 'Những interface nào trong lab không ở trạng thái up?'
```

Replay dùng bản sao snapshot trong `runtime/replay/`, không scrape và so nhãn/giá trị tại `manifest.eval_time` với capture gốc. Mặc định replay ở cổng 9091, độc lập lab 9090. Mỗi lần replay tạo bản sao mới; cần đủ ổ đĩa. File `runtime/replay/current.json` ghi bản đang được phục vụ. Dừng replay bằng `docker stop nl-promql-snmp-replay-prometheus-replay-1`; dừng lab bằng `./run_lab.sh down` (giữ volume).

## Kiểm thử mã nguồn

Từ thư mục gốc repository:

```bash
python3 -B -m unittest discover -s nl_lab/tests -v
python3 -B -m unittest discover -s nl2promql/tests -v
python3 -B -m unittest discover -s evaluation/tests -v
python3 tools/validate_questions.py data/questions/development.jsonl
```

Test offline kiểm tra luồng và hợp đồng dữ liệu bằng dữ liệu giả. Chúng không thay thế smoke + replay trên Docker Linux, việc review gold query, hoặc thực nghiệm chất lượng model.
