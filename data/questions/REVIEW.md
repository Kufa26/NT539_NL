# Đối chiếu độc lập gold

Trạng thái hiện tại: **chưa có chữ ký đối chiếu của hai thành viên**.

Hai phiếu trống đã chuẩn bị tại
[`reports/datasetfnl/review_templates/`](../../reports/datasetfnl/review_templates/).
Mỗi phiếu có 100 câu, không chứa gold hoặc dự đoán model. Mỗi thành viên dùng một
bản sao riêng, tự điền tên, query, unit và ghi chú. `question_sha256` là
`nl2promql.common.fingerprint(question)` để truy nguyên đúng nội dung câu hỏi.
Giữ phiếu trống gốc; lưu bản đang điền vào runtime hoặc thư mục review riêng.

Tạo bộ phiếu mới khi cần bằng `python -B -X utf8 tools/prepare_gold_review.py --output-dir
nl_lab/runtime/review_01`. Công cụ chỉ xuất phiếu, không ghi nhận đã đối chiếu.

Mỗi thành viên đọc độc lập cả 100 câu, viết query trước khi xem gold và so kết quả trên
replay tại t_eval cố định. Kiểm tra: đối tượng/phạm vi, chiều lưu lượng, cửa sổ, bộ lọc,
counter/gauge, nhãn kết quả, hệ số 8/100/1000000 và đơn vị. Đối chiếu lý do empty/zero.

Đặc biệt: admin khác oper; error không phải CRC; loss netem không phải discard;
ifHighSpeed là 10000 Mbps danh định; tài nguyên agent có thể là host dùng chung;
storage raw không được gọi là byte. `changes` là số lần đổi mã quan sát được;
`resets` là bộ đếm reset, không phải số sự cố link. Ties trong topk/bottomk phụ thuộc
Prometheus đã cố định phiên bản.

Lưu mỗi lượt đối chiếu ngoài capture dưới dạng JSONL, ví dụ:

```json
{"id":"L1_01","reviewer":"Tên thành viên","question_sha256":"...","independent_query":"...","decision":"approved","notes":"Đã đối chiếu nhãn, đơn vị và câu trả lời"}
```

Chỉ sau khi cả hai người thống nhất mới cập nhật `review_status=reviewed_gold` và
`human_reviewers` bằng hai tên khác nhau trong câu hỏi. Nếu sửa nội dung test sau khi
đã xem kết quả model, phải ghi phiên bản mới và công bố việc đó; không gọi đó là cùng
một lần đánh giá test độc lập. Cập nhật hash khóa tương ứng và giữ bản khóa cũ trong
lịch sử Git. Kết quả hiện tại không được tự đổi thành kết quả đã đối chiếu.
