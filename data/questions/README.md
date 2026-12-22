# Câu hỏi và gold query

`development.jsonl` có 20 câu, `test.jsonl` có 80 câu: mỗi mức L1–L5 lần lượt 4 và 16 câu. Cả 100 gold đã chạy hai lần trên Prometheus 3.5.0 với snapshot `datasetfnl`, tại `eval_time=1796617999.0658598`; kết quả từng câu giống nhau giữa hai lần. Tham chiếu schema: [../SCHEMA.md](../SCHEMA.md).

`review_status=technically_reviewed_gold` nghĩa là đã kiểm tra kỹ thuật, không thay cho hai thành viên độc lập đối chiếu ngữ nghĩa. `human_reviewers=[]` đang để trống có chủ ý. Kết quả model hiện chỉ là thử nghiệm tạm thời. Mỗi người cần đọc câu hỏi, tự viết query, so câu trả lời/nhãn/đơn vị với gold, rồi ghi kết quả trong [REVIEW.md](REVIEW.md). Không ký thay người khác.

`lock.json` ghi hash bộ câu hỏi trước vòng phát triển model. Chỉ development được dùng làm few-shot; pipeline loại câu đang đo khỏi ví dụ. Test gồm thêm regex, tài nguyên, hàm theo thời gian, đếm/ranking và phối hợp metric; các primitive PromQL cơ bản vẫn có thể trùng giữa hai split, nên đây không phải thí nghiệm với toàn bộ template tách biệt. Không điều chỉnh prompt theo kết quả test trong cùng một phiên bản.

Dung sai tuyệt đối: trạng thái/đếm/lỗi/gói/Mbps danh định = 0; byte = 1; bit/s = 1; byte/s = 0.125; percent = 0.001 điểm phần trăm; ratio = 0.00001. Comparator còn áp dụng dung sai tương đối 1% theo proposal. Đơn vị `unknown` ở một số câu storage nghĩa là allocation unit chưa quy đổi, không phải byte.

Một dòng tối thiểu cho evaluator:

```json
{"id":"L1_01","level":"L1","split":"development","question":"...","gold_query":"...","expected_unit":"enum","expected_behavior":"current_value","scenario":"fixed_eval_final_backup","eval_time":1796617999.0658598,"schema_version":"capture-snmp-1.0","review_status":"technically_reviewed_gold","human_reviewers":[],"epsilon_abs":0}
```

`epsilon_abs` là dung sai tuyệt đối theo đơn vị, phải chốt trước lần chạy đánh giá. Gold query vẫn được thực thi trên Prometheus với thời điểm cố định của capture; việc ghi query vào JSONL không thay cho kiểm tra cú pháp và ý nghĩa.

Kiểm tra lại mà không thu dữ liệu:

```powershell
python -B -X utf8 tools/check_gold.py --capture-dir nl_lab/runtime/datasetfnl `
  --input data/questions/development.jsonl data/questions/test.jsonl `
  --output-dir nl_lab/runtime/gold_check_01
```

## Challenge fallback tiếng Việt v4

[`v4_hybrid_fallback_challenge.jsonl`](v4_hybrid_fallback_challenge.jsonl)
có 20 câu tiếng Việt: 16 câu trả lời được và bốn guard. Cả 16 câu trả lời được
đều khiến parser semantic hiện tại dừng ở `unsupported_phrasing`; tập này dùng
để đo phần hybrid fallback phân loại họ metric. Đây là challenge chẩn đoán đã
được mở, không phải test độc lập. Kết quả được ghi tại mục 16 trong
[Process.md](../../Process.md); prediction, summary và manifest giữ trong
`reports/datasetfnl/v4/hybrid_comparison_vi_20261222/` để truy nguyên từng run.
