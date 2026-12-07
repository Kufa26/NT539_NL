# Tiến trình phát triển

Cập nhật 07/12/2026. Linux chỉ phụ trách **tạo traffic và thu dataset** trong `nl_lab/`. Replay, xử lý ngôn ngữ, inference Ollama, UI và đánh giá dùng **Windows**. Capture `datasetfnl/` cùng log nguồn được giữ nguyên; không cần thu lại metric cho vòng cải tiến này.

## Mốc đã có trước vòng cải tiến

- Capture đạt 41/41 hash, 347.400 mẫu thô; schema chính 12 metric / 194 series, đủ lịch sử một giờ.
- V1 đã chạy 20 development và 80 test × 6 cấu hình, chấm lại 480/480 test không lệch, không gọi model.
- EX v1 Full 16/80 = 20%; B4b 19/80 = 23,75%. Có 42 query Full thực thi được nhưng sai EX: cần cải thiện hiểu ý định, không chỉ sửa cú pháp.
- Gold mới qua kiểm tra kỹ thuật; đối chiếu độc lập của hai thành viên chưa hoàn tất.

Bằng chứng v1 giữ nguyên trong [reports/datasetfnl](reports/datasetfnl/README.md). Không ghi đè mã/prompt/khóa hoặc điểm v1 để gán thành cải tiến mới.

## Kế hoạch tăng chất lượng truy vấn v2 → v3 → v4

| Bước | Thay đổi và lý do | Cách kiểm chứng |
| --- | --- | --- |
| 1. Windows làm môi trường ứng dụng | Launcher PowerShell quản lý Prometheus native, Ollama và UI; download/temp/log trên E | Kiểm capture, dịch vụ sẵn sàng, process do launcher quản lý, replay khớp dữ liệu tham chiếu |
| 2. Chuẩn hóa ngôn ngữ | Dấu/case, alias tiếng Việt/Anh, nhận/gửi/inbound/outbound, router/interface, thời gian viết số hoặc chữ | Paraphrase có dấu/không dấu, cách gọi cổng/thiết bị khác nhau |
| 3. Ý định có kiểu | Tách metric, selector, chiều, cửa sổ, rate/increase/raw, đơn vị, aggregate/group, predicate, rank | So cấu trúc ý định mong đợi; không chỉ bắt trùng từ khóa |
| 4. Biên dịch PromQL | Dùng compiler xác định từ ý định đã kiểm, giữ đúng counter/gauge và tổ hợp nhãn quan sát | Thực thi trên capture; đối chiếu query/đơn vị/gold và trường hợp empty |
| 5. Model hỗ trợ ngôn ngữ | Model chỉ phân loại family metric và trích evidence span khi cách gọi chưa rõ; parser xác định mọi slot, compiler tạo query | Lưu nguồn semantic/model, phản hồi, lý do từ chối và provenance; không nhận selector/đơn vị/PromQL từ model |
| 6. Chặn sai ngữ nghĩa | Không tự đoán CRC/loss/latency hay byte storage khi schema không có; yêu cầu rõ khi thiếu nghĩa | Câu mơ hồ, định danh không tồn tại, cửa sổ quá dài, metric không hỗ trợ |
| 7. Đo lại có truy nguyên | Development, regression bộ test v1 đã lộ, paraphrase/đối kháng; báo EX, đơn vị và cấu trúc | Giữ mọi lỗi trong mẫu số; không gọi regression là held-out độc lập |
| 8. Bàn giao | Hướng dẫn Windows, UI thử thật và kết quả thực đo | Chạy lại launcher/check, link report và câu lệnh cụ thể |

Không dùng bảng tra `question → gold`. Không nạp câu test làm ví dụ model. Bắt từ khóa chỉ là bước trích ý nghĩa; compiler phải giữ điều kiện, chiều, thời gian, đơn vị và cấp tổng hợp. Mục tiêu ≥80% cần bằng chứng đo, không phải lời bảo đảm.

## Trạng thái vòng triển khai hiện tại

