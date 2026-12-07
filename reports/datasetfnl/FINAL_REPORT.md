# Hỏi dữ liệu giám sát bằng ngôn ngữ tự nhiên

Báo cáo triển khai kỹ thuật · Nhóm 7 · cập nhật 07/12/2026.

Đây là báo cáo **thí nghiệm v1 đã khóa**; các số đo bên dưới được giữ nguyên.
Ứng dụng cải tiến theo phiên bản và tiến trình mới ở [progress.md](../../progress.md).
Vận hành ứng dụng thống nhất trên Windows theo [runbook](../../docs/NEXT_STAGE.md).

Hệ thống đã thực thi luồng câu hỏi tiếng Việt → PromQL → Prometheus replay → câu
trả lời, với schema thực tế, few-shot từ development và repair có giới hạn. Kết quả
model là kết quả tạm thời: gold đã qua kiểm tra kỹ thuật nhưng chưa có đối chiếu
độc lập của hai thành viên. Không coi việc query thực thi thành công là bằng chứng
model hiểu đúng câu hỏi.

## 1. Bài toán và phạm vi theo proposal

Đầu vào gồm câu hỏi tiếng Việt, schema metric/label quan sát được và thời điểm truy
vấn. Đầu ra gồm PromQL, nhãn/giá trị thực thi, đơn vị và diễn giải ngắn. Thực nghiệm
so sánh B1, B2, B3, B4a, B4b và Full trên cùng snapshot, câu hỏi và bộ chấm.

Các điều chỉnh kỹ thuật đối với ví dụ trong proposal được công bố:

- `ifInErrors` là lỗi IF-MIB đầu vào, chưa xác định riêng CRC.
- `tc netem` không bảo đảm làm tăng SNMP error/discard; chỉ dùng giá trị thật quan sát được.
- B2 là template và không gọi LLM; các nhánh có LLM dùng chung model/options.
- B4 tách thành B4a bỏ few-shot và B4b bỏ chọn lọc schema để phân biệt hai yếu tố.
- Empty hợp lệ không kích hoạt repair; không bỏ điều kiện để ép có dữ liệu.
- EX ≥80% và hơn baseline ≥30 điểm phần trăm là mục tiêu nghiên cứu, không phải kết quả mặc định.

## 2. Capture và schema

Lab Linux có bốn router container với SNMP agent, SNMP Exporter và Prometheus.
Capture gốc `nl_lab/runtime/datasetfnl/` được giữ nguyên. Replay dùng bản sao TSDB
và không cấu hình scraping. Bộ query dùng thời điểm `1796617999.0658598`
(07/12/2026 11:33:19 +07).

Kiểm tra capture gồm 41/41 hash file, 347400 raw samples và 360 raw series. Schema
NL giới hạn ở 12 metric / 194 series: 90 IF-MIB, 8 processor, 48 storage size và
48 storage used. Mỗi series chính có 720 mẫu trong giờ cuối; cửa sổ một giờ đủ dữ
liệu. Nhãn và giá trị của 90 series interface tham chiếu khớp replay.

Chi tiết: [SCHEMA.md](../../data/SCHEMA.md),
[tham chiếu capture](../../data/capture_reference.json),
[bằng chứng gold/replay](gold/summary.json).

Counter error/discard đều bằng 0. `ifHighSpeed` đều 10000 Mbps danh định, khác
shaping. CPU/storage là góc nhìn agent trên Linux host dùng chung. Storage chưa có
hệ số allocation để tự quy đổi byte, nên chỉ dùng đơn vị gốc hoặc tỷ lệ cùng định
danh. Những giới hạn này được giữ trong câu hỏi và diễn giải.

## 3. Bộ câu hỏi và kiểm tra gold

100 câu được chia 20 development / 80 test, tương ứng 4 / 16 câu ở mỗi mức L1–L5.
Mỗi câu lưu gold, đơn vị, dung sai, phạm vi, expected behavior, schema version,
thời điểm, split và review status. Không có câu hoặc ID trùng nhau sau chuẩn hóa.

