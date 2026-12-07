# Kết quả NL → PromQL

Capture: `datasetfnl`; t_eval: `1796617999.0658598`.

Trạng thái bộ câu hỏi: **thử nghiệm tạm thời; chưa hoàn tất đối chiếu độc lập bởi hai người**.

| Mode | N | EX đầu | EX cuối | Parse đầu/cuối | Chưa kiểm cú pháp đầu/cuối | Cứu / sửa sai | Latency TB / p95 (s) | Gọi LLM logic / thực |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 20 | 0.0% | 0.0% | 0 / 0 | 20 / 20 | 0 / 0 | 2.611 / 2.034 | 20 / 20 |
| B2 | 20 | 50.0% | 50.0% | 0 / 0 | 10 / 10 | 0 / 0 | 0.008 / 0.023 | 0 / 0 |
| B3 | 20 | 25.0% | 25.0% | 6 / 6 | 2 / 2 | 0 / 0 | 4.179 / 7.484 | 20 / 20 |
| B4a | 20 | 15.0% | 15.0% | 3 / 3 | 5 / 4 | 0 / 0 | 5.339 / 15.237 | 42 / 42 |
| B4b | 20 | 30.0% | 35.0% | 7 / 3 | 4 / 3 | 1 / 0 | 17.846 / 27.403 | 43 / 43 |
| Full | 20 | 25.0% | 25.0% | 6 / 6 | 2 / 1 | 0 / 0 | 8.120 / 23.612 | 40 / 20 |

| Mode | L1 | L2 | L3 | L4 | L5 | Empty EX | Nonempty EX | Đúng cả unit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% (2) | 0.0% (18) | 0 |
| B2 | 75.0% | 75.0% | 100.0% | 0.0% | 0.0% | 50.0% (2) | 50.0% (18) | 10 |
| B3 | 50.0% | 25.0% | 50.0% | 0.0% | 0.0% | 50.0% (2) | 22.2% (18) | 4 |
| B4a | 50.0% | 0.0% | 25.0% | 0.0% | 0.0% | 0.0% (2) | 16.7% (18) | 3 |
| B4b | 50.0% | 75.0% | 25.0% | 0.0% | 25.0% | 50.0% (2) | 33.3% (18) | 4 |
| Full | 50.0% | 25.0% | 50.0% | 0.0% | 0.0% | 50.0% (2) | 22.2% (18) | 4 |

EX so nhãn (bỏ __name__) và giá trị với dung sai max(epsilon_abs, 1% giá trị gold).
Parse error chỉ tính lỗi cú pháp do Prometheus xác nhận; schema rejection không tự bị coi là parse error.
Số ứng viên chưa tới API để kiểm tra cú pháp được ghi riêng trong summary.
Tỷ lệ parse error thấp khi nhiều ứng viên bị chặn trước API không chứng minh cú pháp tốt hơn.
B3 và Full chia sẻ ứng viên đầu; latency logic của cả hai vẫn tính thời gian sinh ban đầu.
Latency có thể gồm nạp model, cache prompt và ảnh hưởng thứ tự chạy; đây là một lần chạy, không phải so tốc độ đã lặp có kiểm soát.
Empty/zero được giữ nguyên. EX không chứng minh đã phát hiện CRC hay tạo lỗi SNMP dương.
Không dùng kết quả test để sửa prompt trong cùng một thí nghiệm.

Config SHA256: `b9dba184382f5258a652b7e163fa20f9eee901defd783fa5243c28f3734b25e7`.
