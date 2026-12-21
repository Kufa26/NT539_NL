# Chạy ứng dụng trên Windows với dataset đã có

Toàn bộ replay, nhận diện ngôn ngữ, model, UI và đánh giá chạy trên Windows. Dataset đã được thu xong; không chạy lại lab để bắt đầu ứng dụng. Dùng PowerShell tại `E:\2026-2027\AI_NatureLanguage`, Python 3.10 trở lên và trình duyệt.

## Khởi động nhanh

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
python --version
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 prepare
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
```

`prepare` kiểm tra capture `nl_lab/runtime/datasetfnl/` và chuẩn bị Prometheus 3.5.0 native Windows, kiểm SHA-256 bản tải chính thức nếu cần tải mới. `start` dùng bản sao snapshot, kiểm scraping tắt và dữ liệu tham chiếu, rồi phục vụ UI phiên bản hiện tại tại **http://127.0.0.1:8765/**; replay ở **http://127.0.0.1:9091**. Capture gốc không bị dùng làm thư mục ghi TSDB.

Mặc định dùng nhánh `semantic`, không khởi động Ollama và không cần model. Launcher không tự tải model. Nếu muốn cho phép `hybrid`, dùng model `qwen2.5:3b-instruct-q4_k_m` đã có trong Ollama:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -WithModel
```

Khi đổi `-WithModel`/mặc định hoặc các cổng/capture của UI đã chạy, gọi `stop`
trước `start`; launcher kiểm cấu hình và từ chối dùng lại process có cấu hình khác.
Phiên bàn giao đang bật model tùy chọn, nhưng mode mặc định của UI vẫn semantic.

Mọi binary/cache/temp/log do launcher tạo nằm trên ổ E dưới `nl_lab/runtime/`. Không cần Docker, WSL hoặc máy thu metric để hỏi capture đã có. Nếu cổng đang do ứng dụng khác giữ, xem `status`; launcher không tự dừng process không thuộc quyền quản lý của nó.

## Quản lý dịch vụ và cấu hình

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 status
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
```

`stop` chỉ dừng các process do launcher quản lý; dịch vụ có sẵn được dùng lại sẽ không tự bị dừng. Có thể đổi capture, cổng hoặc executable Ollama:

```powershell
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -CaptureDir nl_lab/runtime/datasetfnl -Port 8765 -ReplayPort 9091 -WithModel -Model qwen2.5:3b-instruct-q4_k_m -OllamaExe E:\Tool\Ollama\ollama.exe
```

Các action tương đương nếu muốn gọi Python trực tiếp:

```powershell
python -B -X utf8 tools/windows_lab.py prepare
python -B -X utf8 tools/windows_lab.py start
python -B -X utf8 tools/windows_lab.py status
```

## Ollama và dung lượng ổ E

Nếu model hiện có trên ổ E, giữ nguyên kho đó. Kiểm tra trước khi tải:

```powershell
Get-Command ollama -ErrorAction SilentlyContinue
Get-Item Env:OLLAMA_MODELS -ErrorAction SilentlyContinue
ollama list
```

Chỉ khi chưa có model, đặt kho trên E **trước khi khởi động server Ollama**. Biến môi trường ở shell mới không thay đổi server đã chạy; đóng server cũ rồi chạy lại từ shell có cấu hình:

```powershell
$env:OLLAMA_MODELS = 'E:\2026-2027\AI_NatureLanguage\nl_lab\runtime\models'
$env:TEMP = 'E:\2026-2027\AI_NatureLanguage\nl_lab\runtime\temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force -Path $env:OLLAMA_MODELS, $env:TEMP | Out-Null
ollama serve
```

Sau đó dùng PowerShell khác với cùng `OLLAMA_MODELS` để `ollama pull qwen2.5:3b-instruct-q4_k_m` nếu thực sự cần. Không tải thêm model lớn để chạy nhánh luật. Phiên bản v1 đã đo dùng Ollama 0.40.16; server version là một phần khóa thí nghiệm, không được resume kết quả cũ bằng môi trường khác rồi coi là cùng lượt.

## Thử câu hỏi và hiểu kết quả

Nhập câu hỏi có phạm vi rõ, ví dụ:

- `Trạng thái vận hành của eth1 trên R3 là gì?`
- `Tốc độ gửi của eth1 trên R4 trong 5 phút qua, tính Mbps?`
- `Những interface nào trong lab không ở trạng thái up?`

UI hiển thị ý định được nhận diện, PromQL, đơn vị và kết quả từ snapshot. Thời điểm mặc định là **07/12/2026 11:33:19 +07**, không phải trạng thái mạng hiện tại. `success` nghĩa là query thực thi được; chỉ so với ý định/gold mới biết đúng ngữ nghĩa. Empty là kết quả hợp lệ, không được bỏ điều kiện để ép có dữ liệu. Những khái niệm chưa đo như độ trễ hoặc CRC phải được báo giới hạn, không đổi sang metric khác.

Thử CLI không gọi model:

```powershell
python -B -X utf8 -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Thêm `--no-execute` chỉ sinh query, không tạo số liệu. Chế độ `hybrid` chỉ dùng model để phân loại family metric và trích đoạn bằng chứng khi chưa nhận diện được cách diễn đạt. Model không sinh PromQL, selector hoặc đơn vị. Parser xác định các slot thực thi từ câu gốc, compiler tạo query và validator kiểm schema. Thiếu chiều/cửa sổ, metric ngoài schema hoặc câu mơ hồ không được model tự đoán. Phạm vi hỗ trợ và ví dụ: [nl2promql_v4/README.md](../nl2promql_v4/README.md).

