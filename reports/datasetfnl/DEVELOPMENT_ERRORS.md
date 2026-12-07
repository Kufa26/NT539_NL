# Phân tích một số lỗi development

Nguồn: `development/results.jsonl`, mode Full, 20 câu. Đây là ghi chú kỹ thuật của
trợ lý dựa trên query/log, không phải chữ ký đối chiếu gold của thành viên dự án.
Không dùng các lỗi test để chỉnh pipeline của lượt thực nghiệm đã khóa.

| ID development | Bằng chứng trong query sinh ra | Lỗi và hệ quả |
| --- | --- | --- |
| L1_02 | Bỏ `device="R1"`; tự thêm `sum by(device,ifName)` | Sai phạm vi; trả cả thiết bị khác và thay đổi tập nhãn |
| L1_04 | Ban đầu `rate(hrProcessorLoad...)`, cuối chuyển sang lưu lượng interface | Nhầm gauge/counter, sai cú pháp tổng hợp và trôi sang metric khác sau repair |
| L2_02 | So sánh `ifOperStatus != '1'` | Chuỗi dùng trong phép so sánh số; Prometheus báo parse/type error; single quote trong label matcher tự nó vẫn hợp lệ |
| L3_01 | Chia thêm 1000 và lấy `avg by(device)` dù hỏi bit/s của một cổng | Sai hệ số và nhãn; query thực thi thành công nhưng EX sai |
| L3_03 | Dùng rate thay increase, bỏ lọc R3 | Kết quả vẫn empty giống gold vì mọi counter lỗi đều 0; EX đúng ở snapshot này không chứng minh ngữ nghĩa đúng |
| L4_01 | Bỏ `sum by(device)` | Trả tốc độ từng interface thay vì tổng theo router |
| L4_02 | Sau sửa, dùng so sánh với max thay `topk(3, ...)` | Hết lỗi cú pháp nhưng vẫn sai ý định xếp hạng |
| L5_01 | Chia cho `ifHighSpeed[5m]` | Range vector dùng trong phép toán instant; thiếu hệ số Mbps → bit/s |
| L5_03 | Trả hiệu gửi-trừ-nhận thay vì lọc router có gửi lớn hơn nhận | Sai toán tử, đơn vị và tập kết quả |

Full đạt 5/20 theo EX nhưng chỉ 4/20 vừa EX đúng vừa khai báo đúng unit. Repair
không cứu được câu nào trong lượt development cuối; một truy vấn được sửa đến
trạng thái thực thi thành công vẫn có thể sai ngữ nghĩa. Chất lượng model 3B hiện
tại chưa đạt mục tiêu nghiên cứu.

Trong 13 câu Full có status `success`, 8 câu vẫn sai EX. Các dấu hiệu cấu trúc của
những câu EX sai được xuất ở `development_error_signals.json`: khác metric,
selector, cửa sổ, hàm, tổng hợp, nhóm nhãn hoặc unit. Chúng có thể chồng lấp và
không chứng minh nguyên nhân lỗi; PromQL tương đương có thể khác cấu trúc. Cần
người đọc đối chiếu ngữ nghĩa trước khi gắn nhãn lỗi cuối cùng.

Các hướng cho thí nghiệm phiên bản mới: cải thiện biểu diễn ý định/phạm vi/đơn vị,
đánh giá model mạnh hơn trên development và bổ sung kiểm tra ngữ nghĩa có cơ sở.
Mọi thay đổi phải tạo khóa/kết quả mới; không sửa điểm của lượt đã công bố. Không
cần thu lại dataset chỉ để xử lý những lỗi sinh query đã quan sát này.