Tất cả gold được thực thi hai lần trên replay và cho kết quả giống nhau, không có
giá trị nonfinite. Trong toàn bộ 100 câu có 5 empty và 17 vector không rỗng nhưng
toàn giá trị 0. Riêng test có 3 empty và 15 all-zero. Các câu này vẫn được giữ và
báo riêng khi đánh giá; EX trùng trên một snapshot không chứng minh hai query luôn
tương đương ngữ nghĩa.

Các câu hỏi do công cụ hỗ trợ chuẩn bị; `review_status=technically_reviewed_gold`
và `human_reviewers=[]` phản ánh đúng trạng thái. Quy trình đối chiếu người thật
nằm trong [REVIEW.md](../../data/questions/REVIEW.md). Không tự gắn chữ ký hoặc
chuyển kết quả thành chính thức. Việc chia split hiện không phải một chứng nhận
khái quát sang miền mới hoặc các họ phép toán hoàn toàn chưa thấy.

## 4. Pipeline và repair

`SchemaRegistry` nạp schema đóng băng, chọn metric theo câu hỏi và giữ các tổ hợp
nhãn đã quan sát. Few-shot được xếp hạng từ 20 development; khi đo development,
câu đang đo bị loại khỏi ví dụ. Gold test chỉ được evaluator dùng để chấm.

Model trả JSON theo contract gồm query, unit, metrics, window và yêu cầu làm rõ.
Validator kiểm tra metric, label, giá trị label/định danh ghép và yêu cầu counter
cho rate/increase. Prometheus kiểm tra cú pháp/kiểu và thực thi query tại thời điểm
cố định. Câu trả lời được tạo từ giá trị đã thực thi.

Full/B4a/B4b được sửa tối đa ba lần, tức bốn ứng viên. Phản hồi chỉ gồm lỗi
contract/schema/API cùng query/output trước. Mất kết nối/model không sẵn dừng với
trạng thái lỗi; empty hợp lệ dừng thành công. Repair không có gold để nhận biết
mọi query đã chạy nhưng sai ý định. B3 và Full dùng cùng ứng viên đầu để đo đóng
góp của repair; token/latency logic tính phần sinh đầu cho cả hai, số call thực
được ghi riêng.

Sơ đồ và định nghĩa từng mode: [ARCHITECTURE.md](../../docs/ARCHITECTURE.md).

## 5. Môi trường và quy trình thực nghiệm

Inference local dùng `qwen2.5:3b-instruct-q4_k_m`, temperature 0, seed 7,
context 16384, output tối đa 1024 token, timeout mặc định 120 giây. Digest model,
Ollama 0.40.16, code/prompt/input/examples/capture hash nằm trong manifest và
[experiment lock](../../data/experiment.lock.json).

Máy kiểm chứng dùng Core i5-12500H, RAM khoảng 16 GiB, RTX 3050 Laptop 4 GiB,
Python 3.14.5 và Prometheus 3.5.0 native Windows. Binary được kiểm checksum chính
thức; replay trên bản sao snapshot thu từ lab khớp dữ liệu tham chiếu. Replay,
inference, UI và đánh giá vận hành native trên Windows; máy thu metric chỉ cung
cấp capture nguồn, không phải môi trường triển khai ứng dụng.

Sau vòng development cuối, khóa code/prompt/model/câu hỏi trước test. Mỗi record
được ghi ngay, flush/fsync và checksum để resume mà không thay dự đoán đã có.
Test được dùng để đo và phân tích, không để chỉnh prompt trong cùng thí nghiệm.
Một pilot 7B chậm do giới hạn tài nguyên đã dừng và không được tính vào bảng chính;
các log pilot vẫn được giữ local.

Trong lượt test có một lỗi model ở B4b/T_L4_06: `Cannot reach Ollama: timed out`.
Latency của record này là khoảng 1217,9 giây, dù adapter đặt socket timeout 120
giây. Các request sau tiếp tục thành công. Giữ nguyên record lỗi trong mẫu số,
không chạy lại riêng để thay điểm; thời gian đo lượt này chịu ảnh hưởng của gián
đoạn dịch vụ. Chưa kết luận nguyên nhân từ log hiện có.

Chi tiết môi trường: [environment.json](environment.json).

## 6. Chấm điểm và bằng chứng

