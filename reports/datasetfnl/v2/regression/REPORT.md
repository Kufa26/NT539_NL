# Kết quả v2

Loại đánh giá: **exposed_test_regression**. Gold mới được kiểm tra kỹ thuật; chưa có hai người duyệt độc lập.

- Câu hỏi: 80; đúng kết quả và đơn vị: 26/80.
- Execution accuracy: 26/80; trả lời không rỗng và không toàn 0: 19/62.
- Yêu cầu làm rõ đúng: 0/0; số lần gọi model: 0.

| Mức | Đúng EX | Đúng EX và đơn vị | Tổng |
|---|---:|---:|---:|
| L1 | 5 | 5 | 16 |
| L2 | 5 | 5 | 16 |
| L3 | 10 | 10 | 16 |
| L4 | 2 | 2 | 16 |
| L5 | 4 | 4 | 16 |

Cùng dataset, thời điểm và dung sai của v1. Bộ test cũ đã lộ nên chỉ là regression, không chứng minh khái quát hóa. Không sửa implementation theo các lỗi regression để báo lại cùng một lần kiểm tra.
