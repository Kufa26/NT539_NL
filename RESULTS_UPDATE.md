# Cập nhật kết quả NT539.R11

## Bổ sung 104 câu tiếng Việt ngoài luật

- Schema đóng băng `nl_lab/runtime/datasetfnl` xác nhận đúng 12 metric: `ifHCInOctets`, `ifHCOutOctets`, `ifInErrors`, `ifOutErrors`, `ifInDiscards`, `ifOutDiscards`, `ifOperStatus`, `ifAdminStatus`, `ifHighSpeed`, `hrProcessorLoad`, `hrStorageSize`, `hrStorageUsed`.
- Nhãn SNMP quan sát được gồm thiết bị `R1`–`R4` và interface `eth0`–`eth2`. H1/H2 thuộc topology nhưng không phải nhãn device của metric. Intent JSON dùng các trường được khai báo trong `nl2promql_v4/intent.py`; từ chối được mã hóa bằng `needs_clarification=true` cùng `message`.
- Trước khi trộn, lưu nguyên bản vào `finetune/data/train_v0.jsonl` và `finetune/data/val_v0.jsonl`. Số mẫu cũ là train 672 và val 178.
- Đối chiếu bộ 104 câu với toàn bộ 250 câu trong `data/questions/*.jsonl`, 60 câu blind và các mẫu v0. Loại 5 câu do trùng nguyên văn hoặc trùng ý. Không dùng semantic parser cũ để lọc.
- Lưu nguồn đầu vào thành `finetune/data/natural_vi_104_source.txt`; `finetune/augment_natural_vi.py` có thể chạy lại trực tiếp từ repo.
- Trong 99 câu còn lại, thêm 79 vào train và 20 vào val theo nhóm nghĩa. Có 31 mẫu IN_SCHEMA đã biên dịch qua `compiler.py` và qua validator schema/kiểu. Có 68 mẫu `needs_clarification=true`. Không bỏ mẫu nào vì lỗi schema; 4 ứng viên biên dịch không an toàn được chuyển thành refusal có message.
- Thêm `finetune/validate_augmented.py` để kiểm JSON Intent, refusal message, compiler và validator mà không gọi parser. Chạy thành công trên train 751 mẫu và val 198 mẫu với schema hash `8684a688d10e542ea9e0d921f595dcf8fac0f0fb17b460ed150fc8938a24eb3e`.
- Chạy lại `python -m unittest discover -s nl2promql_v4/tests -p 'test_*.py' -v`: **78/78 passed**.

## Đã triển khai trong repo

- Dataset trước augmentation được giữ tại `finetune/data/train_v0.jsonl` và `val_v0.jsonl` với 672/178 mẫu. Dataset hiện tại có 751 train và 198 val, bao gồm 79/20 mẫu tăng cường tiếng Việt. Validator augmented chạy thành công với schema hash `8684a688d10e542ea9e0d921f595dcf8fac0f0fb17b460ed150fc8938a24eb3e`.
- Thêm trainer QLoRA NF4/double-quant, LoRA r=16/alpha=32, notebook Colab T4, evaluator base-vs-adapter, exporter GGUF Q4_K_M và công cụ vẽ biểu đồ.
- Thêm lựa chọn `hybrid_ft` vào pipeline/CLI/UI. Model được chọn qua `--model` CLI hoặc tham số `-Model` của launcher Windows. Semantic và hybrid giữ hành vi mặc định.
- Thêm script `nl_lab/lab/scenario_netem.sh` để áp/clear delay, loss, corruption, link down/up và khởi chạy iperf3 server, cùng hướng dẫn capture riêng.
- Soạn 60 câu blind mới trong JSON/CSV. 12/60 câu (20%) được đánh dấu `OUT_OF_SCHEMA`; toàn bộ để trống gold và hai reviewer.

## Còn chờ xử lý

