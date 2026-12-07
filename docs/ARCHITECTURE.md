# Dữ liệu và luồng xử lý

`datasetfnl` cung cấp schema nhãn thực tế và snapshot để thực thi PromQL. Bộ câu hỏi
20 development / 80 test là dữ liệu đánh giá NL → PromQL, không phải nhãn anomaly để
huấn luyện detector. Ứng dụng hiện tại là **v4**, mặc định không cần model. Replay,
parser/compiler, UI, Ollama tùy chọn và đánh giá đều chạy trên Windows.

## V4: hiểu ý định và biên dịch truy vấn

```mermaid
flowchart TD
    Q[Câu hỏi tiếng Việt hoặc Anh] --> N[Chuẩn hóa và tách alias]
    C[Capture bất biến] --> S[Schema và định danh đã quan sát]
    C --> P[Prometheus native Windows trên bản sao]
    N --> I[Parser ý định có kiểu]
    S --> I
    I -->|Đủ ý nghĩa| G[Kiểm phạm vi, chiều, cửa sổ, đơn vị và phép toán]
    I -->|Chưa rõ cách gọi metric, hybrid đã bật| M[Model phân loại family và trích evidence span]
    M --> R[Kiểm bằng chứng; parser xác định lại các slot]
    R --> G
    I -->|Mơ hồ hoặc ngoài schema| U[Yêu cầu làm rõ, chưa có truy vấn]
    G -->|Không xác nhận được| U
    G --> K[Compiler PromQL xác định]
    K --> V[Validator metric, nhãn, counter và gauge]
    V --> P
    P --> A[Trả giá trị thật, đơn vị và thời điểm snapshot]
    I --> T[Trace ý định, nguồn, query và lỗi]
    M --> T
    V --> T
```

Các slot do chương trình kiểm soát gồm thiết bị/interface, chiều nhận/gửi, cửa sổ,
raw/rate/increase, đơn vị, phép tổng hợp/nhãn nhóm, điều kiện và xếp hạng. Từ khóa
được giải thành ý định trước khi biên dịch; không dùng bảng tra câu hỏi sang gold.

Nhánh `semantic` không gọi model. `hybrid` chỉ gọi model khi chưa nhận diện được
cách gọi family metric; output model chỉ gồm family, đoạn bằng chứng trong câu và
trạng thái cần làm rõ. Model **không sinh PromQL, selector, đơn vị hoặc các slot
thực thi**. Các slot đó luôn do parser xác định lại từ câu gốc và schema. Thiếu
chiều/cửa sổ, metric không hỗ trợ hay phạm vi không tồn tại vẫn phải làm rõ;
fallback không được vượt qua các cổng này.

PromQL chỉ được tạo bởi compiler. Không có vòng model tự sửa truy vấn v4; lỗi
schema/thực thi được lưu và trả rõ. Empty hợp lệ được giữ. Câu trả lời chỉ dùng
giá trị Prometheus tại `manifest.eval_time`, không gọi mạng trực tiếp hiện tại.

Đánh giá development và regression ghi code lock, input/capture/schema/time,
prediction/intent, EX, đơn vị, slot, lỗi và model calls. Test v1 đã được xem nên
dùng lại ở v4 là regression, không phải test độc lập. Kế hoạch và số đo mới nhất:
[progress.md](../progress.md); cách chạy: [NEXT_STAGE.md](NEXT_STAGE.md).

## V1 đã khóa: kiến trúc của thí nghiệm lịch sử

Phần dưới mô tả đúng các mode trong báo cáo v1, không phải luồng UI v4 hiện tại.
Mã `nl2promql/`, khóa thí nghiệm và số đo đã công bố được giữ nguyên.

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
