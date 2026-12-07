# Dữ liệu và luồng xử lý

`datasetfnl` cung cấp schema nhãn thực tế và snapshot để thực thi PromQL. Bộ câu hỏi
20 development / 80 test là dữ liệu đánh giá NL → PromQL, không phải nhãn anomaly để
huấn luyện detector. Phiên bản hiện tại dùng model đã huấn luyện sẵn qua Ollama.

```mermaid
flowchart LR
    C[Capture gốc bất biến] --> S[SchemaRegistry]
    C --> P[Prometheus replay từ bản sao]
    Q[Câu hỏi tiếng Việt] --> R[Chọn schema và ví dụ development]
    S --> R
    D[20 development] --> R
    R --> G[LLM và JSON Schema]
    Q --> B[B2 template]
    B --> V[Kiểm tra metric, label, counter và phạm vi]
    G --> V
    V --> P
    P --> A[Diễn giải giá trị đã thực thi]
    V -->|Lỗi có thể sửa, tối đa 3 lần| G
    P -->|Parse hoặc execution error có thể sửa| G
```

B1 bỏ context schema/ví dụ khỏi prompt; B3 dùng schema được chọn và ví dụ; B4a bỏ
ví dụ, có repair; B4b đưa toàn bộ schema và có repair; Full dùng schema được chọn,
ví dụ và repair. Mọi cấu hình cùng model/digest/options và cùng validator. B2 dùng
template và ghi rõ những cách hỏi chưa hỗ trợ.

Few-shot được chọn theo câu hỏi, chỉ từ development. Khi đánh giá development,
câu đang đo bị loại khỏi ví dụ. Ví dụ được đưa thành lượt user/assistant với output
generation hợp lệ. Gold test và đáp án chuẩn được evaluator giữ ở phía chấm điểm;
`ask()` chỉ nhận câu hỏi, schema, ví dụ development và phản hồi lỗi thực thi.

```mermaid
flowchart LR
    T[80 test đã khóa] -->|question| N[Pipeline theo từng mode]
    T -->|gold query| E[Thực thi gold tại t_eval]
    N --> O[Kết quả initial và final]
    E --> X[Comparator nhãn và giá trị]
    O --> X
    X --> K[Checkpoint JSONL từng câu]
    K --> H[Summary, audit, báo cáo và bundle]
```

B3 và Full dùng đúng một ứng viên đầu. Khi Full dùng lại ứng viên, log vẫn tính
latency và token logic ban đầu; số lần gọi model thực tế được thống kê riêng.
Empty thành công không kích hoạt repair. Kết quả thực thi sai ngữ nghĩa vẫn có thể
đi qua validator; EX và đối chiếu đơn vị đo giới hạn này. Validator không dùng gold
để hướng dẫn model sửa câu trả lời.

Mỗi record có hash; checkpoint chỉ tiếp tục khi input, schema/capture, code/prompt,
model/options và thời điểm giữ nguyên. Bản gốc capture không được dùng làm thư mục
ghi TSDB của replay. Bundle xuất ra ngoài runtime gồm query/điểm số và provenance;
full response model, vector kết quả và log theo từng lần thử vẫn nằm trong runtime.
