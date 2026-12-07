# Kế hoạch phát triển: Hỏi dữ liệu giám sát bằng ngôn ngữ tự nhiên

Nguồn: `Proposal_Group7.pdf`, 2 trang, Nhóm 7. Cập nhật ngày **07/12/2026**: **v4 đã hoàn tất và khóa trên Windows**; 198/198 câu đúng EX + đơn vị, 32/32 guard trên sáu bộ đã dùng phát triển. V3 đạt 80/80 regression thích nghi nhưng chỉ 9/20 EX + đơn vị ở challenge mới; lỗi đó được giữ nguyên và trở thành regression v4. Đây chưa phải đánh giá độc lập hay xác nhận mục tiêu LLM của proposal. **Mục 9–10** giữ kết quả v1; **mục 11** và **[progress.md](progress.md)** ghi các phiên bản tiếp theo. Gold chưa được hai người đối chiếu độc lập. Linux chỉ dùng thu dataset.

Kế hoạch đề xuất kéo dài **6 tuần cho 2 thành viên**. Đây là giả định lập kế hoạch vì proposal chưa nêu hạn nộp, thời gian làm việc mỗi tuần, model và ngân sách API. Các mốc được tính từ ngày nhóm bắt đầu; cần điều chỉnh theo lịch môn học.

## 1. Mục tiêu và phạm vi

Xây dựng ứng dụng nhận câu hỏi tiếng Việt và thời điểm truy vấn, sinh PromQL dựa trên schema thực tế, chạy trên Prometheus, tự sửa khi có bằng chứng lỗi và trình bày kết quả bằng tiếng Việt.

Sản phẩm bàn giao gồm hai phần có mức ưu tiên ngang nhau:

- **Ứng dụng:** một luồng hoàn chỉnh từ câu hỏi đến kết quả, có truy vấn, nhãn, giá trị, đơn vị và lịch sử sửa để kiểm tra.
- **Thực nghiệm:** bộ 100 câu hỏi có gold query, snapshot dữ liệu, các baseline, công cụ đánh giá và báo cáo có thể chạy lại.

Phạm vi bản đầu:

- Lab gồm bốn router container R1–R4, SNMP agent trên từng router, SNMP Exporter và Prometheus; xác minh metric/label thật ngay tuần đầu.
- Hỏi giá trị hiện tại, lọc nhãn/ngưỡng, `rate`, `increase`, tổng hợp/xếp hạng và một số phép kết hợp metric đúng theo L1–L5.
- Các metric trong proposal, nhưng chỉ đưa vào schema những metric thực sự thu được. CPU/bộ nhớ phải ghi rõ thuộc router hay máy chủ giám sát.
- Truy vấn instant tại `t_eval`; các câu hỏi “trong 1 giờ qua” dùng range vector trong PromQL. Biểu đồ lịch sử qua `query_range` là phần mở rộng.
- Tối đa **3 lần sửa sau lần sinh đầu**, tương đương tối đa 4 truy vấn ứng viên. Dùng cùng quy ước này trong ứng dụng và báo cáo.

Chưa ưu tiên huấn luyện model, chatbot nhiều lượt, vector database, giao diện phức tạp hoặc triển khai production. Với quy mô schema nhỏ, chọn metric bằng từ khóa, mô tả và từ đồng nghĩa trước; chỉ bổ sung embedding nếu thực nghiệm cho thấy cần thiết.

## 2. Những điểm cần làm rõ bằng triển khai

| Điểm trong proposal | Ảnh hưởng | Cách xử lý đề xuất |
| --- | --- | --- |
| Ví dụ dùng `ifInErrors` để trả lời về CRC | `ifInErrors` là bộ đếm lỗi đầu vào, không xác định riêng lỗi CRC | Đổi diễn giải thành “lỗi đầu vào”; chỉ hỗ trợ CRC khi có metric CRC chuyên biệt và mô tả nguồn rõ ràng |
| Tạo lỗi bằng `tc netem` | Mất gói, trễ hoặc làm hỏng gói ở tầng phần mềm không bảo đảm làm tăng bộ đếm SNMP lỗi/CRC trên interface | Đo metric trước/sau, chỉ dùng thay đổi quan sát được. Không đưa metric mô phỏng vào schema SNMP chính thức |
| Label ví dụ là `device`, tên interface | Exporter có thể chỉ xuất `instance`, `ifIndex` hoặc label khác | Gắn `device` ở Prometheus target và chỉ dùng `ifName`/`ifIndex` sau khi quan sát schema SNMP; kiểm tra tính duy nhất trước khi viết gold query |
| Tự sửa khi kết quả rỗng | Rỗng có thể là kết quả đúng của câu hỏi “có lỗi nào không?” | Chỉ sửa khi phát hiện metric/label không tồn tại, thiếu dữ liệu trong cửa sổ hoặc bằng chứng sai khác có thể kiểm tra; không đổi điều kiện chỉ để có kết quả |
| B4 bỏ “few-shot / chọn lọc schema” | Hai thay đổi cùng lúc không cho biết yếu tố nào đóng góp | Tách thành B4a bỏ few-shot và B4b dùng toàn bộ schema; giữ các yếu tố còn lại giống Full |
| “Tất cả cấu hình dùng cùng một LLM” | B2 dùng luật/template nên không gọi LLM | Áp dụng cùng model và cấu hình cho các nhánh có LLM; B2 dùng cùng dữ liệu, thời điểm và bộ chấm |
| Mục tiêu EX ≥ 80%, hơn B1/B2 ≥ 30 điểm phần trăm | Là giả thuyết thực nghiệm, chưa có bằng chứng đạt được | Giữ làm mục tiêu nghiên cứu; báo cáo số đo thực tế, kể cả khi baseline mạnh hoặc hệ thống chưa đạt kỳ vọng |

## 3. Kiến trúc đề xuất

```mermaid
flowchart TD
    A[Câu hỏi tiếng Việt và thời điểm] --> B[Đọc schema và chọn metric liên quan]
    B --> C[LLM sinh PromQL có cấu trúc]
    C --> D[Kiểm tra metric, label và thực thi Prometheus]
    D -->|Có lỗi hoặc bằng chứng bất thường| E[Phản hồi lỗi và sửa, tối đa 3 lần]
    E --> D
    D -->|Hợp lệ, gồm cả kết quả rỗng đúng| F[Chuẩn hóa nhãn, giá trị và đơn vị]
    F --> G[Câu trả lời tiếng Việt và bảng dữ liệu]
    D --> H[Nhật ký từng lần thử]
    E -->|Hết số lần sửa| I[Trả trạng thái thất bại và lỗi cuối]
```