| Hạng mục | Trạng thái |
| --- | --- |
| Chuyển hướng dẫn ứng dụng sang Windows | Đã cập nhật README/runbook/demo, tài liệu công cụ và hướng dẫn package; chỉ giữ lệnh thu/kiểm capture trong `nl_lab/` |
| Launcher PowerShell, temp/download ổ E | Hoàn tất: cold start v3 replay 19092/UI 18766, bản sao đủ 194 series × 720 mẫu, 12 kiểm thử launcher đạt; không tải mới |
| Package `nl2promql_v2/` riêng với v1 | Đã khóa và lưu kết quả trung gian; EX regression 26/80, chưa đủ chất lượng |
| Package `nl2promql_v3/` | Hoàn tất và khóa: grammar tổng quát, compiler, optional family fallback, CLI/UI; 60 test v3 đạt |
| Kiểm cách diễn đạt mới sau khóa v3 | 9/20 EX + đơn vị, 10/20 EX, 4/4 guard; giữ toàn bộ lỗi, không gộp với 206 ca phát triển |
| Package `nl2promql_v4/` | Hoàn tất và khóa; 77 test v4 đạt, giữ mã v1/v2/v3 đã khóa |
| Bộ regression/paraphrase và đo snapshot thật | Sáu bộ v4 hoàn tất: 230 quyết định gồm 198 trả lời và 32 guard đúng; tất cả bộ đã dùng phát triển |
| Gold người thật và held-out mới | Cần thành viên thực hiện; không tự ký duyệt |

## Kết quả trung gian v2 đã giữ lại

V2 đóng băng trong `data/experiment.v2.lock.json`, mã riêng
`nl2promql_v2/`; bằng chứng ở [reports/datasetfnl/v2](reports/datasetfnl/v2/).

| Bộ kiểm | EX và đơn vị | Slot ý định | Làm rõ đúng |
| --- | ---: | ---: | ---: |
| Development gốc | 20/20 | Không chấm slot riêng | — |
| Paraphrase từ development | 40/40 | 40/40 | 20/20 |
| Tài nguyên bổ sung | 12/12 | 12/12 | 4/4 |
| Regression 80 test v1 đã lộ | **26/80 = 32,5%** | Không chấm slot riêng | Không có ca cần làm rõ theo gold |

Regression v2 có 41 câu thực thi được, 39 câu bị yêu cầu làm rõ; 15/41 query
được thực thi vẫn sai EX. Điểm cao trên câu phát triển chưa chuyển thành phạm vi
hiểu rộng. Các bộ bổ sung do quá trình phát triển tạo, không phải gold người thật
duyệt hay held-out độc lập. Chưa đạt mục tiêu proposal.

Model family fallback được thử riêng trên 3 câu diễn đạt CPU: 2 câu đúng, 1 câu
cần làm rõ; không cộng vào điểm benchmark. Trace giữ ở
`reports/datasetfnl/v2/model_family_probes.json`. Thử contract nhiều slot trước
đó thất bại được giữ riêng, không bỏ để chỉ công bố lần thành công.

V3 đã mở rộng grammar tổng quát dựa trên giới hạn vừa quan sát. Vì đã xem bộ
regression, cải thiện v3 trên bộ đó là **kết quả phát triển sau khi lộ test**;
không tuyên bố đây là độ chính xác trên câu hỏi độc lập mới. Giữ nguyên khóa,
mã và bằng chứng v1/v2; không dùng bảng tra câu hỏi sang gold.

## Kết quả v3 đã hoàn tất

| Bộ kiểm | Đúng EX và đơn vị | Slot đúng | Làm rõ đúng |
| --- | ---: | ---: | ---: |
| Development gốc | 20/20 | Không gán riêng | — |
| Paraphrase phát triển | 40/40 | 40/40 | 20/20 |
| CPU/storage | 12/12 | 12/12 | 4/4 |
| Phép toán bổ sung | 26/26 | 26/26 | 4/4 |
| Regression đã lộ, đã thích nghi | **80/80** | Không gán riêng | — |