EX so kiểu kết quả, tập nhãn không phụ thuộc thứ tự (bỏ `__name__`) và giá trị
theo `max(epsilon_abs, 0.01 × abs(gold))`. Dung sai tuyệt đối theo đơn vị được
chốt trước test. Query lỗi, bị từ chối hoặc chưa hỗ trợ vẫn ở mẫu số. Kiểm tra
đúng cả unit được báo bổ sung và không thay đổi định nghĩa EX của proposal.
Unit agreement so nhãn đơn vị model khai báo với metadata câu hỏi, chưa phải bộ
phân tích thứ nguyên tổng quát cho mọi biểu thức PromQL. Storage theo allocation
unit dùng nhãn `unknown` vì chưa có enum chuyên biệt và không tự đổi sang byte.

Parse error chỉ được đếm khi Prometheus xác nhận lỗi cú pháp/kiểu; schema
rejection được ghi riêng. Số ứng viên chưa đến API để kiểm tra cú pháp giúp tránh
diễn giải tỷ lệ parse thấp do nhiều query đã bị chặn trước đó.

Development có 120 kết quả (20 × 6); xem [bảng development](development/REPORT.md)
và [phân tích lỗi](DEVELOPMENT_ERRORS.md). Test có thiết kế 480 kết quả (80 × 6);
bảng toàn bộ, theo L1–L5, empty, unit, parse, repair và latency ở
[báo cáo test](test/REPORT.md). Bundle gồm prediction/gold query, score, hash và
provenance; log đầy đủ theo từng lần thử vẫn nằm trong runtime.

`audit_benchmark.py` tính lại EX từ log gốc, kiểm tra ID/hash, giới hạn repair,
nguồn ví dụ, thống nhất model và chia sẻ B3/Full. `rescore_benchmark.py` thực thi
lại các query đã xuất trên replay để xác nhận score, không gọi model.

Đã hoàn tất 480/480 bản ghi và audit đạt. Chấm lại 480 record với 202 biểu thức
duy nhất không có sai lệch, **0 call model**; xem [test_rescore.json](test_rescore.json).
Development cũng được chấm lại 120/120 không sai lệch. Khóa/hash của câu hỏi,
code, prompt và cấu hình model khớp từ development cuối đến hết test.

### 6.1. Kết quả test tạm thời

| Mode | EX đầu → cuối | Đúng/tổng | Đúng cả unit | Cứu được | Parse đầu → cuối |
| --- | ---: | ---: | ---: | ---: | ---: |
| B1 | 0% → 0% | 0/80 | 0 | 0 | 0 → 0 |
| B2 | 16,25% → 16,25% | 13/80 | 12 | 0 | 0 → 0 |
| B3 | 20% → 20% | 16/80 | 15 | 0 | 12 → 12 |
| B4a | 6,25% → 6,25% | 5/80 | 2 | 0 | 13 → 12 |
| B4b | 20% → 23,75% | 19/80 | 18 | 3 | 14 → 12 |
| Full | 20% → 20% | 16/80 | 15 | 0 | 12 → 11 |

**Chưa đạt mục tiêu EX ≥80%.** Full hơn B1 20 điểm phần trăm, hơn B2 3,75 điểm,
đều chưa đạt mức cải thiện 30 điểm kỳ vọng. Full không tăng EX so với B3. B4b
đạt cao nhất trong lượt đo và cứu được ba câu, nhưng không đủ để kết luận toàn bộ
schema luôn tốt hơn chọn lọc schema, đặc biệt khi chưa có gold review và lặp lại.

Full có 58 câu thực thi thành công; **42/58 vẫn sai EX**. Parse giảm một câu
(15% → 13,75% trên tổng 80), số ứng viên chưa được API kiểm tra cú pháp giảm
16 → 11. Kết quả này cho thấy sửa để query chạy được chưa bảo đảm đúng ý định.
Full không đúng câu L5 nào (0/16); L1/L2 mỗi mức 6/16, L3 1/16, L4 3/16.

