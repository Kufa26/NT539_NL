# Kết quả v3

Loại đánh giá: **exposed_test_regression**. Gold mới được kiểm tra kỹ thuật; chưa có hai người duyệt độc lập.

- Câu hỏi: 80; đúng kết quả và đơn vị: 80/80.
- Execution accuracy: 80/80; trả lời không rỗng và không toàn 0: 62/62.
- Yêu cầu làm rõ đúng: 0/0; số lần gọi model: 0.

| Mức | Đúng EX | Đúng EX và đơn vị | Tổng |
|---|---:|---:|---:|
| L1 | 16 | 16 | 16 |
| L2 | 16 | 16 | 16 |
| L3 | 16 | 16 | 16 |
| L4 | 16 | 16 | 16 |
| L5 | 16 | 16 | 16 |

Cùng dataset, thời điểm và dung sai của v1. v3 mở rộng ngữ pháp dựa trên các lỗi của bộ test cũ đã lộ; các kết quả v1/v2 đã khóa được giữ nguyên. Đây là regression sau điều chỉnh, không phải đánh giá độc lập và không chứng minh khả năng khái quát hóa.
