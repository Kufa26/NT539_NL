# Kế hoạch phát triển: Hỏi dữ liệu giám sát bằng ngôn ngữ tự nhiên

Nguồn: `Proposal_Group7.pdf`, 2 trang, Nhóm 7. Repository có lab SNMP/Prometheus, pipeline NL, UI và evaluator; chưa có kết quả Linux/model được xác nhận để báo cáo thực nghiệm.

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

**Công nghệ:** Python cho pipeline và bộ đánh giá; giao diện localhost cho bản demo; Prometheus HTTP API cho metadata và thực thi; Docker Compose trên Linux cho bốn router, SNMP agent và SNMP Exporter. Windows chỉ dùng để chỉnh sửa/kiểm thử offline; capture chính thức phải chạy trên Linux. Chỉ duy trì phương án SNMP lab này.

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
nl_lab/                # Lab Linux, SNMP, Prometheus, capture và replay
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
tools/                 # Kiểm tra định dạng câu hỏi
README.md
.env.example           # Tên biến cấu hình; không chứa API key thật
```

Kiểm thử tập trung vào các điểm có thể làm sai kết luận: đổi đơn vị, counter/gauge, so khớp nhãn và zero, giới hạn repair, empty hợp lệ, và luồng hỏi → thực thi → trả lời trên snapshot. Một lần chạy thực nghiệm bắt buộc ghi model/config, phiên bản code/prompt/schema/dataset và `t_eval`.

## 8. Ưu tiên và tiêu chí bàn giao

**P0 — Có luồng chạy được:** dữ liệu giám sát, schema thật, sinh một truy vấn, thực thi và trả lời đúng đơn vị; hoàn thành sớm trong tuần 1–3.

**P1 — Đáp ứng proposal:** 100 câu đã đối chiếu, split 20/80, snapshot tái lập, L1–L5, repair tối đa 3 lần, đầy đủ baseline và các chỉ số bắt buộc; hoàn thành trước khi kết thúc tuần 5.

**P2 — Chỉ làm khi còn thời gian:** biểu đồ lịch sử, retrieval bằng embedding, mở rộng nhiều thiết bị/metric hoặc thêm model so sánh.

Ứng dụng đủ điều kiện bàn giao khi một người khác có thể khôi phục dữ liệu và chạy demo theo tài liệu; câu trả lời truy ngược được tới query và kết quả; bộ đánh giá tái tạo được bảng kết quả. EX ≥ 80% và mức cải thiện ≥ 30 điểm phần trăm được đánh giá như kết quả nghiên cứu, không dùng để thay thế việc báo cáo trung thực khi chưa đạt.

### Công việc có thể làm trong lúc chờ capture Linux

Đã chuẩn bị bộ chấm instant PromQL trong `evaluation/`: chạy gold và truy vấn dự đoán tại cùng `eval_time`, đối chiếu kiểu kết quả, nhãn và giá trị có dung sai; tổng hợp EX toàn bộ và theo L1–L5. Phần này có thể kiểm tra bằng dữ liệu giả và không phụ thuộc Docker hay dataset. Hướng dẫn, định dạng JSONL và lệnh chạy nằm trong `evaluation/README.md`.

Tiếp tục độc lập với dataset bằng cách rà soát 20 câu development, chuẩn hóa định dạng dữ liệu cho câu hỏi/gold, và chốt dung sai tuyệt đối theo đơn vị. Chưa khóa gold chính thức hoặc tạo test set 80 câu cho tới khi schema, labels và các kịch bản metric được xác minh trên capture Linux. Sau khi dataset có, xác nhận schema và gold trên snapshot replay cố định, rồi kiểm chứng pipeline generator/repair đã triển khai bằng dữ liệu thật.
Đã triển khai thêm các phần có thể hoàn thành trước capture:

- `nl2promql/schema.py`: registry, chọn metric theo từ khóa/từ đồng nghĩa, context có hash và phân biệt catalog chưa xác minh với capture đã đóng băng.
- `nl2promql/validation.py`: kiểm tra metric/label/giá trị label, kiểu counter/gauge và giới hạn cú pháp của phiên bản đầu.
- `nl2promql/pipeline.py`: các cấu hình B1/B2/B3/B4a/B4b/Full, thời điểm cố định, lịch sử ứng viên và repair tối đa 3 lần.
- `nl2promql/rules.py`: baseline B2 sinh các query IF-MIB trạng thái, counter, rate/increase và tốc độ; metric qdisc/probe/cgroup bị loại khỏi schema chính thức.
- `nl2promql/llm.py` và `nl2promql/prompts/`: adapter Ollama local, prompt JSON có version/hash, không tự tải model và không gửi dữ liệu ra ngoài.
- `nl2promql/web.py`: UI localhost tối giản; `evaluation/benchmark.py`: chạy nhiều cấu hình trên cùng capture và báo cáo initial/final EX, rescue/corruption, lỗi, độ trễ.
- `data/questions/development.jsonl`: 20 dòng theo format evaluator, vẫn được đánh dấu `unreviewed`; `tools/validate_questions.py` chỉ kiểm tra hình dạng.

Kiểm thử offline gồm lab exporter/capture, schema, pipeline và evaluator; Compose config cùng shell syntax được kiểm tra. Chúng kiểm tra contract và luồng bằng dữ liệu giả; chưa chứng minh Docker networking, metric, label, snapshot restore, gold query hoặc chất lượng model trên Linux thật. Trước profile 80 phút, chạy `./run_lab.sh preflight`, smoke capture và replay trên Linux; xem `nl_lab/README.md` để biết cổng kiểm soát và recovery.