- Blind benchmark chưa chạy vì 60 hàng vẫn chờ dual review. Không ghi điểm ước lượng và không tự điền gold.
- Model fine-tuned đã được import thành công bằng `ollama create nt539-intent-qwen25-3b-ft -f finetune/output/gguf/Modelfile`. Ollama 0.40.16 xác nhận `nt539-intent-qwen25-3b-ft:latest`, Q4_K_M 3.1B.
- GGUF 1,929,911,008 byte, adapter và checkpoints là artifact cục bộ, bị `.gitignore` chặn. `training_metrics.json`, `base_vs_qlora.json`, `qlora_loss_curve.png` và `gguf/Modelfile` vẫn được phép track. Link tải GGUF trong README cần được nhóm điền sau khi đăng artifact.
- `eval/plot_results.py` đã tạo `eval/figures/qlora_loss_curve.png` và `base_vs_qlora_intent.png` từ log đo được. Blind comparison chưa được tạo vì chưa có benchmark hoàn tất.
- Biểu đồ huấn luyện và blind comparison chỉ được sinh sau khi có log thật.
- Log v1 hiện có chỉ bao trùm development cho B2, B3 và Full. Summary development ghi Full initial/final parse error 10% → 5%, repairs mean 0.6, EX rescue 0/20, latency trung bình 11.3478 s/câu. Test khóa v1 có 80 câu/mode. Full đạt 16/80 EX, 15/80 EX+unit, parse error 15% → 13.75%, repair mean 0.8875, repair cứu EX 0/80, latency 9.2705 s/câu. Theo L1–L5, EX Full lần lượt là 6/16, 6/16, 1/16, 3/16, 0/16. B1, B4a, B4b thiếu log development riêng trong `nl_lab/runtime/development_v1`, nhưng test v1 đã khóa có đủ cả sáu mode. Structural signals trong `reports/test_error_signals.json` được báo là khác biệt cấu trúc, chưa phải nhãn nguyên nhân được con người xác nhận. Xem `reports/v1_missing_stats.json`.
- B1 là zero-shot LLM không schema/ví dụ. B2 là template tất định. B3 là LLM với schema chọn lọc và few-shot, không repair. B4a dùng schema chọn lọc không few-shot và repair. B4b dùng full schema/few-shot và repair. Full dùng schema chọn lọc, few-shot và repair. Repair tối đa ba vòng.
- Huấn luyện tạo được JSON theo đúng schema hiện tại của `intent.py`. Guard được biểu diễn bằng `needs_clarification=true` và `message`; schema v4 không có enum `OUT_OF_SCHEMA`, nên nhãn đó chỉ là metadata của bộ blind.

## Kết quả QLoRA trên validation

- Fine-tune QLoRA 4-bit NF4/double quant trên `Qwen/Qwen2.5-3B-Instruct`, LoRA `r=16`, `alpha=32`, dropout `0.05`, 3 epoch và 141 bước đã hoàn tất trên Colab T4. Trạng thái trong file metric là `COMPLETED_RECOVERED_FROM_SAVED_ADAPTER`; lần predict cuối ban đầu gặp CUDA OOM, sau đó được đánh giá lại theo từng mẫu từ adapter đã lưu.
- `finetune/output/training_metrics.json` ghi `train_examples=751`, `val_examples=198`, validation loss `0.0827586`, loss tính lại theo token `0.0865644`, token accuracy `0.9857279`, trainable parameters `29,933,568 / 3,115,872,256` (`0.9607%`).
- `finetune/output/base_vs_qlora.json` trên cùng 198 mẫu validation ghi Base `Valid JSON 53.54%`, `Exact Metric/Family 0.00%`, `Slot 3.73%`, `Guard 9.60%`; QLoRA lần lượt `100.00%`, `84.34%`, `96.29%`, `86.87%`. Các kết quả này đo trên validation đã dùng khi phát triển, không phải blind test độc lập.
- GGUF Q4_K_M đã xuất cục bộ với kích thước 1,929,911,008 byte (xấp xỉ 1.80 GiB). `Modelfile` là 208 byte. Không fine-tune lại hoặc export lại trong lượt rà soát này.
- System trong train yêu cầu xuất đủ Intent JSON và `message` cho refusal. System của Modelfile là lời nhắc ngắn không dấu về Intent JSON và compiler/validator. `IntentOllamaClient` gửi system riêng từ `interpret_model()` là phân loại họ metric, đồng thời cấm model tự xuất device/interface/unit/condition. Do đó runtime `/api/chat` ghi đè system của Modelfile và `hybrid_ft` chỉ dùng model làm family fallback. Các metric QLoRA ở trên là evaluator sinh Intent đầy đủ trên validation, không phải độ chính xác của family fallback runtime.

## Kiểm thử clone-và-chạy tại Windows