**Công nghệ:** Python cho pipeline và bộ đánh giá; giao diện localhost cho bản demo; Prometheus HTTP API cho metadata và thực thi. Docker Compose trên Linux chỉ phục vụ bốn router, SNMP agent, SNMP Exporter và thu metric. Replay, inference, UI và đánh giá chạy trên Windows bằng Prometheus 3.5.0 native có checksum chính thức, từ bản sao snapshot đã đối chiếu dữ liệu tham chiếu. Launcher `tools/run_windows.ps1` quản lý môi trường ứng dụng; download/temp/log nằm trên ổ E.

| Thành phần | Trách nhiệm và đầu ra |
| --- | --- |
| Lab và thu thập dữ liệu | Thiết bị, exporter, Prometheus, các kịch bản có thể chạy lại |
| Schema registry | Metric, kiểu counter/gauge, mô tả, đơn vị, label, giá trị label và khóa ghép hợp lệ |
| Chọn schema | Ánh xạ từ tiếng Việt như “băng thông”, “lỗi”, “cổng” sang metric và nhãn thực tế |
| LLM adapter | Gọi một model cố định, ghi model/version, tham số, thời gian và lượng token nếu có |
| Generator | Trả cấu trúc chứa PromQL, metric đã dùng, cửa sổ thời gian và trạng thái cần làm rõ |
| Executor và repair | Gọi `/api/v1/query` với thời điểm/timeout rõ ràng; phân biệt lỗi parse, lỗi thực thi, lỗi dịch vụ và kết quả rỗng |
| Answer renderer | Dùng kết quả đã thực thi để tạo câu trả lời; quy tắc đơn vị và mẫu câu trước, LLM diễn đạt là tùy chọn |
| Evaluation runner | Chạy từng cấu hình trên cùng câu hỏi/snapshot và xuất kết quả, độ trễ, số lần sửa, loại lỗi |

Quy tắc ngữ nghĩa cần có từ đầu:

- Dùng `rate`/`increase` cho counter phù hợp; không áp dụng máy móc lên gauge.
- Đổi octet/giây sang bit/giây bằng hệ số 8 khi câu hỏi yêu cầu băng thông.
- Đọc mã trạng thái `ifOperStatus` theo nguồn metric, không mặc định down bằng 0.
- Khi chia hoặc join, kiểm tra tập nhãn, tính duy nhất và trường hợp mẫu số bằng 0.
- Giữ điều kiện lọc của câu hỏi khi sửa lỗi; kết quả rỗng hợp lệ phải được trả lời trung thực.
- Chuẩn hóa thời gian nội bộ sang UTC; hiển thị múi giờ rõ ràng trên giao diện.

## 4. Dữ liệu và cách đánh giá

### 4.1. Bộ câu hỏi

Đề xuất chia đều **20 câu cho mỗi mức L1–L5**, mỗi mức có 4 câu development/few-shot và 16 câu test: tổng cộng **20 development + 80 test**, đúng quy mô proposal.

Mỗi bản ghi có tối thiểu: `id`, `question`, `level`, `gold_query`, `expected_unit`, `expected_behavior`, `scenario`, `split`, `eval_time`, `schema_version`.

Quy trình tạo gold:

1. Hai thành viên đọc schema và tự viết truy vấn cho cùng câu hỏi, sau đó đối chiếu.
2. Chạy truy vấn trên dữ liệu cố định để kiểm tra cả cú pháp và ý nghĩa.
3. Ghi rõ nhãn mong đợi, đơn vị, cửa sổ thời gian và lý do rỗng nếu đó là trường hợp hợp lệ.
4. Chia development/test theo nhóm câu hỏi và cách diễn đạt; không để hai câu chỉ khác tên router xuất hiện ở hai tập khi muốn đo khả năng khái quát.
5. Khóa 80 câu test trước khi tối ưu prompt; việc chọn prompt, ví dụ và quy tắc thực hiện trên 20 câu development.

Ví dụ sửa lại theo đúng ý nghĩa metric, sau khi xác nhận schema có `device`:

```promql
increase(ifInErrors{device="R3"}[1h]) > 0
```

Câu hỏi phù hợp là “Interface nào trên R3 có số lỗi đầu vào tăng trong 1 giờ qua?”. Câu trả lời chỉ xác định tên interface nếu kết quả chứa label tương ứng hoặc có ánh xạ metadata đã xác minh.

### 4.2. Snapshot và kịch bản

- Tạo các tình huống: trạng thái bình thường, lưu lượng tăng, interface down/up và bộ đếm IF-MIB error/discard nếu router agent thực sự thay đổi các counter đó.
- Thu thập lịch sử ít nhất bằng cửa sổ lớn nhất trong bộ câu hỏi cộng khoảng dự phòng cho scrape; cửa sổ 1 giờ cần dữ liệu dài hơn 1 giờ.
- Chọn một `t_eval` cố định mà dữ liệu tại đó phục vụ được các câu hỏi; mỗi counter cần đủ mẫu để tính hàm thời gian.
- Chụp snapshot sau khi thu thập; khôi phục vào Prometheus riêng và tắt scrape khi đánh giá để dữ liệu không tiếp tục thay đổi.
- Lưu cấu hình scrape/exporter, phiên bản Prometheus, schema, thời điểm snapshot và hướng dẫn khôi phục. Nếu dùng API snapshot, cấu hình tính năng cần thiết trong môi trường lab.
- Kiểm tra gold có đủ trường hợp phân biệt đúng/sai. Hai truy vấn cùng trả rỗng trên một snapshot không chứng minh chúng tương đương về ngữ nghĩa.

### 4.3. Các cấu hình so sánh

| Mã | Cấu hình |
| --- | --- |
| B1 | LLM zero-shot, không cung cấp schema, không few-shot, không repair |
| B2 | Luật nhận diện ý định và template điền slot; câu không được hỗ trợ tính là thất bại |
| B3 | Schema được chọn lọc + few-shot, không repair |
| B4a | Schema được chọn lọc + repair, không few-shot |
| B4b | Toàn bộ schema + few-shot + repair, bỏ bước chọn lọc schema |
| Full | Schema được chọn lọc + few-shot + repair |

Giữ cố định model, tham số sinh, giới hạn đầu ra, snapshot, thời điểm và quy tắc chấm ở các nhánh tương ứng. B3 nên chia sẻ truy vấn sinh đầu với Full để đo riêng tác dụng repair. Sự khác nhau về context và số lần gọi do thiết kế từng cấu hình phải được ghi lại.

### 4.4. Bộ chấm

