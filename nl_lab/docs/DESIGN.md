# Thiết kế lab dữ liệu cho NL → PromQL

## Mục tiêu và kiến trúc

Lab tạo dữ liệu giám sát có cấu trúc để phát triển và đánh giá hệ thống chuyển câu hỏi tiếng Việt thành PromQL. Thiết kế gồm 4 router R1–R4, 2 host H1/H2 và hai tuyến truyền dữ liệu. Mỗi thiết bị có network namespace riêng trong container lab.

Router dùng định tuyến IP tĩnh. Tuyến chính đi qua R2 với dung lượng 10 Mbps; tuyến dự phòng đi qua R4 với dung lượng 20 Mbps. Hai đầu host kết nối với router bằng liên kết 100 Mbps. Cấu hình địa chỉ, interface, peer, dung lượng và route được quản lý trong `config/topology.json`.

## Thành phần triển khai

| Thành phần | Trách nhiệm | Đầu ra |
| --- | --- | --- |
| Topology | Tạo namespace, veth, địa chỉ IP, route và shaper | 4 router và 2 host kết nối qua hai tuyến |
| Scenario manager | Tạo tải UDP, mất gói, độ trễ, interface down và chuyển tuyến | Nhật ký sự kiện, thời điểm đánh giá và kết quả iperf |
| Collector | Đọc counter/trạng thái interface, thống kê qdisc, ping và tài nguyên container | Mẫu có nhãn, đơn vị, timestamp và trạng thái thu thập |
| Exporter | Phục vụ dữ liệu đã thu qua HTTP | Metric theo interface và metric chất lượng thu thập |
| Prometheus | Scrape metric mỗi 5 giây và lưu chuỗi thời gian | Dữ liệu thực thi PromQL và snapshot TSDB |
| Catalog | Mô tả metric, kiểu, đơn vị, nhãn và từ đồng nghĩa tiếng Việt | Context cho bước chọn schema và sinh truy vấn |
| Capture và replay | Đóng gói dữ liệu, schema, log và snapshot tại thời điểm cố định | Dataset phục vụ development và đánh giá tái lập |

Scenario `backup` chủ động đổi route hai chiều sang R4 và tắt interface trên tuyến chính. Sự kiện này tạo dữ liệu về trạng thái cổng, thay đổi lưu lượng và khả năng duy trì kết nối trên tuyến dự phòng.

## Dòng dữ liệu

```mermaid
flowchart LR
    C[CLI trên Linux] --> A[API điều khiển kịch bản]
    A --> N[4 router namespace và 2 host]
    N --> K[ip link stats và tc stats]
    N --> P[Ping và iperf3]
    K --> X[Collector]
    P --> X
    X --> M[Exporter metrics]
    X --> J[JSONL mẫu và lỗi]
    A --> E[JSONL sự kiện và run manifest]
    M --> T[Prometheus TSDB]
    T --> B[Capture: schema, native samples, snapshot]
    J --> B
    E --> B
    B --> L[Context và môi trường đánh giá NL]
```

API `/metrics` chỉ phục vụ cache đã thu xong; không chạy ping hoặc lệnh kernel trong HTTP scrape. Nếu collector không có dữ liệu mới trong thời gian cho phép, exporter trả HTTP 503 để Prometheus ghi target lỗi. Collector chạy độc lập với thread điều khiển kịch bản; các thay đổi topology được bảo vệ bằng lock.

Metric vận hành giữ bộ nhãn ổn định qua các giai đoạn. Không thêm `scenario` hoặc `run_id` vào counter interface vì điều đó sẽ chia chuỗi thời gian và phá ý nghĩa `rate`/`increase`. Liên hệ với kịch bản qua event log, manifest và timestamp.

## Quy tắc dữ liệu phục vụ NL

- Catalog tĩnh mô tả ngữ nghĩa; schema capture bổ sung series và giá trị label thật trong cửa sổ dữ liệu. Không coi catalog tĩnh là bằng chứng một metric đã đo được.
- Đơn vị byte, bit/giây, Mbps, ratio và giây được ghi riêng. `ifHighSpeed` tính bằng Mbps thập phân; hệ số đổi sang bit/giây là 1.000.000.
- `rate(lab_container_cpu_usage_seconds_total[5m])` có đơn vị số lõi CPU đang dùng. Muốn phần trăm theo giới hạn CPU phải biết quota; không gọi trực tiếp giá trị đó là phần trăm CPU của router.
- `lab_probe_success=1` chỉ có nghĩa ít nhất một gói phản hồi; muốn không mất gói phải xét loss ratio bằng 0.
- `ifOperStatus != 1` bao gồm nhiều trạng thái khác down=2. Câu hỏi về shutdown quản trị dùng `ifAdminStatus == 2`.
- Counter zero và câu trả lời “không có interface thỏa điều kiện” là dữ liệu hợp lệ. Không có metric CRC riêng nên câu hỏi chỉ đích danh CRC cần báo không được hỗ trợ.
- Câu hỏi về tổng lưu lượng interface trên nhiều hop khác với throughput ứng dụng đầu cuối; không đánh đồng hai khái niệm.
- 20 câu ví dụ chỉ khởi đầu cho development. Bộ 100 câu/80 test trong proposal vẫn cần viết, đối chiếu và khóa độc lập ở giai đoạn tiếp theo.

## Tái lập và giới hạn

Capture sử dụng thời điểm đánh giá trong một giai đoạn ổn định, còn snapshot được tạo sau khi lượt chạy hoàn tất. Snapshot có thể chứa thêm dữ liệu trước/sau cửa sổ; manifest định nghĩa khoảng dùng cho thực nghiệm. Prometheus replay tắt scrape và dùng volume riêng, giữ dữ liệu lâu để không mất block chỉ vì clock hiện tại đã cách xa ngày chụp.

File native samples được xuất theo chunk bằng selector range vector. Các điểm là timestamp Prometheus đã lưu, không phải điểm nội suy trên lưới `query_range`. Log collector có timestamp riêng; không thay timestamp Prometheus bằng timestamp log khi tính EX.

Namespace không có CPU/RAM riêng. Muốn nghiên cứu câu hỏi CPU/bộ nhớ riêng từng router, bước mở rộng phù hợp là 4 container/VM hoặc thiết bị thật với cgroup/SNMP/gNMI riêng, rồi bổ sung exporter/schema. Bản hiện tại không gán CPU container thành CPU của R1–R4.

Kịch bản trên máy thật có thể cho số liệu khác máy khác. Tái lập truy vấn/EX dựa trên snapshot đã chụp; chạy lại kịch bản chỉ tái lập quy trình, không bảo đảm chuỗi giá trị số giống hệt.