Tổng **206 quyết định**: 178 câu trả lời đều đúng EX và đơn vị, 28 guard đều yêu
cầu làm rõ đúng; 78/78 tập slot và 139/139 kết quả khác rỗng/khác toàn 0 khớp.
Năm bộ chính không gọi model. Các bộ có họ câu hỏi trùng và được dùng trong phát
triển; **không phải 206 mẫu độc lập**, không xác nhận mục tiêu proposal trên
held-out mới và không được diễn giải thành mức tăng chất lượng LLM sinh PromQL.

Đã kiểm **217 test offline**: 34 lab, 37 v1, 13 evaluator, 61 v2, 12 launcher,
60 v3; **66 ca HTTP thật** đạt (20 development, 16 resource, 30 targeted).
Cold start riêng v3 trên 19092/18766 dùng Prometheus native không model, không tải
mới; 41/41 hash capture giữ nguyên, 194 series chính có đủ 720 mẫu trong giờ cuối.
UI bàn giao tại **http://127.0.0.1:8765/** là v3, cho phép model tùy chọn và mặc
định semantic. Probe hybrid riêng 2/3 đúng, 1/3 làm rõ an toàn; không cộng benchmark.

Khóa v3: `data/experiment.v3.lock.json`, code SHA256
`9658c51419915a28d6d939d4a30370efb07840cbb034f76b56723865c7c130c3`.
Chi tiết và bằng chứng: [REPORT.md](reports/datasetfnl/v3/REPORT.md),
[verification.json](reports/datasetfnl/v3/verification.json),
[windows_cold_start.json](reports/datasetfnl/v3/windows_cold_start.json).

Phần còn lại cần người thật: duyệt gold độc lập, tạo held-out chưa dùng chỉnh
parser và ghi video. Không cần thu lại capture để thực hiện các việc này.

## Giới hạn phát hiện sau khi khóa v3 và bước v4

Một agent mới chỉ đọc schema, không đọc parser/corpus/kết quả, đã soạn bộ 20
câu trả lời được và 4 guard. Chạy một lần trên khóa v3 có **10/20 EX**, **9/20
EX và đơn vị**, **4/4 guard**, 10/24 tập slot đúng và 7/14 kết quả khác rỗng/khác
toàn 0 đúng. Bằng chứng nguyên vẹn:
[postfreeze_challenge/REPORT.md](reports/datasetfnl/v3/postfreeze_challenge/REPORT.md).
Đây là gold do máy soạn chưa có đối chiếu người thật, không phải kiểm thử độc lập
đã được proposal chứng nhận.

Điểm 80/80 trên regression thích nghi chưa đủ kết luận khả năng hiểu câu mới.
V4 đã sửa grammar tổng quát: số nhiều tiếng Anh, đơn vị, dạng discard,
top k bằng chữ, nhóm theo thiết bị, đếm khác 0, mã trạng thái và counter gốc.
Không sửa lại v3 hay bỏ những lỗi vừa tìm. Bộ challenge sau khi được xem đã là
regression cho v4; tỷ lệ v4 trên bộ đó sẽ không được gọi là kết quả blind mới.

## Kết quả v4 cuối cùng

| Bộ kiểm | Đúng EX và đơn vị | Làm rõ đúng |
| --- | ---: | ---: |
| Development gốc | 20/20 | — |
| Paraphrase phát triển | 40/40 | 20/20 |
| CPU/storage | 12/12 | 4/4 |
| Phép toán bổ sung | 26/26 | 4/4 |
| Regression test v1 đã thích nghi | 80/80 | — |
| Challenge v3 nay đã lộ, regression v4 | 20/20 | 4/4 |

Tổng **230 quyết định**, gồm **198 câu trả lời đúng EX + đơn vị** và **32 guard
làm rõ đúng**; 153/153 câu khác rỗng/khác toàn 0 khớp. 98/98 tập slot được gán
cho câu trả lời khớp. Nếu tính cả metadata ở guard bị chặn sớm thì 98/102 tập
slot khớp: bốn guard chưa phân tích tiếp slot khi đã từ chối hợp lệ, không phải
bốn query thực thi sai. Không che con số này hoặc gọi mọi tập slot là 100%.