Full khớp 2/3 gold empty nhưng chỉ 14/77 gold nonempty. Cần đọc cùng số câu 0 và
đơn vị để tránh diễn giải quá mức. B1 có 80/80 ứng viên chưa được API kiểm tra cú
pháp vì bị từ chối/làm rõ trước đó; số parse 0 không có nghĩa B1 sinh cú pháp tốt.

[test_error_signals.json](test_error_signals.json) ghi dấu hiệu khác metric,
selector, cửa sổ, hàm, tổng hợp, nhãn nhóm và unit trên 411 bản ghi EX sai của
sáu mode. Các dấu hiệu có thể chồng lấp; cấu trúc khác không chứng minh nguyên
nhân ngữ nghĩa vì có các cách viết PromQL tương đương. Chúng hỗ trợ review thủ
công, không thay thế nhãn lỗi do người đọc đối chiếu và không chỉnh điểm/prompt.

### 6.2. Kiểm chứng demo và repair riêng

84 unit tests đạt (34 lab, 37 pipeline, 13 evaluator). Giao diện đã qua năm ca
HTTP B2, gồm empty và câu chưa hỗ trợ; một câu development Full qua HTTP trả
đúng query result và unit, không cần repair. Đây là smoke tích hợp, không tăng
mẫu số hoặc điểm của benchmark; xem [ui_smoke.json](ui_smoke.json) và
[ui_full_demo.json](ui_full_demo.json).

[repair_exercise.json](repair_exercise.json) thử bốn lỗi được đưa vào ứng viên
đầu: sai nhãn, sai metric, lỗi cú pháp và JSON không đủ trường. Các lần sửa sau
đó là phản hồi Ollama thật. Cả bốn kết thúc ở query chạy được, **chỉ một câu giữ
đúng kết quả và unit**: lỗi JSON được sửa đúng. Ba trường hợp khác bị thêm điều
kiện `!= 1`, đổi câu hỏi đọc trạng thái thành lọc cổng không up và trả empty.
Do đó không được báo là repair thành công 4/4; đúng ngữ nghĩa chỉ 1/4 trong
exercise riêng, không gộp vào EX test tự nhiên.

[model_preflight.json](model_preflight.json) chứng minh công cụ kiểm tra model
sinh được JSON hợp lệ. Lần kiểm tra này thực hiện **sau lượt benchmark đã khóa**,
không được dùng để tuyên bố đã loại cold-load khỏi latency của lượt đó. Lượt
thực nghiệm mới cần đặt kiểm tra này trước vòng inference dài trên Windows.

## 7. Giới hạn và phần bàn giao

Đây là một lượt đo trên một capture và một máy inference. Cache/nạp model/thứ tự
mode ảnh hưởng latency; chưa có nhiều lần lặp để kết luận khác biệt thống kê.
Schema nhỏ, cách hỏi nhân tạo, nhiều counter lỗi bằng 0 và tài nguyên host dùng
chung giới hạn mức khái quát. Mục tiêu chất lượng phải đánh giá bằng số liệu thực
tế; kiểm thử phần mềm đạt không có nghĩa model đạt mục tiêu EX.

Công việc tiếp theo cần người thật: hai thành viên độc lập đối chiếu gold, quyết
định các trường hợp bất đồng, diễn tập trên Windows đích và quay video. Nội dung
[slide Markdown](../../docs/SLIDES.md), [PowerPoint 11 slide](SLIDES.pptx),
[kịch bản demo](../../docs/DEMO.md) và
[hướng dẫn chạy lại](../../docs/NEXT_STAGE.md) đã có. Chưa tạo video hoặc tuyên bố
đã hoàn thành các bước cần thành viên trực tiếp thực hiện.

Khi phân loại lỗi thủ công, chép `error_review.csv` ra ngoài bundle rồi điền vào
bản sao; giữ nguyên file query/score/summary đã khóa checksum để còn rescore được.

Nếu tiếp tục cải thiện model/kiểm tra ngữ nghĩa, dùng development và tạo phiên bản
experiment mới, giữ khóa và kết quả hiện tại. Không cần thu lại capture chỉ để
khắc phục các lỗi sinh PromQL đã thấy. Code/schema/câu hỏi/báo cáo nhỏ có thể đưa
lên Git; capture, snapshot, binary, full trace và cache vẫn local trong runtime.
