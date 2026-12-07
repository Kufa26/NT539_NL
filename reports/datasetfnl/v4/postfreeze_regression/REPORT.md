# Kết quả v4

Loại đánh giá: **exposed_regression**. Gold mới được kiểm tra kỹ thuật; chưa có hai người duyệt độc lập.

- Câu hỏi: 24; đúng kết quả và đơn vị: 20/20.
- Execution accuracy: 20/20; trả lời không rỗng và không toàn 0: 14/14.
- Yêu cầu làm rõ đúng: 4/4; số lần gọi model: 0.
- Tập slot đúng: 20/20 trên câu trả lời; 0/4 trên guard. Guard vẫn được chấm hành vi làm rõ riêng khi parser dừng sớm.

| Mức | Đúng EX | Đúng EX và đơn vị | Tổng |
|---|---:|---:|---:|
| robustness | 20 | 20 | 20 |

Cùng dataset, thời điểm và dung sai của v1. Tất cả corpus trong vòng v4 đều là development/regression đã dùng để điều chỉnh, gồm cả challenge sau khóa v3 nay đã lộ; các kết quả v1/v2/v3 và challenge v3 gốc được giữ nguyên. Đây không phải đánh giá độc lập và không chứng minh khả năng khái quát hóa.
