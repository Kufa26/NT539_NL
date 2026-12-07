# Báo cáo cải tiến nhận diện ngôn ngữ v4 trên Windows

Trên cùng 20 câu có thể trả lời trong challenge sau khóa v3, kết quả tăng từ
**9/20 lên 20/20 EX + đúng đơn vị**; bốn câu cần làm rõ vẫn được xử lý đúng.
V4 đã được điều chỉnh sau khi xem lỗi challenge, nên đây là **regression đã
thích nghi**, không phải một lần đánh giá độc lập mới. Toàn bộ corpus của vòng
này là tài liệu phát triển hoặc regression đã lộ; chưa thể kết luận khả năng
khái quát hay đạt mục tiêu EX ≥80% của proposal trên một bộ kiểm thử độc lập.

Kết quả chính đo bộ phân tích ý định và compiler PromQL theo quy tắc ở chế độ
`semantic`, với **0 lần gọi model**. Không diễn giải điểm này thành thành công
của LLM sinh PromQL. Capture gốc, mã và số đo v1/v2/v3, cùng kết quả challenge
v3 còn sai đều được giữ nguyên.

## 1. Những lỗi được sửa

- Giữ đúng độ lớn khi câu tiếng Anh dùng `megabits`, `gigabits`, `kilobits` và
  đơn vị số nhiều; nhận diện `discarded packets` là discard counter.
- Hiểu counter gốc khi người hỏi loại trừ cách tính rate; vẫn yêu cầu làm rõ
  nếu câu đồng thời yêu cầu raw counter và rate hoặc có phủ định khác chưa hỗ trợ.
- Phân biệt enum được yêu cầu với chú giải `1=up, 2=down, 3=testing`; chú giải
  không tự biến thành điều kiện lọc hoặc thay trạng thái người hỏi chọn.
- Nhận diện số viết bằng chữ khi xếp hạng như `top two`, giữ nhóm `mỗi thiết bị`,
  `theo từng device`, và điều kiện `more than zero`.
- Hiểu storage fraction trên thang 0–1; giữ tỷ lệ và phần trăm đúng đơn vị.
- Thêm slot Boolean có kiểu `nonzero_groups` cho câu đếm chỉ giữ nhóm có ít nhất
  một phần tử. Compiler giữ giá trị count và lọc `> 0`, không biến chúng thành
  Boolean. Slot chỉ được dùng với phép count.
- Bảo toàn phạm vi và điều kiện sau yêu cầu loại nhóm 0; không bỏ phần còn lại
  của câu để nhận được một query dễ thực thi hơn.

Ví dụ pf17 yêu cầu đếm interface có `ifOperStatus != 1` theo device và chỉ trả
device có ít nhất một cổng như vậy. Gold giữ nguyên `count by (device)
(ifOperStatus{job="nl_lab"} != 1)`. Compiler dùng phép tổng Boolean rồi lọc nhóm
`> 0`; tại snapshot này cả hai trả đúng `device=R3`, giá trị `1`. Hành vi mặc định
của các câu đếm cần giữ nhóm 0 được bảo toàn qua slot riêng.

## 2. Kết quả sáu run sau khi khóa mã

EX so sánh nhãn/giá trị thực thi với gold trên cùng thời điểm; EX + đơn vị yêu
cầu thêm đơn vị chính xác. Các bộ có annotation slot còn được chấm ngữ nghĩa
riêng. Mỗi thư mục lưu prediction, summary, manifest và báo cáo máy sinh.

| Bộ đã dùng phát triển/regression | Tổng | Đúng EX + đơn vị | Tập slot đúng trên câu trả lời | Làm rõ đúng | EX + đơn vị khác rỗng/khác toàn 0 |
|---|---:|---:|---:|---:|---:|
| [Development gốc](development/summary.json) | 20 | 20/20 | Không gán riêng | 0/0 | 16/16 |
| [Paraphrase và guard](paraphrases/summary.json) | 60 | 40/40 | 40/40 | 20/20 | 32/32 |
| [CPU/storage và guard](resources/summary.json) | 16 | 12/12 | 12/12 | 4/4 | 10/10 |
| [Phép toán và guard](targeted/summary.json) | 30 | 26/26 | 26/26 | 4/4 | 19/19 |
| [Regression 80 câu đã lộ](regression/summary.json) | 80 | 80/80 | Không gán riêng | 0/0 | 62/62 |
| [Challenge v3 nay thành regression](postfreeze_regression/summary.json) | 24 | 20/20 | 20/20 | 4/4 | 14/14 |

Tổng **230 quyết định**, gồm **198 câu có thể trả lời** và **32 câu cần làm rõ**.
198/198 câu đúng EX + đơn vị, 32/32 quyết định làm rõ đúng, 153/153 câu khác
rỗng/khác toàn 0 đúng EX + đơn vị. Đây là tổng dòng đánh giá; các bộ có câu diễn
đạt lại và chung họ phép toán nên không phải 230 mẫu độc lập.

Annotation slot tổng thể đạt **98/102 tập slot**. Tách riêng, **98/98 tập slot
của câu trả lời đúng**, còn **0/4 tập slot đầy đủ của guard** khớp hoàn toàn:
pf21–pf24 bị dừng sớm vì CRC ngoài schema, thiếu chiều, thiếu cửa sổ hoặc thiết
bị chưa quan sát. Các prediction vẫn giữ trong JSONL, gồm chi tiết slot chưa
điền. Cả bốn trả đúng trạng thái làm rõ và không tạo query. Không giấu điểm
98/102 hoặc báo thành 102/102 chỉ vì hành vi từ chối đúng.