## Kiểm tra lại thí nghiệm v1, không gọi model

Sau khi replay đã chạy:

```powershell
python -B -X utf8 tools/check_question_set.py
python -B -X utf8 tools/rescore_benchmark.py reports/datasetfnl/test --capture-dir nl_lab/runtime/datasetfnl --output nl_lab/runtime/rescore_test.json
```

Lệnh rescore kiểm checksum bundle/capture/time và thực thi lại gold/prediction đã lưu, không gọi LLM và không thay điểm đã công bố. Không ghi đè bundle cũ. Mã v1 và khóa cũ được giữ nguyên để truy nguyên; v2 trung gian cùng kết quả 26/80 regression cũng được giữ riêng. Cải tiến hiện tại nằm trong `nl2promql_v4/` và phát triển sau khi đã phân tích regression.

## Đánh giá cải tiến và bàn giao

Theo dõi [Proces.md](../Proces.md) cho tiến trình phiên bản, lệnh đánh giá và kết quả thực đo. Bộ test 80 câu v1 và challenge sau khóa v3 đã được xem nên chỉ được dùng làm regression ở v4. Cần câu hỏi paraphrase/đối kháng, kiểm tra cấu trúc ý định và đơn vị cùng EX; EX trùng trên một snapshot có nhiều số 0/empty không đủ chứng minh hiểu đúng. Muốn kết luận chất lượng độc lập, hai thành viên phải duyệt gold và tạo một held-out mới trước khi mở kết quả.

V3 đã chạy đủ năm bộ: 178/178 câu trả lời đúng EX và đơn vị, 28/28 guard làm rõ,
78/78 tập slot và 139/139 câu khác rỗng/khác toàn 0 đúng. Regression là 80/80 sau
khi thích nghi với bộ đã lộ; không gọi đây là blind test hoặc cải thiện LLM.
Bằng chứng cuối: [báo cáo v3](../reports/datasetfnl/v3/REPORT.md),
[verification](../reports/datasetfnl/v3/verification.json). Có 217 kiểm thử offline
và 66 kiểm tra HTTP thật đạt; không cần thu dataset hay tải model mới.

Sau khi khóa, v3 chỉ đạt 9/20 EX + đơn vị trên challenge mới do agent khác soạn,
cùng 4/4 guard đúng. V4 đã sửa các quy tắc ngôn ngữ tổng quát ở phiên bản riêng;
giữ nguyên mọi lỗi v3. Không dùng điểm 80/80 thích nghi để khẳng định hiểu câu mới.

V4 cuối có 198/198 câu đúng EX và đơn vị, 32/32 guard, 153/153 câu khác rỗng/khác
toàn 0; sáu bộ đều đã dùng phát triển. Có 98/98 slot câu trả lời đúng; tính cả
guard dừng sớm là 98/102 tập metadata. Regression 80/80 và challenge cũ 20/20 là
điểm sau thích nghi. 294 test offline và 90 ca HTTP thật đạt. Xem
[báo cáo v4](../reports/datasetfnl/v4/REPORT.md); ứng dụng hiện tại là v4.
Cold start v4 trên bản sao mới ở E đã đạt, không model và không tải thêm;
kiểm tra cuối nằm trong [verification v4](../reports/datasetfnl/v4/verification.json)
và [cold start v4](../reports/datasetfnl/v4/windows_cold_start.json).

Capture không có trong Git. Khi đổi máy Windows, chép nguyên `nl_lab/runtime/datasetfnl/`; giữ `datasetfnl.run/` ở kho lưu ban đầu để giữ log nguồn. Không cần chép binary/cache/replay copy. Báo cáo v1 đã được tổng hợp trong [Proces.md](../Proces.md) và bằng chứng máy đọc được vẫn ở `reports/datasetfnl/test/`; demo ở [DEMO.md](DEMO.md), slide ở [SLIDES.md](SLIDES.md).
