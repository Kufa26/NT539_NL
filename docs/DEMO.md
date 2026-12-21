# Demo trên Windows với capture đã có

Demo dùng `datasetfnl` tại `1796617999.0658598` (07/12/2026 11:33:19 +07). Đây là truy vấn snapshot lịch sử. Không cần mở lab hoặc tạo traffic.

Từ PowerShell ở thư mục gốc dự án:

```powershell
Set-Location E:\2026-2027\AI_NatureLanguage
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 stop
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start
powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 check
```

Mở **http://127.0.0.1:8765/**. Mặc định nhánh `semantic` dùng parser/compiler, không cần LLM. `hybrid` cho phép model phân loại family metric và trích bằng chứng khi cách gọi chưa rõ; parser vẫn xác định mọi slot thực thi. Phải có Ollama và model sẵn, khởi động bằng `start -WithModel`. `-NoModel` là lựa chọn tường minh cho mặc định không model.

Đổi chế độ cấu hình của launcher cần `stop` trước `start`. Nếu giữ UI bàn giao
đang bật model, có thể mở trực tiếp và chọn semantic mà không gọi model.

## Trình tự trình bày

| Thời gian | Thao tác | Điều cần giải thích |
| --- | --- | --- |
| 0:00–1:00 | Chỉ capture/time/schema và mode trên UI | 12 metric quan sát thực tế, thời điểm cố định; dữ liệu gốc giữ nguyên |
| 1:00–2:00 | Hỏi `Trạng thái vận hành của eth1 trên R3 là gì?` | UI hiển thị định danh, ý định, query và đơn vị enum |
| 2:00–3:00 | Hỏi `Những interface nào trong lab không ở trạng thái up?` | Giữ điều kiện `!= 1`; tại t_eval có R3 eth2 down |
| 3:00–4:00 | Hỏi `eth1 trên R4 đã gửi thêm bao nhiêu byte trong 10 phút qua?` | Phân biệt lượng tăng counter với tốc độ, chiều gửi, cửa sổ và byte |
| 4:00–5:00 | Viết lại cùng ý bằng cách gọi khác; kiểm selector/query | Trình diễn khả năng hiểu biến thể, không dùng câu trả lời ghi sẵn |
| 5:00–6:00 | Hỏi độ trễ hoặc CRC riêng của interface | Schema chưa hỗ trợ phải trả giới hạn hoặc cần làm rõ |
| 6:00–8:00 | Mở progress/report v4 và báo cáo v1 | Nêu số đo thực, phân biệt regression với test độc lập và query chạy được với hiểu đúng |

Các câu lấy từ development hoặc dùng để minh họa, không phải bằng chứng về tổng độ chính xác. Giữ log cả khi query sai; không đổi kết quả ghi sẵn để gọi là live. V1 vẫn được lưu riêng; UI hiện tại là v4, không gán điểm v4 cho v1 hoặc ngược lại.

## Đối chiếu bằng CLI

```powershell
python -B -X utf8 -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode semantic --question 'Trạng thái vận hành của eth1 trên R3 là gì?'
```

Thêm `--no-execute` để chỉ xem ý định/query. Khi đó không có giá trị metric được bịa ra. Muốn chấm lại bằng chứng v1 không gọi LLM:

```powershell
python -B -X utf8 tools/rescore_benchmark.py reports/datasetfnl/test --capture-dir nl_lab/runtime/datasetfnl --output nl_lab/runtime/demo_rescore.json
```

`tools/check_ui.py` và `tools/exercise_repair.py` là công cụ kiểm v1; không dùng chúng làm chứng nhận giao diện hoặc compiler v4. Lệnh và số đo v4 nằm ở [Proces.md](../Proces.md) và bằng chứng versioned dưới `reports/datasetfnl/v4/`.

## Các ý cần nói rõ

Query thực thi được vẫn có thể nhầm metric, bỏ lọc, sai chiều, hàm, đơn vị hoặc cấp tổng hợp. Kết quả empty hợp lệ không được bỏ điều kiện để ép có dữ liệu. Counter lỗi/discard bằng 0 làm một số query sai tình cờ trùng EX, nên cần kiểm cả cấu trúc ý định.

`ifHighSpeed=10000` Mbps là danh định, khác giới hạn shaping. `ifInErrors` không đồng nghĩa CRC. CPU/storage là tài nguyên host chung mà agent báo, không phải phần cứng độc lập của từng router. Storage raw chưa đủ thông tin tự đổi byte.

Gold hiện chưa được hai người đối chiếu độc lập. Test v1 và challenge v3 đã được xem nên đo v4 trên các bộ đó là regression. Muốn kết luận khái quát cần held-out mới và review thật.

## Quay video và xử lý dịch vụ

Quay cửa sổ UI cùng report, nói rõ capture, mode, model nếu dùng, ngày và trạng thái gold. Video chưa được ghi sẵn. Dùng công cụ quay màn hình trên Windows theo nhu cầu.

Nếu UI/replay không kết nối, chạy `status` rồi `check`; xem log dưới `nl_lab/runtime/`. Nếu thiếu model, dùng semantic và nói rõ mode. Chi tiết quản lý dịch vụ, cổng và ổ E trong [NEXT_STAGE.md](NEXT_STAGE.md).
