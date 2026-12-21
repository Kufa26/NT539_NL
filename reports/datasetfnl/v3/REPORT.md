# Báo cáo cải tiến v3 trên Windows

V3 đạt **80/80 EX và đúng đơn vị trên bộ 80 câu regression đã lộ**, so với
26/80 của v2 semantic trên cùng bộ câu hỏi. V3 đã được chỉnh sau khi phân tích
những câu và lỗi của bộ này: đây là kết quả regression có thích nghi, chưa phải
kết quả kiểm thử độc lập hay bằng chứng đạt mục tiêu EX ≥80% của proposal.

**Kiểm tra mới sau khi khóa cho thấy giới hạn rõ:** trên 20 câu do một agent
khác soạn chỉ từ schema, v3 đúng **9/20 EX + đơn vị**, **10/20 EX**, cùng 4/4
guard làm rõ đúng. Điểm 80/80 trên bộ đã thích nghi không phản ánh khả năng hiểu
mọi cách diễn đạt mới. Mã/khóa và toàn bộ lỗi v3 được giữ nguyên; v4 tiếp tục sửa
grammar ở phiên bản riêng. Đây vẫn là câu/gold do công cụ tạo, chưa có review
người thật, không phải chứng nhận đánh giá độc lập theo proposal.

Tất cả số đo chính bên dưới đến từ bộ phân tích ý định và bộ biên dịch PromQL
theo quy tắc ở chế độ `semantic`, **không gọi mô hình**. Không diễn giải các số đo
này thành mức cải thiện của LLM sinh PromQL. Kết quả v1/v2 và capture gốc được giữ
nguyên để đối chiếu.

## 1. Thay đổi đã triển khai

- Chuẩn hóa tiếng Việt có dấu/không dấu, tiếng Anh và từ đồng nghĩa; trích xuất
  metric family, thiết bị, interface, cửa sổ, phép toán, điều kiện và đơn vị.
- Phân biệt counter gốc, tốc độ `rate`, lượng tăng `increase`, `resets`, `changes`
  và phép tổng hợp; hỗ trợ tổng/hiệu/tỷ lệ giữa chiều nhận và gửi.
- Bổ sung CPU, storage theo schema quan sát được, min/max/avg theo thời gian,
  nhóm theo thiết bị, count/stddev, top/bottom và điều kiện trạng thái kết hợp.
- Giữ đúng byte/s, bit/s và tỷ lệ phần trăm; xử lý dấu phẩy thập phân; từ chối
  quy đổi storage sang byte khi capture chưa có hệ số allocation.
- Kiểm tra tổ hợp thiết bị/interface thật trong schema. Câu mơ hồ hoặc đòi hỏi
  dữ liệu ngoài schema được yêu cầu làm rõ, không tự chọn phép đo thay thế.
- Tách phân tích ngôn ngữ khỏi biên dịch: compiler tạo PromQL từ các slot đã
  kiểm tra, sau đó validator và Prometheus kiểm chứng query tại thời điểm dataset.
- CLI, web UI và replay chạy native Windows. Thời điểm snapshot được khóa theo
  manifest, UI hiển thị cảnh báo dữ liệu lịch sử và giới hạn của metric.

## 2. Kết quả sau khi khóa mã

Mỗi thư mục có `predictions.jsonl`, `summary.json`, `run_manifest.json` và báo cáo
riêng. EX so sánh nhãn/giá trị của kết quả thực thi với gold trên cùng snapshot;
EX + đơn vị đòi hỏi thêm đơn vị đúng. Các slot ngữ nghĩa được chấm riêng ở những
bộ có annotation slot, để giảm khả năng hai query khác ý vẫn trùng giá trị.

| Bộ đánh giá | Tổng quyết định | Câu trả lời đúng EX + đơn vị | Slot đúng | Làm rõ đúng | EX + đơn vị trên kết quả khác rỗng và khác toàn 0 |
|---|---:|---:|---:|---:|---:|
| [Development gốc](development/summary.json) | 20 | 20/20 | Không gán slot riêng | 0/0 | 16/16 |
| [Diễn đạt lại và guard](paraphrases/summary.json) | 60 | 40/40 | 40/40 | 20/20 | 32/32 |
| [CPU/storage và guard](resources/summary.json) | 16 | 12/12 | 12/12 | 4/4 | 10/10 |
| [Phép toán có chủ đích và guard](targeted/summary.json) | 30 | 26/26 | 26/26 | 4/4 | 19/19 |
| [Regression đã lộ](regression/summary.json) | 80 | 80/80 | Không gán slot riêng | 0/0 | 62/62 |

