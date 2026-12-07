# Kết quả NL → PromQL

Capture: `datasetfnl`; t_eval: `1796617999.0658598`.

Trạng thái bộ câu hỏi: **thử nghiệm tạm thời; chưa hoàn tất đối chiếu độc lập bởi hai người**.

| Mode | N | EX đầu | EX cuối | Parse đầu/cuối | Chưa kiểm cú pháp đầu/cuối | Cứu / sửa sai | Latency TB / p95 (s) | Gọi LLM logic / thực |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 80 | 0.0% | 0.0% | 0 / 0 | 80 / 80 | 0 / 0 | 1.536 / 2.050 | 80 / 80 |
| B2 | 80 | 16.2% | 16.2% | 0 / 0 | 53 / 53 | 0 / 0 | 0.006 / 0.023 | 0 / 0 |
| B3 | 80 | 20.0% | 20.0% | 12 / 12 | 16 / 16 | 0 / 0 | 5.721 / 9.177 | 80 / 80 |
| B4a | 80 | 6.2% | 6.2% | 13 / 12 | 26 / 25 | 0 / 0 | 10.792 / 25.296 | 182 / 182 |
| B4b | 80 | 20.0% | 23.8% | 14 / 12 | 29 / 22 | 3 / 0 | 37.882 / 34.014 | 185 / 185 |
| Full | 80 | 20.0% | 20.0% | 12 / 11 | 16 / 11 | 0 / 0 | 9.271 / 21.816 | 151 / 71 |

| Mode | L1 | L2 | L3 | L4 | L5 | Empty EX | Nonempty EX | Đúng cả unit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% (3) | 0.0% (77) | 0 |
| B2 | 12.5% | 12.5% | 50.0% | 0.0% | 6.2% | 33.3% (3) | 15.6% (77) | 12 |
| B3 | 37.5% | 37.5% | 6.2% | 18.8% | 0.0% | 66.7% (3) | 18.2% (77) | 15 |
| B4a | 6.2% | 6.2% | 12.5% | 6.2% | 0.0% | 33.3% (3) | 5.2% (77) | 2 |
| B4b | 37.5% | 43.8% | 25.0% | 12.5% | 0.0% | 33.3% (3) | 23.4% (77) | 18 |
| Full | 37.5% | 37.5% | 6.2% | 18.8% | 0.0% | 66.7% (3) | 18.2% (77) | 15 |

EX so nhãn (bỏ __name__) và giá trị với dung sai max(epsilon_abs, 1% giá trị gold).
Parse error chỉ tính lỗi cú pháp do Prometheus xác nhận; schema rejection không tự bị coi là parse error.
Số ứng viên chưa tới API để kiểm tra cú pháp được ghi riêng trong summary.
Tỷ lệ parse error thấp khi nhiều ứng viên bị chặn trước API không chứng minh cú pháp tốt hơn.
B3 và Full chia sẻ ứng viên đầu; latency logic của cả hai vẫn tính thời gian sinh ban đầu.
Latency có thể gồm nạp model, cache prompt và ảnh hưởng thứ tự chạy; đây là một lần chạy, không phải so tốc độ đã lặp có kiểm soát.
Empty/zero được giữ nguyên. EX không chứng minh đã phát hiện CRC hay tạo lỗi SNMP dương.
Không dùng kết quả test để sửa prompt trong cùng một thí nghiệm.

Config SHA256: `0ceb952f4a3e2c101ce8ab345c31443df2671b5996639ce7a115ba677c208030`.