- **EX:** so sánh kiểu kết quả và tập nhãn đã chuẩn hóa, không phụ thuộc thứ tự trả về. Với vector, bỏ tên metric `__name__` khi so sánh danh tính chuỗi và giữ các label còn lại; scalar dùng quy tắc riêng. So sánh giá trị theo `abs(pred - gold) <= max(epsilon_abs, 0.01 * abs(gold))`, trong đó `epsilon_abs` được chốt theo đơn vị trước khi chạy test. Xử lý rõ zero, `NaN`, vô cực và kết quả rỗng.
- **Lỗi cú pháp:** nhận diện thông báo parse của Prometheus; không coi mọi HTTP 400 là lỗi cú pháp. Báo cáo ở lần sinh đầu và ứng viên cuối trên cùng tổng số câu.
- **Phân tích chi tiết:** EX và số câu đúng/tổng số theo L1–L5; lỗi metric, label, cửa sổ/hàm, tổng hợp và phép ghép.
- **Repair:** số lần sửa trung bình, số câu được cứu trên số câu sai ban đầu và số câu đúng ban đầu bị sửa thành sai.
- **Vận hành:** độ trễ trung bình, p95, số lần gọi LLM và token/chi phí nếu nhà cung cấp có dữ liệu.

EX trên 80 câu tăng theo bước 1,25 điểm phần trăm. Mục tiêu 80% tương đương ít nhất 64/80 câu đúng. Ghi kết quả lần chạy chính; nếu ngân sách cho phép, chạy lại các cấu hình có LLM để quan sát biến động. Không chỉnh prompt sau khi xem test rồi báo cáo như một lần đánh giá độc lập.

## 5. Lộ trình 6 tuần

| Tuần | Công việc ưu tiên | Đầu ra | Tiêu chí hoàn thành |
| --- | --- | --- | --- |
| 1 — Xác nhận hạ tầng và luồng tối thiểu | Chọn lab; thu metric thật; kiểm tra label/kiểu/đơn vị; thử kịch bản tải và interface; chạy một câu đơn giản qua UI → Prometheus → kết quả | Cấu hình lab, schema ban đầu, demo nhỏ, danh sách kịch bản khả thi | R1–R4 có dữ liệu hoặc có phương án mô phỏng được ghi rõ; ít nhất một luồng truy vấn hoàn chỉnh chạy được; biết metric nào không thể tạo sự kiện bằng cách dự kiến |
| 2 — Dữ liệu và bộ chấm | Viết/đối chiếu 100 gold query; hoàn thành kịch bản; thu lịch sử; snapshot; chia 20/80; xây bộ so sánh EX | Dataset khóa phiên bản, snapshot, bộ chấm và hướng dẫn khôi phục | Mọi gold query chạy được; nhãn/đơn vị/ý nghĩa được rà soát; khôi phục snapshot cho cùng kết quả gold; xử lý đúng zero, nhãn và empty |
| 3 — Sinh truy vấn và baseline | LLM adapter, prompt tiếng Việt, chọn schema, few-shot; B1, B2, B3; ghi log cấu trúc | Pipeline chưa repair, baseline chạy được, báo cáo development | Chạy tự động 20 câu development; mọi câu có trạng thái rõ ràng; chưa dùng 80 test để sửa prompt |
| 4 — Repair và demo hoàn chỉnh | Phân loại lỗi; phản hồi có cấu trúc; giới hạn 3 lần sửa; diễn giải kết quả; UI hiển thị query và từng lần thử | Full, B4a/B4b, demo hoàn chỉnh | Các lỗi có kiểm soát được xử lý đúng; không vượt giới hạn sửa; empty hợp lệ không bị đổi câu hỏi; câu trả lời khớp đơn vị và số liệu |
| 5 — Thực nghiệm chính | Khóa code/prompt/model config; chạy 6 cấu hình trên 80 test; tổng hợp EX, lỗi, độ trễ; phân tích L1–L5 | Kết quả từng câu, bảng so sánh, biểu đồ và danh sách lỗi tiêu biểu | Đủ tối thiểu 480 lượt đánh giá câu hỏi–cấu hình, chưa tính repair/lần lặp; có nhật ký để kiểm tra mọi kết luận |
| 6 — Bàn giao | Hoàn thiện tài liệu; kiểm tra cài mới/khôi phục; chuẩn bị báo cáo, slide, video và kịch bản trình diễn; dành thời gian dự phòng | Gói mã nguồn, dữ liệu, cấu hình, báo cáo và demo | Chạy lại được theo README trong môi trường sạch phù hợp; báo cáo phân biệt mục tiêu với kết quả đo; mọi thay đổi sau thực nghiệm được ghi rõ |

Mốc kiểm soát quan trọng: cuối tuần 1 phải biết cách lấy dữ liệu; cuối tuần 2 phải có dữ liệu và bộ chấm ổn định. Nếu hai mốc này trễ, giảm phần giao diện và tính năng mở rộng trước để giữ thời gian đánh giá.

## 6. Phân công đề xuất

Phân công dưới đây là điểm khởi đầu theo hai thành viên trong proposal; có thể đổi theo thế mạnh thực tế.

| Thành viên | Phụ trách chính | Đối chiếu chéo |
| --- | --- | --- |
| Đỗ Trần Tuấn Kiệt | Lab, exporter, Prometheus, schema, snapshot, executor và bộ chấm | Rà soát prompt, truy vấn sinh và lịch sử sửa |
| Phùng Gia Kiệt | Bộ câu hỏi, prompt, LLM adapter, chọn schema, repair và UI | Rà soát schema, đơn vị, quy tắc chấm và khả năng khôi phục dữ liệu |
| Cả hai | Mỗi người độc lập viết gold để đối chiếu; xác nhận split; chạy thí nghiệm; phân tích lỗi; viết báo cáo | Chốt trước các thay đổi ảnh hưởng đến kết quả nghiên cứu |

Mỗi tuần tích hợp một bản chạy được. Khóa schema trước khi khóa dataset; khóa dataset trước khi tối ưu prompt; khóa prompt và code trước khi chạy test chính thức.

## 7. Cấu trúc thư mục hiện tại