- `nl_lab/runtime/datasetfnl` đang được Git track đủ 42 file, tổng 13,358,624 byte (12.74 MiB), lớn nhất `series.jsonl` 9,016,732 byte. Capture dưới 100 MB/file và có sẵn sau clone.
- `.gitignore` chặn `*.gguf`, adapter, checkpoints, merged HF, llama.cpp, `.vscode/`, `nl_lab/runtime/windows/`, `__pycache__/` và `*.pyc`. Không có file `.vscode` đang được Git track. Các JSON kết quả huấn luyện, PNG và `Modelfile` không bị ignore.
- Launcher và README cùng dùng Python portable 3.15.3 từ python.org. URL của gói Windows embeddable đã trả HTTP 200. Không phát hiện đường dẫn `C:\Users\...` hoặc `E:\...` hardcode trong `nl2promql_v4/`, `eval/` hay `tools/`.
- Biến user `OLLAMA_MODELS` đã trỏ tới `E:\ollama_models`; lần kiểm tra cuối ổ E còn 77.14 GiB và ổ C còn 7.95 GiB.
- `powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 -NoModel` khởi chạy thành công replay Prometheus 3.5.0 và UI v4. Capture được xác minh 41 file, schema hash đúng, có 90 interface series và đủ 720 mẫu/metric trong giờ cuối.
- Launcher và README cùng dùng Python portable 3.15.3; đã kiểm tra cú pháp PowerShell và chạy được các lệnh semantic, hybrid mặc định, hybrid fine-tuned, `status`, `check` và `stop`. Chạy `start` với tên model cục bộ giả trả hướng dẫn `ollama create` và không gọi `ollama pull`.
- `tools/check_windows_ui.py` kiểm tra 20/20 câu development thành công ở cả `hybrid` và `hybrid_ft`. CLI semantic, hybrid, hybrid_ft lần lượt trả `success`; câu ping/jitter ngoài schema trả `needs_clarification`.
- Offline suite gồm discovery của `nl_lab/tests`, `nl2promql/tests`, `evaluation/tests`, `tools/tests`, `nl2promql_v2/tests`, `nl2promql_v3/tests` và `nl2promql_v4/tests` đã pass trên Python 3.14.5, tổng cộng 296 test. Regression v4 đạt 78/78.
- GitHub workflow `Offline checks` gần nhất là [run 12 ngày 22/12/2026](https://github.com/Kufa26/NT539_NL/actions/runs/50994826090). Jobs Python 3.12 và 3.14 fail ở bước Python suites, 3.10 bị hủy, Linux collection pass. Tải log chi tiết bị GitHub API từ chối 403 trong phiên này. Cây local hiện đã chạy pass toàn bộ bảy suite trên Python 3.14.5; chưa có run CI mới vì không push.
- Cả bốn kiểm tra freeze lịch sử v1/v2/v3/v4 đều báo code khác lock. Không cập nhật lock lịch sử; công cụ yêu cầu tạo lock phiên bản mới và chạy lại development trước khi đóng băng.
- GitHub Actions đặt riêng bước `Frozen experiment code` thành `continue-on-error: true` vì `data/experiment.lock.json` là lock lịch sử v1 từ `48c450b` (2026-12-07), trước bản vá so khớp hoa/thường Ollama tag trong `nl2promql/llm.py` ở `064b97c` (2026-12-22). Các bước test, contract và cú pháp khác vẫn bắt buộc.
- Git Bash `bash -n` đã pass cho `nl_lab/run_lab.sh`, `nl_lab/collect_dataset.sh`, `nl_lab/router/entrypoint.sh` và `nl_lab/host/entrypoint.sh`.
- `eval/run_benchmark.py --blind eval/blind_test_pending_review.json --no-execute` dừng đúng ở `PENDING_HUMAN_DUAL_REVIEW`, 0/60 đã review. Không có kết quả blind được tạo.

## Chạy lần lượt

1. Kiểm tra dữ liệu tăng cường tại repo root bằng `python finetune/validate_augmented.py`. `validate_dataset.py` cũ so target với semantic-v4 và do đó báo khác biệt có chủ đích ở 99 mẫu ngoài luật.
2. QLoRA hiện đã hoàn tất. Notebook `finetune/qlora_intent_colab.ipynb` và exporter được giữ làm hướng dẫn tái lập nếu nhóm chủ động chọn chạy lại; chúng không được chạy trong lượt rà soát này.
3. Duyệt chéo blind độc lập bằng hai reviewer. Mỗi người tự điền query/intent/unit và quyết định `IN_SCHEMA` hoặc `OUT_OF_SCHEMA` trong bản sao review riêng, sau đó thống nhất gold trong file benchmark đã đóng băng. Không dùng blind để sửa prompt, parser hoặc train.
4. GGUF đã xuất và được import trong môi trường hiện tại. Sau khi artifact được đăng, người dùng khác cần tải GGUF cạnh `Modelfile` rồi chạy `ollama create nt539-intent-qwen25-3b-ft -f finetune/output/gguf/Modelfile`.
5. Trên Windows, khởi động replay snapshot bằng `powershell -ExecutionPolicy Bypass -File tools/run_windows.ps1 start -Model nt539-intent-qwen25-3b-ft`. Semantic có thể chạy với `-NoModel`. Với CLI dùng `python -m nl2promql_v4 ask --capture-dir nl_lab/runtime/datasetfnl --mode hybrid_ft --model nt539-intent-qwen25-3b-ft --question "..."`.
6. Sau khi dual review và dịch vụ sẵn sàng, dùng `python eval/run_benchmark.py --blind eval/blind_test_reviewed.json --execute`. Bộ hiện tại cố ý dừng ở trạng thái pending review.
7. Tạo biểu đồ từ metric đã đo bằng `python eval/plot_results.py`.

## Đối soát

Bộ câu hỏi hiện tại có 250 dòng qua bảy tệp JSONL với số lượng 20, 80, 60, 16, 24, 30 và 20. Mô tả “230 hồi quy + 20 ngoài luật” không ánh xạ trực tiếp vào cấu trúc đang có, nên toàn bộ 250 câu được dùng làm ranh giới chặn leakage. 104 câu tự nhiên được ánh xạ thẳng sang Intent schema; các mẫu IN_SCHEMA được kiểm bằng compiler và validator. Không dùng semantic parser cũ để loại các câu này. Cần rà soát chất lượng ngôn ngữ thủ công trước khi dùng làm nghiên cứu chính thức.


### Bảng v1 test đã lưu (80 câu/mode, model `qwen2.5:3b-instruct-q4_k_m`)

| Mode | Parse error đầu → cuối | Số repair TB | EX cuối | EX + unit | Latency TB (s/câu) | Repair cứu EX |
|---|---:|---:|---:|---:|---:|---:|
| B1 | 0/80 → 0/80 | 0.000 | 0/80 | 0/80 | 1.5362 | 0 |
| B2 | 0/80 → 0/80 | 0.000 | 13/80 | 12/80 | 0.0056 | 0 |
| B3 | 12/80 → 12/80 | 0.000 | 16/80 | 15/80 | 5.7209 | 0 |
| B4a | 13/80 → 12/80 | 1.275 | 5/80 | 2/80 | 10.7919 | 0 |
| B4b | 14/80 → 12/80 | 1.313 | 19/80 | 18/80 | 37.8819 | 3 |
| Full | 12/80 → 11/80 | 0.888 | 16/80 | 15/80 | 9.2705 | 0 |

B4b trung bình latency bị ảnh hưởng bởi một timeout dài và được giữ trong số liệu gốc. Parse-error counts là lỗi parse đã được evaluator ghi nhận. Tỉ lệ “repair syntactically successful among attempted repairs” chưa được log theo attempt; không suy ra bằng phép trừ số lỗi parse. `repair_success_rate` vì vậy vẫn PENDING trong JSON tổng hợp. `B4b` là full schema/few-shot có repair; `Full` là schema chọn lọc/few-shot có repair.

Structural signals của Full theo L1–L5, lần lượt theo thứ tự metric khác, selector khác, hàm/cửa sổ khác, aggregation/grouping khác:

| Mức | Metric | Selector | Hàm/cửa sổ | Aggregation/grouping |
|---|---:|---:|---:|---:|
| L1 | 6 | 7 | 8 | 7 |
| L2 | 1 | 8 | 6 | 2 |
| L3 | 1 | 11 | 13 | 15 |
| L4 | 1 | 3 | 9 | 14 |
| L5 | 7 | 14 | 4 | 9 |

Đây là cờ so sánh cấu trúc có thể chồng lấp. Chúng không được xem như phân loại nguyên nhân đúng/sai ngữ nghĩa do người review xác nhận.