Tổng cộng: **206 quyết định**, gồm **178 câu có thể trả lời** và **28 câu cần làm
rõ**. Cả 178 câu đều đúng EX + đơn vị; cả 28 guard trả đúng trạng thái làm rõ;
**78/78 tập slot được gán nhãn** khớp. Đây là tổng số dòng đánh giá, không phải
206 mẫu độc lập: các bộ dùng chung họ metric, cấu trúc và có diễn đạt lại.

Trong 80 câu regression, mỗi mức L1–L5 đạt 16/16. Có 62 câu có kết quả khác rỗng
và khác toàn 0; 18 câu còn lại là 3 empty và 15 all-zero đã có từ bộ gốc. Chúng
được giữ trong báo cáo và không dùng để suy ra tương đương ngữ nghĩa giữa query.
Tổng năm bộ có 139 câu thuộc nhóm khác rỗng/khác toàn 0, tất cả đúng EX + đơn vị.

Mỗi run ghi `model_calls=0`, `errors=[]`, `official=false`. Median latency đo
được lần lượt là 15,84 ms; 12,81 ms; 16,57 ms; 3,70 ms và 14,79 ms theo thứ tự
bảng. Một số run chạy đồng thời, nên số này chỉ mô tả phiên đo, không dùng để
khẳng định lợi thế latency giữa các bộ hay so với model.

## 3. So sánh với các phiên bản được giữ nguyên

| Phiên bản/chế độ | EX trên 80 câu | EX + đơn vị | Cách sử dụng bộ câu hỏi |
|---|---:|---:|---|
| V1 Full | 16/80 | 15/80 | Thí nghiệm v1 được khóa trước khi phân tích lỗi test |
| V1 B4b | 19/80 | 18/80 | Baseline v1 tốt nhất theo EX |
| V2 semantic | 26/80 | 26/80 | Phiên bản trung gian, giữ kết quả và code lock riêng |
| V3 semantic | 80/80 | 80/80 | Đã thích nghi sau khi xem câu/lỗi regression |

Chênh lệch này cho thấy khả năng sửa các lỗi đã biết trong phạm vi schema và họ
câu hỏi hiện có. Thiết kế thí nghiệm khác nhau và việc sử dụng test để cải tiến
khiến bảng chưa hỗ trợ kết luận về khả năng khái quát hay ý nghĩa thống kê.
Không ghi đè số v1 bằng v3. Bản giải thích v1 đã hợp nhất vào [Proces.md](../../../Proces.md); bằng chứng máy đọc được vẫn ở `reports/datasetfnl/test/`.

## 4. Phần mô hình tùy chọn

Chế độ `hybrid` chỉ dùng model khi bộ phân tích cần hỗ trợ nhận diện metric
family. Model trả family cùng bằng chứng trích nguyên văn từ câu hỏi; model
không được cung cấp PromQL, selector, đơn vị, threshold, cửa sổ hay aggregation
để thực thi trực tiếp. Các thành phần đó vẫn do parser/compiler kiểm soát.

[Ba probe HTTP phát triển](model_family_probes.json) với model local có 2 diễn
giải đúng và 1 yêu cầu làm rõ an toàn: hai câu diễn đạt CPU được hiểu đúng, câu
`Is R3 eth1 alive?` chưa được tự diễn giải thành trạng thái interface. Mỗi probe
gọi model một lần. Đây là probe phát triển với expected interpretation do công
cụ soạn, chạy trước lần khóa cuối; không phải benchmark hoặc gold do người đánh
giá độc lập. Không cộng chúng vào bảng năm run chính.

## 5. Kiểm chứng, dữ liệu và khả năng tái lập

Trước khi khóa, 60/60 test v3 đã qua: 9 pipeline, 44 ngữ nghĩa/compiler an toàn và
7 HTTP. Test HTTP được chạy lại ba lần liên tiếp sau khi sửa xử lý body của POST
bị từ chối Origin trên Windows. Bộ launcher Windows có 12/12 test qua. Các test
này kiểm tra hành vi và giới hạn triển khai; chúng không thay thế đánh giá NL
độc lập.

