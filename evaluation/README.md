# Bộ chấm PromQL

Bộ chấm này thuộc **thí nghiệm v1 đã khóa**, chạy trên Windows cùng Prometheus
native. Ứng dụng mới dùng `nl2promql_v4`; kế hoạch và phép đo v2 ở
[progress.md](../progress.md). Không dùng điểm cải tiến mới để ghi đè kết quả v1.

Bộ chấm chạy gold query và query hệ thống tại cùng thời điểm Unix `eval_time` trên Prometheus replay của một capture. Nó hỗ trợ kết quả `vector`, `scalar` và `string`; so sánh vector không phụ thuộc thứ tự, bỏ `__name__` khi so nhãn, nhưng vẫn yêu cầu mọi nhãn khác khớp. Kết quả vector rỗng được chấm bình thường. Số được coi là khớp khi sai số không vượt quá `max(epsilon_abs, 1% * abs(gold))`; NaN chỉ khớp NaN và vô cực phải cùng dấu.

Tạo file JSONL sau khi có câu hỏi gold và đầu ra generator. `epsilon_abs` phải được chốt theo đơn vị trước khi chạy đánh giá chính thức:

```json
{"id":"L1_01","level":"L1","question":"...","unit":"enum","epsilon_abs":0,"gold_query":"ifOperStatus{job=\"nl_lab\",device=\"R3\",ifName=\"eth1\"}","predicted_query":"ifOperStatus{job=\"nl_lab\",device=\"R3\",ifName=\"eth1\"}"}
```

Mỗi dòng là một câu hỏi; `id`, `level`, `gold_query` và `predicted_query` là bắt buộc. `epsilon_abs` trên từng câu là dung sai tuyệt đối của đơn vị đó. CLI có giá trị dự phòng tiện cho development, nhưng không nên dùng một dung sai chung cho báo cáo chính thức nếu các đơn vị khác nhau.

Khôi phục capture bằng `powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -CaptureDir nl_lab/runtime/datasetfnl`, lấy `eval_time` từ `nl_lab/runtime/datasetfnl/manifest.json`, rồi chạy:

```powershell
python -B -X utf8 -m evaluation.run `
  --input nl_lab/runtime/evaluation-cases.jsonl `
  --output-dir nl_lab/runtime/evaluation/run_01 `
  --prometheus-url http://127.0.0.1:9091 `
  --eval-time 1796617999.0658598
```

Thư mục output phải chưa tồn tại để tránh ghi đè. Kết quả gồm `details.jsonl` theo từng câu và `summary.json` với EX tổng, theo L1–L5, cùng lỗi thực thi. Mẫu số EX gồm toàn bộ câu đầu vào; query bị lỗi được tính là sai và được báo riêng. Lệnh dùng thư viện chuẩn Python, không cần pip.

Chạy unit test không cần lab hay dữ liệu:

```powershell
python -B -X utf8 -m unittest discover -s evaluation/tests -v
```

Đây là bộ chấm cho instant query. Chưa hỗ trợ `query_range`, ma trận lịch sử hoặc histogram native; dataset chính cần chạy trên snapshot replay và ghi `eval_time` cố định.

`nl2promql evaluate` chạy đủ B1/B2/B3/B4a/B4b/Full và bắt buộc mọi câu dùng cùng `eval_time` của lần chạy. CLI kiểm tra hash toàn bộ capture, inventory và dữ liệu tham chiếu trên replay không scraping trước khi chạy model. Hướng dẫn thực tế: [docs/NEXT_STAGE.md](../docs/NEXT_STAGE.md).

Mỗi câu được ghi ngay vào `<mode>.jsonl` và flush xuống đĩa. Dùng `--resume` với output cũ để tiếp tục; code/prompt/input/examples/model/options/schema/capture/time phải giữ nguyên, từng record có checksum. Runner không ghi lại dự đoán đã hoàn thành.

B3 và Full dùng chung ứng viên đầu. Full chỉ sửa theo lỗi validator/API hoặc JSON contract, tối đa ba lần. Một query thực thi được nhưng sai ngữ nghĩa vẫn có thể được trả về; không dùng gold để hướng dẫn sửa. Mỗi lần sửa ghi phản hồi, query, lỗi, prompt hash, token và thời gian. Latency logic của ứng viên dùng lại vẫn tính thời gian sinh gốc; số lần gọi vật lý được báo riêng.

Summary có EX đầu/cuối, EX theo L1–L5 và empty/nonempty, unit agreement, rescue/corruption, parse error đầu/cuối, số ứng viên chưa được API kiểm tra cú pháp, lỗi theo loại, mean/p95 latency và token. Schema rejection không tự được tính là parse error; thông báo heuristic về tên counter SNMP không có hậu tố `_total` được giữ trong log và không kích hoạt repair.

`--official` yêu cầu 80 test, 16 câu mỗi mức, `review_status=reviewed_gold`, hai tên trong `human_reviewers`, hash khớp bộ test khóa và replay preflight. Hiện chưa có đối chiếu người thật nên kết quả được ghi là tạm thời. Manifest lưu model/digest/options/server version, code commit/hash, prompt/schema/input/examples/capture hash và môi trường. EX có gold lỗi không được báo như một lần hợp lệ.
