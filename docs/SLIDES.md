---
marp: true
paginate: true
title: Hỏi dữ liệu giám sát bằng ngôn ngữ tự nhiên
---

# Hỏi dữ liệu giám sát bằng ngôn ngữ tự nhiên

Tiếng Việt → PromQL → Prometheus → câu trả lời có bằng chứng

Nhóm 7 · NT539 · capture `datasetfnl`

Bản nội dung slide kỹ thuật **v1 đã khóa**; kết quả tạm thời, gold còn chờ hai người đối chiếu. Tiến trình các phiên bản: [Proces.md](../Proces.md).

---

# 1. Bài toán

- Người vận hành hỏi trạng thái, lưu lượng, lỗi hoặc tài nguyên bằng tiếng Việt.
- Hệ thống sinh query theo tên metric và nhãn thực tế.
- Câu trả lời phải truy nguyên được về query, thời điểm, nhãn, giá trị và đơn vị.
- Đo chất lượng bằng thực thi trên cùng snapshot; không chỉ kiểm tra câu PromQL có chạy được.

---

# 2. Lab và dữ liệu

- Bốn router container R1–R4, SNMP agent, SNMP Exporter và Prometheus.
- Capture thu trên Linux; giữ nguyên dữ liệu gốc khi replay.
- Schema NL: 12 metric / 194 series; 720 mẫu/series trong giờ cuối.
- Kiểm tra 41/41 checksum; 90 series interface tham chiếu khớp replay.
- Thời điểm cố định: `1796617999.0658598`.

---

# 3. Ý nghĩa metric

- Octet là byte; `rate` → byte/s; nhân 8 → bit/s.
- `ifOperStatus` khác `ifAdminStatus`.
- `ifHighSpeed` là 10000 Mbps danh định trong capture.
- IF-MIB errors/discards đều 0; không diễn giải thành CRC hay loss netem.
- CPU/storage là góc nhìn agent trên host dùng chung; storage raw chưa đổi byte.

---

# 4. Pipeline

1. Chọn schema và ví dụ development theo câu hỏi.
2. LLM sinh JSON có query, metric, cửa sổ và đơn vị.
3. Kiểm tra metric, nhãn, định danh ghép và counter/gauge.
4. Thực thi Prometheus tại thời điểm cố định.
5. Có lỗi có thể sửa: phản hồi lỗi, tối đa ba lần sửa.
6. Trình bày kết quả thực thi; empty hợp lệ được giữ nguyên.

---

# 5. Bộ câu hỏi và gold

| Mức | Nội dung | Development | Test |
| --- | --- | ---: | ---: |
| L1 | Đọc giá trị | 4 | 16 |
| L2 | Lọc nhãn/ngưỡng | 4 | 16 |
| L3 | Cửa sổ thời gian | 4 | 16 |
| L4 | Tổng hợp/xếp hạng | 4 | 16 |
| L5 | Kết hợp metric | 4 | 16 |

100/100 gold chạy hai lần ổn định. Đối chiếu độc lập của hai thành viên còn chờ.

---

# 6. Sáu cấu hình

| Mode | Schema trong prompt | Few-shot | Repair |
| --- | --- | --- | --- |
| B1 | Không | Không | Không |
| B2 | Template, không LLM | Không | Không |
| B3 | Chọn lọc | Có | Không |
| B4a | Chọn lọc | Không | Có |
| B4b | Toàn bộ | Có | Có |
| Full | Chọn lọc | Có | Có |

B3/Full chia sẻ ứng viên đầu. Các nhánh LLM dùng cùng model/digest/options.

---

# 7. Chấm điểm và tái lập

- EX so kiểu, tập nhãn và giá trị; bỏ `__name__`.
- Dung sai: `max(epsilon_abs, 1% × abs(gold))`; chốt theo đơn vị.
- Câu lỗi hoặc chưa hỗ trợ vẫn nằm trong mẫu số.
- Báo cáo initial/final EX, L1–L5, empty, unit, parse, repair, latency/token.
- Khóa code/prompt/model/câu hỏi; mỗi record có hash và hỗ trợ resume.
- Có thể chấm lại query đã lưu trên Windows với **0 lần gọi LLM**.

---

# 8. Kết quả đo được

![w:1000](../reports/datasetfnl/test/execution_accuracy.png)

Bảng số liệu đầy đủ: `reports/datasetfnl/test/REPORT.md`.
Đây là một lượt test tạm thời trên một capture, chưa phải kết quả đã đối chiếu gold.

---

# 9. Điều quan sát được

- Qwen 3B: Full 16/80 (20%); B4b cao nhất 19/80 (23,75%). Chưa đạt mục tiêu.
- Full không tăng EX so B3; 42 query chạy được vẫn sai EX. Repair không thay kiểm chứng ý định.
- Query sai cũng có thể trùng empty/zero với gold trên một snapshot.
- Exercise repair dùng lỗi đưa vào chủ động được báo riêng, không cộng vào EX tự nhiên.
- Mục tiêu EX ≥80% và hơn baseline ≥30 điểm phần trăm cần đối chiếu với số thực tế.

---

# 10. Demo và bước tiếp

- UI v3 hiện tại chạy trên Windows: `http://127.0.0.1:8765`; số đo v1 trong slide giữ nguyên.
- Kịch bản và cách chạy hiện tại: `docs/DEMO.md`, `tools/run_windows.ps1 start`.
- Hoàn tất hai lượt đối chiếu gold độc lập.
- Thí nghiệm model/kiểm tra ngữ nghĩa phiên bản mới phải có khóa mới; giữ kết quả cũ.
- Không cần thu lại capture để giải quyết lỗi sinh PromQL đang quan sát.

Tài liệu chạy lại: `docs/NEXT_STAGE.md`; kịch bản video: `docs/DEMO.md`.
