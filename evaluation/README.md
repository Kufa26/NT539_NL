# Bộ chấm PromQL

Bộ chấm chạy gold query và query hệ thống tại cùng thời điểm Unix `eval_time` trên Prometheus replay của một capture. Nó hỗ trợ kết quả `vector`, `scalar` và `string`; so sánh vector không phụ thuộc thứ tự, bỏ `__name__` khi so nhãn, nhưng vẫn yêu cầu mọi nhãn khác khớp. Kết quả vector rỗng được chấm bình thường. Số được coi là khớp khi sai số không vượt quá `max(epsilon_abs, 1% * abs(gold))`; NaN chỉ khớp NaN và vô cực phải cùng dấu.

Tạo file JSONL sau khi có câu hỏi gold và đầu ra generator. `epsilon_abs` phải được chốt theo đơn vị trước khi chạy đánh giá chính thức:

```json
{"id":"L1_01","level":"L1","question":"...","unit":"enum","epsilon_abs":0,"gold_query":"ifOperStatus{job=\"nl_lab\",device=\"R3\",ifName=\"eth1\"}","predicted_query":"ifOperStatus{job=\"nl_lab\",device=\"R3\",ifName=\"eth1\"}"}
```

Mỗi dòng là một câu hỏi; `id`, `level`, `gold_query` và `predicted_query` là bắt buộc. `epsilon_abs` trên từng câu là dung sai tuyệt đối của đơn vị đó. CLI có giá trị dự phòng tiện cho development, nhưng không nên dùng một dung sai chung cho báo cáo chính thức nếu các đơn vị khác nhau.

Khôi phục capture bằng `python3 nl_lab/labctl.py replay --capture-dir nl_lab/runtime/<capture_id>`, lấy `eval_time` từ `nl_lab/runtime/<capture_id>/manifest.json`, rồi chạy:

```bash
python3 -B -m evaluation.run \
  --input nl_lab/runtime/evaluation-cases.jsonl \
  --output-dir nl_lab/runtime/evaluation/run_01 \
  --prometheus-url http://127.0.0.1:9091 \
  --eval-time 1790000000
```

Thư mục output phải chưa tồn tại để tránh ghi đè. Kết quả gồm `details.jsonl` theo từng câu và `summary.json` với EX tổng, theo L1–L5, cùng lỗi thực thi. Mẫu số EX gồm toàn bộ câu đầu vào; query bị lỗi được tính là sai và được báo riêng. Lệnh dùng thư viện chuẩn Python, không cần pip.

Chạy unit test không cần lab hay dữ liệu:

```bash
python3 -B -m unittest discover -s evaluation/tests -v
```

Đây là bộ chấm cho instant query. Chưa hỗ trợ `query_range`, ma trận lịch sử hoặc histogram native; dataset chính cần chạy trên snapshot replay và ghi `eval_time` cố định.

`nl2promql evaluate` là runner tích hợp cho toàn bộ pipeline: mặc định chạy đủ B1/B2/B3/B4a/B4b/Full, ghi ứng viên đầu/cuối, EX, rescue/corruption, lỗi và độ trễ. Runner tích hợp dùng `eval_time` của từng câu nếu có, nếu không dùng mặc định của capture; gold và prediction của cùng một câu luôn dùng cùng thời điểm ở mọi cấu hình. Khi chọn thời điểm đầu run, cần tự xác minh đủ lịch sử cho cửa sổ của câu đó. Runner `evaluation.run` bên trên dùng một `--eval-time` chung cho toàn bộ input. Dùng hướng dẫn trong [nl2promql/README.md](../nl2promql/README.md) sau khi capture đã được review.