77 test v4 đạt (60 kế thừa và 17 kiểm an toàn bổ sung). Toàn bộ phiên bản lưu
trữ có **294 test offline đạt**: 34 lab + 37 v1 + 13 evaluator + 61 v2 + 12
launcher + 60 v3 + 77 v4. **90 ca HTTP thật** đạt: 20 development, 16 resource,
30 targeted và 24 challenge đã lộ. Các run semantic có 0 model calls và không
có lỗi thực thi.

Khóa `data/experiment.v4.lock.json`, code SHA256:
`7b53279a5ae7f3b717b50c71ce9d4835095fbbbb25d81eb6eb42aea94bdc6b01`.
Báo cáo cuối: [reports/datasetfnl/v4/REPORT.md](reports/datasetfnl/v4/REPORT.md).
Đối chiếu cuối: [verification.json](reports/datasetfnl/v4/verification.json).
Cold start v4 độc lập đã đạt tại replay 19093/UI 18767: bản sao mới ở E,
194 series đủ 720 mẫu/giờ, 41 hash gốc giữ nguyên; mặc định không model,
không tải thêm. Chỉ dừng hai tiến trình thử sau khi kiểm; UI chính được giữ.
Chi tiết: [windows_cold_start.json](reports/datasetfnl/v4/windows_cold_start.json).
UI v4 đang tại **http://127.0.0.1:8765/**, cho phép model tùy chọn nhưng mặc định
semantic. Tài nguyên tải/temp/model mới tiếp tục ưu tiên E; không cần thu lại dataset.

Toàn bộ sáu bộ đã tham gia phát triển, gồm challenge từng đo một lần trên v3.
V4 đạt trên chúng là **regression đã thích nghi**, không phải blind test, không
xác nhận khái quát hoặc mục tiêu LLM proposal. Lỗi v3 9/20 EX + đơn vị vẫn giữ;
gold vẫn cần hai người review và held-out mới chưa dùng chỉnh parser.

## Cách chạy trên Windows

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

Mở **http://127.0.0.1:8765/**. Mặc định semantic không cần model; thêm `-WithModel` để bật Ollama hỗ trợ hybrid. Kiểm dịch vụ: thay `start` bằng `status` hoặc `check`. Hướng dẫn đầy đủ: [docs/NEXT_STAGE.md](docs/NEXT_STAGE.md).

Khi đổi giữa mặc định và `-WithModel`, dừng UI launcher quản lý bằng `stop` rồi
mới `start`; cấu hình khác không tự được áp dụng lên process đang chạy.

Thử CLI nhánh semantic:

```powershell
python -B -X utf8 -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Đánh giá cải tiến trên development; thư mục output phải mới:

```powershell
python -B -X utf8 tools/evaluate_v4.py --input data/questions/development.jsonl --output-dir nl_lab/runtime/v4/development_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic
```

Chạy regression trên bộ test cũ sau khi đã có khóa code tạo từ development:

```powershell
python -B -X utf8 tools/evaluate_v4.py --input data/questions/test.jsonl --output-dir nl_lab/runtime/v4/regression_01 --capture-dir nl_lab/runtime/datasetfnl --mode semantic --regression
```

Không sửa code sau khi khóa rồi dùng lại cùng file lock; tạo tên phiên bản mới khi đổi implementation. Không ghi đè output cũ. Sau khi chốt code/cấu hình, cần câu hỏi mới do người thật duyệt và giữ kín để đánh giá độc lập. Bộ paraphrase sinh trong quá trình phát triển chỉ chứng minh hồi quy trong phạm vi đã thử.

## Kiểm tra khi đưa lên GitHub

Đã kiểm Git giữ nguyên byte cho các tệp code khóa, câu hỏi và bằng chứng công bố.
Các lock và JSON báo cáo phiên bản được cấu hình riêng trong `.gitattributes`
để không đổi xuống dòng CRLF/LF, tránh sai checksum khi push/clone. Không sửa
nội dung hoặc hash của lock lịch sử. Bằng chứng:
[git_portability.json](reports/datasetfnl/v4/git_portability.json).
Capture vẫn nằm ngoài Git; khi clone máy Windows khác cần chép riêng dataset.