```text
nl_lab/                # Lab Linux, SNMP, Prometheus và thu capture
nl2promql_v4/          # Ứng dụng Windows hiện tại, đã hoàn tất và khóa
nl2promql_v3/          # Phiên bản đã khóa, giữ cả lỗi challenge sau khóa
nl2promql_v2/          # Phiên bản trung gian đã khóa, giữ nguyên bằng chứng
nl2promql/
  schema.py            # Đọc, chuẩn hóa và chọn schema
  llm.py               # Adapter gọi model
  generator.py         # Sinh truy vấn
  executor.py          # Gọi Prometheus
  pipeline.py          # Điều phối và sửa truy vấn theo phản hồi
  answer.py            # Chuẩn hóa và diễn giải kết quả
  web.py, web/          # UI localhost bằng Python stdlib
  prompts/              # Prompt có phiên bản
data/questions/        # Development và test, có phiên bản
evaluation/            # Baseline, runner, comparator và báo cáo
nl_lab/runtime/        # Capture, snapshot/replay, log (gitignored)
tools/                 # Launcher Windows, kiểm tra câu hỏi và công cụ thực nghiệm
README.md
.env.example           # Tên biến cấu hình; không chứa API key thật
```

Kiểm thử tập trung vào các điểm có thể làm sai kết luận: đổi đơn vị, counter/gauge, so khớp nhãn và zero, giới hạn repair, empty hợp lệ, và luồng hỏi → thực thi → trả lời trên snapshot. Một lần chạy thực nghiệm bắt buộc ghi model/config, phiên bản code/prompt/schema/dataset và `t_eval`.

## 8. Ưu tiên và tiêu chí bàn giao

**P0 — Có luồng chạy được:** dữ liệu giám sát, schema thật, sinh một truy vấn, thực thi và trả lời đúng đơn vị; hoàn thành sớm trong tuần 1–3.

**P1 — Đáp ứng proposal:** 100 câu đã đối chiếu, split 20/80, snapshot tái lập, L1–L5, repair tối đa 3 lần, đầy đủ baseline và các chỉ số bắt buộc; hoàn thành trước khi kết thúc tuần 5.

**P2 — Chỉ làm khi còn thời gian:** biểu đồ lịch sử, retrieval bằng embedding, mở rộng nhiều thiết bị/metric hoặc thêm model so sánh.

Ứng dụng đủ điều kiện bàn giao khi một người khác có thể khôi phục dữ liệu và chạy demo theo tài liệu; câu trả lời truy ngược được tới query và kết quả; bộ đánh giá tái tạo được bảng kết quả. EX ≥ 80% và mức cải thiện ≥ 30 điểm phần trăm được đánh giá như kết quả nghiên cứu, không dùng để thay thế việc báo cáo trung thực khi chưa đạt.

### Lịch sử: các thành phần đã chuẩn bị trước capture

Đã chuẩn bị bộ chấm instant PromQL trong `evaluation/`: chạy gold và truy vấn dự đoán tại cùng `eval_time`, đối chiếu kiểu kết quả, nhãn và giá trị có dung sai; tổng hợp EX toàn bộ và theo L1–L5. Phần này có thể kiểm tra bằng dữ liệu giả và không phụ thuộc Docker hay dataset. Hướng dẫn, định dạng JSONL và lệnh chạy nằm trong `evaluation/README.md`.

Trước khi nhận dataset, đã rà soát 20 câu development, chuẩn hóa định dạng câu hỏi/gold và chốt dung sai theo đơn vị. Schema, labels và kịch bản sau đó được xác minh từ capture nguồn; gold đã được kiểm tra trên snapshot replay native Windows. Kết quả sau khi có dữ liệu nằm ở mục 10.
Đã triển khai thêm các phần có thể hoàn thành trước capture:

- `nl2promql/schema.py`: registry, chọn metric theo từ khóa/từ đồng nghĩa, context có hash và phân biệt catalog chưa xác minh với capture đã đóng băng.
- `nl2promql/validation.py`: kiểm tra metric/label/giá trị label, kiểu counter/gauge và giới hạn cú pháp của phiên bản đầu.
- `nl2promql/pipeline.py`: các cấu hình B1/B2/B3/B4a/B4b/Full, thời điểm cố định, lịch sử ứng viên và repair tối đa 3 lần.
- `nl2promql/rules.py`: baseline B2 sinh các query IF-MIB trạng thái, counter, rate/increase và tốc độ; metric qdisc/probe/cgroup bị loại khỏi schema chính thức.
- `nl2promql/llm.py` và `nl2promql/prompts/`: adapter Ollama local, prompt JSON có version/hash, không tự tải model và không gửi dữ liệu ra ngoài.
- `nl2promql/web.py`: UI localhost tối giản; `evaluation/benchmark.py`: chạy nhiều cấu hình trên cùng capture và báo cáo initial/final EX, rescue/corruption, lỗi, độ trễ.
- `data/questions/development.jsonl`: 20 dòng theo format evaluator, vẫn được đánh dấu `unreviewed`; `tools/validate_questions.py` chỉ kiểm tra hình dạng.

Kiểm thử offline gồm lab exporter/capture, schema, pipeline và evaluator; Compose config cùng shell syntax collector được kiểm tra. Các test kiểm tra contract và luồng bằng dữ liệu giả. Capture nguồn đã xác nhận đủ dữ liệu; replay native Windows, gold và chất lượng model được kiểm chứng ở mục 10.

## 9. Kế hoạch sau datasetfnl — đã được cho phép triển khai

Mục này mô tả kế hoạch đã được cho phép triển khai. Trạng thái thực hiện mới được ghi ở mục 10; bảng xuất phát ở 9.1 giữ làm mốc lịch sử. Thứ tự phụ thuộc là: dữ liệu/schema → gold và môi trường thực thi → pipeline/model trên development → khóa cấu hình → thực nghiệm test → báo cáo và bàn giao. Phần lộ trình sáu tuần bên trên là giả định ban đầu.

### 9.1. Điểm xuất phát đã được xác nhận

| Hạng mục | Trạng thái |
| --- | --- |
| Capture | `nl_lab/runtime/datasetfnl/`, `status=complete`, checks và lịch sử một giờ đạt |
| Log collection | `nl_lab/runtime/datasetfnl.run/`, đủ tám pha, trạng thái `complete` |
| Tính toàn vẹn local | 41/41 hash file khớp; không mất file |
| Dữ liệu | 347.400 mẫu raw; 90 series IF-MIB bắt buộc; 12 metric/194 series trong schema chính thức |
| Xác minh capture nguồn | Log xác nhận 90 series tham chiếu, scraping tắt khi kiểm snapshot |
| Schema/pipeline local | Nạp capture được; B2 đã sinh và kiểm tra schema một query bằng `--no-execute` |
| Bộ câu hỏi | Có 20 development candidate chưa review; 19/20 tương thích schema; chưa có 80 test chính thức |
| Model | Adapter Ollama đã có; chưa chốt model/hardware hoặc có kết quả chạy model thật |

Báo cáo audit ban đầu: `nl_lab/runtime/audits/datasetfnl/REVIEW.md`, số liệu trong `audit.json` cùng thư mục. Đây là mốc trước khi triển khai Prometheus native Windows; kết quả replay/model đã hoàn thành ở mục 10, không cần Docker cho ứng dụng.