Năm run chính đều hoàn tất trên Windows với cùng bản mã khóa:

- [Code lock v3](../../../data/experiment.v3.lock.json):
  `9658c51419915a28d6d939d4a30370efb07840cbb034f76b56723865c7c130c3`.
- Capture `datasetfnl`, 41/41 hash file được preflight xác minh; capture nguồn
  và thư mục `.run` được giữ nguyên.
- `eval_time=1796617999.0658598`, tương ứng 07/12/2026 11:33:19 +07.
- Schema ngữ nghĩa SHA256:
  `8684a688d10e542ea9e0d921f595dcf8fac0f0fb17b460ed150fc8938a24eb3e`.
- Prometheus 3.5.0 native Windows trên bản sao snapshot, scraping bị tắt.
  Preflight xác minh 90 series interface tham chiếu và tối thiểu 720 mẫu/series
  trong giờ cuối cho cả 12 metric chính.
- Mỗi `run_manifest.json` lưu code lock, hash input/predictions/summary, schema,
  capture, Python, hệ điều hành và kết quả preflight; có thể đối chiếu kết quả mà
  không thu dataset lại.

Hướng dẫn chạy và đo lại dùng PowerShell tại
[docs/NEXT_STAGE.md](../../../docs/NEXT_STAGE.md). Máy Linux chỉ còn vai trò
tạo/thu dataset theo [nl_lab/README.md](../../../nl_lab/README.md).

## 6. Giới hạn và bước đánh giá tiếp theo

### Kiểm tra cách diễn đạt mới sau khi khóa v3

Một agent khác chỉ được đọc schema để soạn 20 câu có thể trả lời và 4 câu cần
làm rõ, không đọc parser, corpus câu hỏi hoặc kết quả đã có. Bộ này được chạy
một lần trên mã v3 đã khóa và giữ lại toàn bộ dự đoán/lỗi trong
[postfreeze_challenge](postfreeze_challenge/REPORT.md).

| Chỉ số | Kết quả |
| --- | ---: |
| EX | 10/20 |
| EX và đơn vị | **9/20 (45%)** |
| Guard làm rõ | 4/4 |
| Tập slot đúng | 10/24 |
| Khác rỗng/khác toàn 0, EX và đơn vị | 7/14 |

Nguồn câu hỏi khác với người sửa parser giúp tìm thêm lỗi cách diễn đạt, nhưng
vẫn là kiểm tra do máy soạn, gold chưa được hai người duyệt. Không gộp 24 ca này
vào 206 quyết định phát triển đạt ở bảng trước, không bỏ các lỗi để chỉ giữ tỷ
lệ cao. Sau khi phân tích kết quả, bộ challenge đã lộ và trở thành regression
cho các phiên bản tiếp theo.

V4 mở rộng quy tắc tổng quát cho số nhiều tiếng Anh, đơn vị, dạng discard,
xếp hạng số viết chữ, nhóm theo thiết bị, đếm giá trị khác 0, diễn giải mã trạng
thái và phân biệt counter gốc với tốc độ. V3 không được sửa rồi báo lại như cùng
một lần khóa. Theo dõi [Proces.md](../../../Proces.md) cho kết quả phiên bản
tiếp theo.

Các bộ paraphrase, resource, targeted đều là tài liệu phát triển; chúng không
phải holdout độc lập. Gold hiện mới được kiểm tra kỹ thuật, chưa có hai người
review độc lập. Cần giữ nguyên code lock v3 rồi xây một tập mới chưa dùng để
chỉnh parser, cho người review kiểm tra câu/gold/đơn vị và đo một lần theo quy
trình đã công bố. Nếu dùng lỗi của tập mới để sửa tiếp, chuyển tập đó thành
regression và tạo phiên bản khác; không giữ nhãn blind test cho tập đã lộ.

Schema chỉ có 12 metric đã thu. `ifInErrors`/`ifOutErrors` là lỗi IF-MIB chung,
không chứng minh CRC; error/discard đang bằng 0 và không đo trực tiếp mất gói
end-to-end. `ifHighSpeed` là tốc độ danh định, không phải giới hạn shaping.
CPU/storage phản ánh agent có thể dùng chung host; storage chưa có hệ số quy
đổi byte. Kết quả phản ánh snapshot lịch sử, không phải mạng đang chạy hiện tại.
Các giới hạn này được giữ trong compiler, guard và cảnh báo của câu trả lời.