Riêng regression 80 câu đạt 16/16 ở mỗi mức L1–L5. Còn 18 câu empty/all-zero
trong bộ đó vẫn được báo riêng, vì EX trùng trên snapshot không chứng minh query
tương đương ngữ nghĩa. Tất cả sáu run có `errors=[]`, `model_calls=0` và
`official=false`.

Median latency đo lần lượt theo thứ tự bảng là 16,04 ms; 3,57 ms; 13,87 ms;
16,04 ms; 16,65 ms; 15,10 ms. Đây là mô tả một phiên đo local, không phải so
sánh hiệu năng ổn định giữa các bộ hay với LLM.

## 3. Bằng chứng lỗi v3 được giữ nguyên

[Challenge sau khóa v3](../v3/postfreeze_challenge/summary.json) có 24 câu được
soạn sau khi khóa mã v3: 20 câu có gold và bốn guard. V3 chỉ đạt 10/20 EX,
9/20 EX + đơn vị, 7/14 EX + đơn vị ở nhóm khác rỗng/khác toàn 0, cùng 4/4 guard.
Điểm này cho thấy 80/80 trên regression trước đó chưa phản ánh khả năng xử lý
diễn đạt rộng hơn. Challenge do công cụ soạn và mới qua kiểm tra kỹ thuật;
không có gold do hai người đánh giá độc lập.

Sau khi phân tích những lỗi đó, v4 đo lại đúng corpus, đúng gold, đúng capture,
đạt 20/20 EX và EX + đơn vị, 14/14 nhóm khác rỗng/khác toàn 0, cùng 4/4 guard.
Không đổi câu hỏi/gold để đạt điểm. Input SHA256 của challenge ở hai run đều là
`cb7e9ef03f8badc11b842d8579261aa0a251f0922e7181d8e761a70baac4cc61`.
Số v3 được giữ để thấy giới hạn ban đầu; số v4 thể hiện sửa lỗi đã biết, chưa
cung cấp một ước lượng độc lập mới.

## 4. Kiểm chứng và tái lập trên Windows

Trước khi khóa, **77/77 test v4** qua: 60 test kế thừa được chuyển phiên bản và
17 test bổ sung cho ngữ pháp/typed slot, gồm các tình huống đối nghịch cụ thể
được phát hiện trong review. Bộ launcher Windows có **12/12 test** qua. Đây là
kiểm tra kỹ thuật; không thay cho kiểm thử hiểu ngôn ngữ trên câu chưa thấy.

Mọi run dùng cùng [code lock v4](../../../data/experiment.v4.lock.json):

`7b53279a5ae7f3b717b50c71ce9d4835095fbbbb25d81eb6eb42aea94bdc6b01`.

Lock bao gồm mã v1, evaluation, v2, v3, v4 và evaluator liên quan; các lock cũ
không bị ghi đè. Manifest từng run lưu hash input, predictions, summary, schema,
code lock, capture và phiên bản môi trường.

Capture `datasetfnl` có 41/41 hash file được preflight xác minh; thời điểm cố
định là `1796617999.0658598` (07/12/2026 11:33:19 +07). Schema ngữ nghĩa SHA256:
`8684a688d10e542ea9e0d921f595dcf8fac0f0fb17b460ed150fc8938a24eb3e`.
Prometheus 3.5.0 native Windows truy vấn bản sao snapshot với scraping tắt;
preflight xác minh 90 series interface tham chiếu và tối thiểu 720 mẫu trong giờ
cuối cho mỗi series của 12 metric chính. Không cần thu dataset lại để dùng v4.

Luồng replay, parser/compiler, model tùy chọn, CLI/UI và đánh giá đều chạy trên
Windows. Lệnh dùng PowerShell ở [NEXT_STAGE.md](../../../docs/NEXT_STAGE.md),
phạm vi câu hỏi ở [README v4](../../../nl2promql_v4/README.md). Công cụ thu dữ
liệu chỉ phục vụ tạo/lấy dataset trong [nl_lab](../../../nl_lab/README.md).

[Kiểm byte khi qua Git](git_portability.json) đối chiếu bộ lọc Git với byte gốc
của mã đã khóa, lock, câu hỏi và bằng chứng công bố. `.gitattributes` giữ nguyên
xuống dòng của lock và JSON báo cáo để checksum còn đúng sau push/clone; không
đổi nội dung hoặc số đo của các bản lịch sử. Dataset vẫn được chép riêng ngoài Git.

## 5. Giới hạn và kế hoạch tiếp theo

Tất cả corpus hiện tại đã được dùng để điều chỉnh hoặc kiểm tra regression.
Gold chưa được hai thành viên review độc lập. Bước đánh giá tiếp theo là giữ
nguyên lock v4, tạo tập câu/gold mới chưa dùng sửa parser, review theo quy trình
trước khi mở kết quả, rồi đo một lần. Nếu tiếp tục dùng lỗi mới để sửa hệ thống,
chuyển tập đã mở thành regression và tạo phiên bản khác; không gọi nó là holdout.

Mặc định semantic không dùng LLM. Hybrid tùy chọn chỉ hỗ trợ phân loại family
với bằng chứng trích câu gốc, không tự cung cấp query, selector, đơn vị hay
threshold. Các probe model phát triển v3 không được cộng vào điểm v4.

Schema vẫn chỉ gồm 12 metric đã thu. Error/discard IF-MIB chung không đo riêng
CRC hoặc mất gói end-to-end; counter lỗi đang bằng 0. Tốc độ danh định không
phải shaping; CPU/storage có thể phản ánh Linux host chung của agent; storage
chưa có hệ số đổi byte. Mọi kết quả là dữ liệu snapshot lịch sử. Các giới hạn
được duy trì trong guard, compiler và cảnh báo câu trả lời.
