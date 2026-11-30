# Câu hỏi và gold query

`development.jsonl` là bản chuyển đổi từ 20 câu khởi đầu trong catalog. Mỗi dòng đã có format mà evaluator đọc được, nhưng `review_status=development_candidates_not_reviewed_gold`, `eval_time=null`, `schema_version=null` và `scenario=to_be_confirmed` có chủ ý. Không dùng file này để báo cáo kết quả chính thức.

Sau capture Linux, hai người cần chạy từng gold query tại `manifest.eval_time`, sửa query/đơn vị/ngữ nghĩa khi cần, ghi scenario thực tế và đổi `review_status` thành trạng thái đã đối chiếu. Chỉ khi 20 câu development ổn định mới khóa `test.jsonl` gồm 80 câu độc lập. Không tạo test bằng cách sao chép tên router; cần tách cách diễn đạt và loại ngữ nghĩa để đo khả năng khái quát.

Một dòng tối thiểu cho evaluator:

```json
{"id":"L1_01","level":"L1","split":"development","question":"...","gold_query":"...","expected_unit":"enum","expected_behavior":"current_value","scenario":"normal","eval_time":1790000000,"schema_version":"capture-schema","review_status":"reviewed_gold","epsilon_abs":0}
```

`epsilon_abs` là dung sai tuyệt đối theo đơn vị, phải chốt trước lần chạy đánh giá. Gold query vẫn được thực thi trên Prometheus với thời điểm cố định của capture; việc ghi query vào JSONL không thay cho kiểm tra cú pháp và ý nghĩa.