### 9.2. Mốc A — Chốt schema và quy tắc diễn giải

Công việc:

- Chọn `datasetfnl` làm capture chính; lưu capture ID, manifest/schema hash và cấu hình đi kèm làm tham chiếu cho các lần chạy.
- Dùng schema đã đóng băng từ capture, chốt tên metric, loại counter/gauge, đơn vị, nhãn, giá trị nhãn và ánh xạ interface. Bản chú giải phục vụ ứng dụng được đặt ngoài capture và quản lý phiên bản.
- Ghi rõ R3–R2 là `eth2` trên R3; R4 chỉ có `eth0`, `eth1`.
- Chốt error/discard bằng 0 là kết quả hợp lệ; không diễn giải thành CRC hoặc bằng chứng tạo được lỗi SNMP dương.
- Phân biệt `ifHighSpeed=10000` Mbps danh định với shaping 10/20 Mbps. Phép tính utilization phải nói rõ mẫu số.
- Chốt ý nghĩa CPU theo từng processor hoặc trung bình theo agent; CPU/storage từ container có thể là tài nguyên Linux dùng chung.
- Với memory/storage, ưu tiên tỷ lệ used/size trên cùng định danh, lọc `Physical memory` khi câu hỏi hỏi RAM. Chưa chuyển allocation unit sang byte/GiB vì capture thiếu multiplier.

Đầu ra: tài liệu schema thực tế và quy tắc ngữ nghĩa, tham chiếu hash capture. Hoàn thành khi mọi nhóm câu hỏi dự kiến có metric/đơn vị được giải thích rõ. Capture này không cần thu lại để bắt đầu bước tiếp theo.

### 9.3. Mốc B — Chuẩn bị replay và chạy hết gold development

Công việc:

- Chuẩn bị lệnh/script khởi động replay từ capture có sẵn, kiểm tra API, scraping tắt, hash và đúng `eval_time`; không chạy lại các pha traffic.
- Dùng Prometheus replay native, pipeline, model và bộ chấm trên Windows; chọn cấu hình model theo RAM/VRAM. Giữ nguyên capture nguồn và chỉ ghi vào bản sao replay.
- Tạo bước kiểm tra đầu vào trước một lần chạy dài: capture và schema hợp lệ, API replay hoạt động, đủ lịch sử cho cửa sổ query, model hoạt động nếu cấu hình cần LLM.
- Mọi truy vấn của thực nghiệm chính dùng chung `t_eval=1796617999.0658598`, đúng một thời điểm cố định theo proposal. Truy vấn bổ sung ở thời điểm khác, nếu có, được ghi thành phân tích riêng.
- Sửa 20 development candidate theo schema; đặc biệt câu `L3_04` đang dùng interface không có trên R4. Ghi `schema_version`, `eval_time`, scenario, đơn vị, dung sai và kết quả mong đợi.
- Chạy từng gold trên replay; lưu kết quả chuẩn để đối chiếu cú pháp, nhãn, giá trị, đơn vị và lý do nếu rỗng. Lỗi gold phải được xử lý trước khi đo chất lượng hệ thống.

Đầu ra: công cụ kiểm tra gold, báo cáo thực thi 20 câu và bản development đã rà soát kỹ thuật. Hoàn thành khi 20/20 gold chạy được, đáp án có thể truy ngược tới dữ liệu và các điểm cần đối chiếu ngữ nghĩa được ghi rõ.

### 9.4. Mốc C — Hoàn thiện bộ 100 câu hỏi và few-shot

Phân bố dự kiến giữ đúng đề xuất hiện có:

| Mức | Phạm vi | Development | Test |
| --- | --- | ---: | ---: |
| L1 | Tra cứu giá trị hiện tại | 4 | 16 |
| L2 | Lọc nhãn hoặc ngưỡng | 4 | 16 |
| L3 | `rate`, `increase`, cửa sổ thời gian | 4 | 16 |
| L4 | Tổng hợp và xếp hạng | 4 | 16 |
| L5 | Kết hợp, so sánh nhiều metric | 4 | 16 |
| Tổng | | 20 | 80 |

Công việc:

- Xây thêm 80 câu test; bảo đảm mọi gold thực thi được trên capture và có ngữ nghĩa rõ ràng.
- Dùng các kết quả quan sát được về traffic, trạng thái interface, CPU và tỷ lệ memory để có câu hỏi phân biệt được đúng/sai. Giữ một số câu zero/empty hợp lệ nhưng thống kê tỷ lệ và tránh để chúng chi phối kết quả.
- Tách development/test theo họ câu hỏi và cách diễn đạt; không tạo test chỉ bằng đổi router/interface từ câu development.
- Chốt dung sai tuyệt đối theo đơn vị bên cạnh dung sai tương đối 1%; lưu unit, expected behavior, capture/schema version và thời điểm.
- Theo proposal, hai thành viên cần độc lập viết/đối chiếu gold. Công cụ và trợ lý hỗ trợ chuẩn bị, kiểm tra; không tự coi việc máy kiểm tra là đã hoàn thành đối chiếu độc lập của hai người.
- Khóa 80 test trước tối ưu prompt; chỉ dùng 20 development để chọn ví dụ, luật và cấu hình. Model, generator và repair không nhận gold/đáp án test.
- Thống nhất một nguồn development đã review cho few-shot. Điều chỉnh `examples.py` và các chỗ đọc ví dụ ở CLI/UI/benchmark: hiện loader chỉ chấp nhận catalog có trạng thái chưa review và chưa đọc trực tiếp bộ development JSONL chính thức.
- Khi đo trên development, loại chính câu đang đo khỏi tập few-shot để tránh đưa sẵn gold của câu đó vào prompt. Khi chạy test, ví dụ chỉ lấy từ development.

Đầu ra: `data/questions/development.jsonl`, `data/questions/test.jsonl`, bản ghi đối chiếu gold và tập few-shot xuất từ development. Hoàn thành khi đủ 100 câu, đúng split 20/80 và mọi gold được kiểm tra thực thi/ngữ nghĩa.

### 9.5. Mốc D — Kiểm chứng pipeline trên dữ liệu thật

Công việc:

- Chạy B2 trước để kiểm tra đường đi câu hỏi → query → schema validation → Prometheus → câu trả lời mà chưa phụ thuộc LLM.
- Kiểm tra unit, counter/gauge, hệ số byte/bit, cửa sổ query, trạng thái admin/oper, phép chia, tập nhãn và mẫu số.
- Giữ đúng ngưỡng, hướng vào/ra và phạm vi thiết bị khi query được sửa. Chỉ lấy giá trị đã thực thi để trình bày câu trả lời.
- Phân biệt empty hợp lệ, thiếu dữ liệu, metric/label sai, lỗi cú pháp, lỗi thực thi và lỗi kết nối/dịch vụ. Empty hợp lệ không tự kích hoạt sửa điều kiện.
- Bổ sung kiểm thử tập trung cho lỗi ảnh hưởng kết luận: tên interface thật, đơn vị, nhãn, zero/empty, join và giới hạn sửa. Kiểm tra renderer/UI phân biệt `ifAdminStatus` và `ifOperStatus`.

Đầu ra: kiểm tra tích hợp với replay và báo cáo B2 trên development. Hoàn thành khi từng câu có trạng thái rõ ràng, kết quả hoặc lỗi có bằng chứng, không tạo số liệu khi API/model không hoạt động. B2 không bắt buộc hỗ trợ mọi dạng câu hỏi.

### 9.6. Mốc E — Chọn model và hoàn thiện generator/repair

Công việc:

- Kiểm tra RAM/VRAM và nơi chạy inference; chọn một model cụ thể qua adapter hiện có, thử vài câu development trước. Chốt tên/version/digest, temperature, seed, giới hạn context/output và timeout trước thực nghiệm.
- Kiểm chứng prompt chọn schema, ví dụ development và đầu ra JSON; ghi prompt/version/hash cho mỗi cấu hình.
- Kiểm tra mức độ liên quan của schema/few-shot được đưa vào prompt. Cải tiến dựa trên development khi có bằng chứng thiếu metric hoặc ví dụ không phù hợp.
- Kiểm tra repair với metric/label sai, PromQL parse error, execution error và đầu ra JSON sai; ghi chính sách trường hợp được sửa và trường hợp dừng.
- Áp dụng tối đa ba lần sửa sau lần sinh đầu, tức tối đa bốn ứng viên. Lỗi kết nối/model unavailable cần báo đúng, không được quy thành câu hỏi ngữ nghĩa sai.
- Có kiểm tra riêng bằng lỗi được chủ động đưa vào để chứng minh repair hoạt động; ghi tách khỏi kết quả benchmark tự nhiên.
- Rà soát tính công bằng của B1: không đưa schema hoặc ví dụ metric cụ thể vào prompt dưới dạng khác. Các quy tắc kiểm tra chung và trường hợp bị từ chối trước API phải được công bố.

Đầu ra: model/config cố định, prompt đã kiểm trên development, lịch sử repair và kết quả trước/sau sửa. Hoàn thành khi chạy được Full trên development, mọi lần thử được ghi lại và giới hạn sửa được kiểm chứng.

### 9.7. Mốc F — Hoàn thiện bộ chấm và khóa thực nghiệm

Các cấu hình giữ như mục 4.3: B1, B2, B3, B4a, B4b, Full. B4a/B4b tách hai yếu tố của B4 trong proposal. B2 là template; năm cấu hình có LLM dùng chung một model và thiết lập sinh.

Công việc:

- So sánh B3 và Full từ cùng ứng viên sinh đầu để đo riêng tác dụng repair; công bố cách chia sẻ ứng viên và cách ghi độ trễ/số lần gọi, tránh làm latency B3 thấp giả tạo do cache.
- Giữ nguyên snapshot, `t_eval`, test set, schema và quy tắc chấm; chỉ thay đổi yếu tố được định nghĩa cho từng cấu hình.
- Kiểm tra comparator với nhãn, số 0, empty, scalar, NaN/vô cực và dung sai. Gold lỗi làm lần chạy chưa đủ điều kiện báo cáo chính thức; không loại âm thầm khỏi mẫu số.
- Bổ sung báo cáo **tỷ lệ parse error ở ứng viên đầu và cuối** trên toàn bộ số câu. Runner hiện có EX trước/sau và lỗi tổng hợp nhưng chưa tổng hợp riêng đầy đủ hai tỷ lệ cú pháp này.
- Ghi riêng lỗi schema, parse, execution, dịch vụ/model, sai metric/label/hàm/cửa sổ/tổng hợp. Không gộp mọi HTTP 400 hoặc schema rejection thành syntax error.
- Hoàn thiện trạng thái few-shot đã review và thông tin tái lập trong manifest: code commit, prompt/schema/capture/input/examples hash, model/version/options, phiên bản Prometheus, dung sai, seed và môi trường chạy.
- Chuẩn bị output theo từng câu/cấu hình và quy trình giữ kết quả đã có nếu dừng giữa chừng. Nếu cần resume, kiểm tra cùng hash/config và không thay mẫu đầu ra đã có bằng kết quả mới tùy chọn.
- Chạy thử runner trên một tập development nhỏ, xác nhận đầy đủ file kết quả trước khi chạy toàn bộ test. Khóa code/prompt/model config sau vòng development cuối.

Đầu ra: evaluator đủ chỉ số bắt buộc và manifest cấu hình đã khóa. Hoàn thành khi một lần chạy thử có thể đối chiếu từng số trong summary về log gốc, không rò rỉ gold vào sinh query và không dùng test để chỉnh prompt.

### 9.8. Mốc G — Chạy thực nghiệm chính thức

Công việc:

- Kiểm tra đầu vào, rồi đánh giá đủ 80 câu × 6 cấu hình = 480 bản ghi câu hỏi–cấu hình, chưa tính repair hoặc lần lặp. Số lần gọi LLM có thể khác vì B2 không gọi model và B3/Full chia sẻ ứng viên đầu.
- Ghi kết quả mỗi câu, initial/final EX, câu được cứu/bị sửa sai, số vòng sửa, parse error, độ trễ, số lần gọi và token nếu model cung cấp.
- Báo cáo EX toàn bộ và theo L1–L5, chênh lệch giữa Full và baseline; tách kết quả rỗng và không rỗng để xem mức độ phân biệt của dataset.
- Dùng cùng chính sách warmup/model load cho các cấu hình khi đo latency. Nếu chạy lặp để quan sát biến động, chốt trước số lần/seed và báo cáo các lần đã chạy, không chọn riêng lần tốt nhất.
- Không tối ưu sau khi xem 80 test rồi gộp thành cùng một lần đánh giá độc lập. Nếu có thay đổi sau test, ghi phiên bản/lần chạy mới và giới hạn của kết luận.

Đầu ra: JSONL từng cấu hình, summary, run manifest, bảng số liệu/biểu đồ. Hoàn thành khi đủ các bản ghi theo thiết kế, không có gold error và có bằng chứng cho các chỉ số trong báo cáo. EX ≥80% và hơn B1/B2 ≥30 điểm phần trăm là mục tiêu nghiên cứu, không phải kết quả được mặc định sẽ đạt.

### 9.9. Mốc H — Hoàn thiện demo và bàn giao

Công việc:

- Kiểm chứng UI hiện có với câu hỏi tiếng Việt, query, thời điểm cố định, bảng nhãn/giá trị/đơn vị, trạng thái lỗi và lịch sử sửa.
- Chuẩn bị bộ câu demo về trạng thái cổng, traffic, rate/increase, tổng hợp, kết hợp metric và một trường hợp empty hợp lệ. Ví dụ repair có kiểm soát phải được ghi rõ là tình huống demo.
- Hoàn thiện báo cáo: bài toán/proposal, kiến trúc, lab và schema, cách xây gold, baseline, phương pháp chấm, kết quả, phân tích lỗi, hạn chế và hướng mở rộng.
- Chuẩn bị slide, video/kịch bản demo và hướng dẫn cài mới, khôi phục snapshot, chọn model, chạy ứng dụng và tái tạo bảng kết quả.
- Kiểm tra trên môi trường sạch phù hợp. Code, schema/tài liệu và bộ câu hỏi đã review lưu Git; capture/log/output lớn giữ local hoặc kho artifact riêng, có hash và vị trí tải nếu chia sẻ.

Đầu ra: ứng dụng demo, báo cáo, slide/video, hướng dẫn chạy lại và danh mục artifact. Hoàn thành khi người khác có thể khôi phục capture và tái tạo demo/kết quả theo tài liệu.

### 9.10. Phần việc và các lựa chọn cần chốt

| Phần việc | Cách thực hiện |
| --- | --- |
| Code, công cụ kiểm tra, chuẩn bị câu hỏi, pipeline, evaluator và tài liệu | Có thể triển khai trong workspace; kiểm tra offline kết hợp replay thật |
| Chạy replay/model khi môi trường chưa sẵn ở workspace | Dùng `tools/run_windows.ps1 prepare/start/check` trên Windows; binary, temp và log trên E |
| Đối chiếu gold độc lập | Hai thành viên thực hiện theo proposal; ghi nhận review thật |
| Chọn model/hardware | Chốt sau kiểm tra RAM/VRAM, thời gian inference và khả năng truy cập replay |
| Thời hạn từng mốc | Chốt theo lịch nộp và tốc độ model sau thử nghiệm ngắn; chưa gán thời lượng chắc chắn khi chưa đo inference |

Mốc A và chuẩn bị công cụ ở B có thể tiến hành trước khi chốt model. Sau khi khóa bộ câu hỏi và môi trường, kiểm chứng B2, phát triển LLM/repair và demo có thể chia việc; thực nghiệm chính chỉ bắt đầu sau khi mốc F hoàn thành.

Phạm vi ưu tiên vẫn là đúng proposal: câu hỏi tiếng Việt → PromQL → kết quả Prometheus → câu trả lời, có schema/few-shot/repair và thực nghiệm so sánh. Fine-tuning, chatbot nhiều lượt, thêm database, nhiều model hoặc dashboard lịch sử chỉ được xét sau các đầu ra bắt buộc.

## 10. Tiến độ thực hiện trên datasetfnl ngày 07/12/2026

Phần này ghi kết quả thực hiện kế hoạch ở mục 9; các mục trước giữ lại thiết kế
và những mốc kiểm tra đã thống nhất. Không cần chạy collector hoặc thu dataset mới.

| Mốc | Trạng thái thực tế | Bằng chứng/đầu ra |
| --- | --- | --- |
| A — Tiếp nhận và đóng băng capture | Đã kiểm tra 41/41 hash, raw, schema và coverage; bản gốc giữ nguyên | `data/capture_reference.json`, `reports/datasetfnl/gold/summary.json` |
| B — Replay/schema thật | Prometheus 3.5.0 native chạy trên bản sao snapshot; scraping tắt; 90 series tham chiếu khớp; 194 series chính đủ 720 mẫu trong giờ cuối | `data/SCHEMA.md`, schema versioned, `reports/datasetfnl/environment.json` |
| C — 100 câu và gold | Đủ 20 development/80 test, 4/16 mỗi L1–L5; 100 gold chạy hai lần giống nhau; **chưa có đối chiếu hai người** | `data/questions/`, `reports/datasetfnl/gold/`, hai phiếu `review_templates/` |
| D — Pipeline dữ liệu thật | B2 được kiểm tra trên development; 5 ca HTTP UI gồm câu đúng, empty và câu chưa hỗ trợ đã đạt | `reports/datasetfnl/ui_smoke.json`, `tools/check_ui.py` |
| E — Generator/repair/model | JSON contract, schema selection, few-shot development, giới hạn ba lần sửa và trace đầy đủ; chốt Qwen 3B Q4_K_M; exercise riêng sửa đúng 1/4 lỗi chủ động | `data/experiment.lock.json`, `nl2promql/`, `reports/datasetfnl/repair_exercise.json` |
| F — Evaluator/khóa thí nghiệm | Initial/final EX, parse, unit, L1–L5, empty, rescue/corruption, call/token/latency; resume và audit; 120 development hoàn tất, rescore 120/120 không lệch | `reports/datasetfnl/development/`, `development_rescore.json` |
| G — 80 test × 6 | Đủ 480/480, audit đạt, rescore toàn bộ không sai lệch và không gọi LLM; giữ nguyên code/prompt/câu hỏi sau khóa | `reports/datasetfnl/test/`, `test_rescore.json` |
| H — Demo/báo cáo/bàn giao | UI B2/Full v1 chạy với capture thật; có báo cáo kỹ thuật, hướng dẫn Windows, kịch bản demo, Markdown và PowerPoint 11 slide | `reports/datasetfnl/FINAL_REPORT.md`, `docs/NEXT_STAGE.md`, `docs/DEMO.md`, `reports/datasetfnl/SLIDES.pptx` |

Kiểm thử phần mềm đã đạt **84 tests**: lab 34, NL pipeline 37, evaluator 13.
GitHub Actions được cấu hình Python 3.10/3.12/3.14, kiểm tra câu hỏi và cú pháp
shell; workflow từ xa chưa chạy trong phiên làm việc local này.

### 10.1. Kết quả và giới hạn chất lượng

Development cuối: B1 0%, B2 50%, B3 25%, B4a 15%, B4b 35%, Full 25%. B4b cứu
được một câu; Full chưa cứu được câu nào. Full có 5/20 EX đúng nhưng chỉ 4/20
đúng cả unit. Qwen 3B còn nhầm metric, bỏ lọc, tự thêm tổng hợp và sửa cú pháp mà
trôi ý định; **chưa đạt mục tiêu EX của proposal**. Phân tích có dẫn chứng ở
`reports/datasetfnl/DEVELOPMENT_ERRORS.md`.

Test đã khóa cho kết quả sau; **đây là kết quả tạm thời, chưa đối chiếu gold độc lập**:

| Mode | EX đầu | EX cuối | Đúng/tổng | Đúng cả unit | Cứu được |
| --- | ---: | ---: | ---: | ---: | ---: |
| B1 | 0% | 0% | 0/80 | 0 | 0 |
| B2 | 16,25% | 16,25% | 13/80 | 12 | 0 |
| B3 | 20% | 20% | 16/80 | 15 | 0 |
| B4a | 6,25% | 6,25% | 5/80 | 2 | 0 |
| B4b | 20% | 23,75% | 19/80 | 18 | 3 |
| Full | 20% | 20% | 16/80 | 15 | 0 |

Full không cải thiện EX so với B3; parse error giảm 12 xuống 11 câu nhưng 42
query thực thi thành công vẫn sai EX. B4b có một request model timeout, giữ trong
mẫu số và latency; các mode khác không có lỗi model. Không kết luận model/schema
selection tốt hơn chỉ từ việc pipeline chạy được. Bundle, biểu đồ và dấu hiệu
lỗi được giữ lại để phân tích; không chọn lại kết quả có lợi.

Không tối ưu prompt sau khi xem test trong cùng lượt thí nghiệm. Không thu lại
capture chỉ để sửa những lỗi sinh query đã có thể quan sát trên dữ liệu hiện tại.
Model/gold/query lỗi đều được giữ trong mẫu số và bằng chứng.

### 10.2. Công việc còn cần thành viên thực hiện

- Hai người độc lập viết/đối chiếu gold theo `data/questions/REVIEW.md`; hai phiếu
  trống không chứa gold/model đã được xuất sẵn. Không coi kiểm tra máy là review người.
- Diễn tập khôi phục và demo trên Windows đích bằng launcher. Workspace đã kiểm
  chứng replay native thật trên Windows; không có yêu cầu triển khai ứng dụng lên Linux.
- Chép `error_review.csv` sang thư mục review riêng rồi điền phân loại ngữ nghĩa;
  giữ nguyên CSV/bằng chứng đã có checksum. Hoàn thiện thông tin nhóm, định
  dạng slide và quay video theo kịch bản. Nội dung slide có sẵn, video chưa được ghi.
- Nếu tiếp tục cải thiện, tạo experiment phiên bản mới từ development, giữ khóa/kết
  quả cũ. Model mạnh hơn hoặc kiểm tra ngữ nghĩa là hướng nghiên cứu tiếp, không
  có bảo đảm đạt 80% chỉ bằng tăng model hoặc thu thêm dữ liệu.

Code/schema/câu hỏi và các bằng chứng nhỏ trong `reports/` phù hợp đưa lên Git.
Capture, snapshot, replay copy, model/binary, log đầy đủ và pilot trong runtime
vẫn được `.gitignore` loại trừ. Khi đổi máy chỉ chép capture cần dùng, không phải
mang toàn bộ runtime.

## 11. Vòng cải tiến ngữ nghĩa v2–v4 trên Windows

Theo yêu cầu mới, chỉ giữ Linux cho lab thu metric. Ứng dụng, replay, Ollama và
đánh giá dùng Windows; tài liệu vận hành ở `docs/NEXT_STAGE.md`. Mã v1 cùng kết
quả trên được giữ nguyên. V2 là phiên bản trung gian đã khóa, đạt 20/20 development
nhưng chỉ 26/80 (32,5%) regression. `nl2promql_v3/` đã mở rộng grammar dựa
trên những lỗi đã thấy; không sửa mã v1/v2 đã khóa rồi ghi đè kết quả lịch sử.

Kế hoạch cải tiến: chuẩn hóa tiếng Việt và alias; trích định danh/cửa sổ/chiều/đơn vị;
biểu diễn ý định có kiểu; compiler PromQL xác định; model hỗ trợ JSON ý định khi
luật chưa đủ; cổng kiểm ngữ nghĩa và câu mơ hồ; kiểm regression/paraphrase cùng
thực thi snapshot. Không dùng bảng tra câu hỏi sang gold. Thứ tự thực hiện, trạng
thái và số đo thực tế cập nhật trong [progress.md](progress.md).

Test v1 đã được xem và dùng để phân tích grammar; đánh giá v3 trên 80 câu đó là
**regression phát triển**, không phải
lần test độc lập mới. Sau khi chốt phiên bản mới, cần gold do người thật duyệt và
bộ held-out mới để đánh giá khái quát. Capture hiện có đủ để phát triển và đo
những lỗi sinh query; không cần thu lại chỉ vì thay parser hoặc model.

V3 hoàn tất năm bộ với 206 quyết định: 178/178 câu trả lời đúng EX và đơn vị,
28/28 guard, 78/78 tập slot, 139/139 câu khác rỗng/khác toàn 0. Regression 80/80
đã được dùng để thích nghi grammar; không phải blind test hay bằng chứng model
sinh PromQL tốt hơn. 217 test offline, 66 ca HTTP thật và cold start native
Windows không model/không tải mới đã đạt. Báo cáo:
[reports/datasetfnl/v3/REPORT.md](reports/datasetfnl/v3/REPORT.md), verification
và khóa `data/experiment.v3.lock.json`. Chi tiết đầy đủ ở progress.md.

Challenge mới do agent chỉ đọc schema soạn sau khi khóa có 10/20 EX nhưng chỉ
9/20 EX + đơn vị, cùng 4/4 guard đúng. V4 đã mở rộng quy tắc tổng quát
từ các lỗi mới; challenge đã lộ nên trở thành regression ở v4. Không sửa hoặc
che lỗi v3, không coi 80/80 trên bộ đã thích nghi là độ chính xác trên câu mới.

V4 hoàn tất 230 quyết định: 198/198 câu đúng EX + đơn vị, 32/32 guard,
153/153 khác rỗng/khác toàn 0 và 98/98 slot câu trả lời khớp (98/102 nếu tính
cả metadata guard dừng sớm). Có 77 test v4, 294 test toàn bộ và 90 ca HTTP thật
đạt. Regression 80/80 và challenge cũ 20/20 đã thích nghi, chưa là test độc lập.
Chi tiết: [báo cáo v4](reports/datasetfnl/v4/REPORT.md), progress.md và khóa
`data/experiment.v4.lock.json`. V1–v3 cùng mọi lỗi lịch sử được giữ nguyên.
