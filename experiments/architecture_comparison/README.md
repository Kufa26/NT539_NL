# Thí nghiệm so sánh hai kiến trúc mô hình

## Mục tiêu

Fine-tune và đánh giá hai mô hình sinh PromQL có kiểu kiến trúc khác nhau trên cùng nhiệm vụ. Kết quả hiện tại chưa phải bằng chứng rằng kiến trúc nào tốt hơn. Ứng dụng v4 và các lock lịch sử được giữ nguyên.

## Cặp mô hình dự kiến

| Vai trò | Checkpoint tham khảo | Kiến trúc | Ghi chú |
| --- | --- | --- | --- |
| Causal baseline | `Qwen/Qwen2.5-3B-Instruct` | Decoder-only causal Transformer | Dùng checkpoint Hugging Face để fine-tune. Bản Ollama Q4 trong máy là bản lượng tử hóa phục vụ inference, không phải checkpoint train. |
| Encoder-decoder | `google/mt5-base` | Encoder–decoder Transformer | Checkpoint đa ngôn ngữ phù hợp cho bài toán text-to-text. Nhỏ hơn Qwen 3B đáng kể. |

Cặp trên là lựa chọn khả thi cho pilot khi chưa biết tài nguyên GPU. Vì số tham số và quá trình instruction tuning khác nhau, kết quả sẽ so sánh **hai cấu hình mô hình hoàn chỉnh**, không cô lập riêng ảnh hưởng của kiến trúc. Nếu mục tiêu môn học là nghiên cứu ảnh hưởng kiến trúc, cần chọn checkpoint gần cùng quy mô và trạng thái tiền huấn luyện, rồi ghi rõ mọi sai khác.

## Hợp đồng dữ liệu

- Input là câu hỏi tiếng Việt cùng schema Prometheus đã quan sát.
- Target là đúng một PromQL query gold.
- Cả hai mô hình dùng cùng câu hỏi, query gold, schema, split, ngân sách cập nhật và quy tắc chọn checkpoint.
- Qwen dùng bản ghi chat `messages`. mT5 dùng cặp `input` và `target`. Hai định dạng diễn đạt cùng một chỉ dẫn và cùng câu hỏi.
- Prompt phải giới hạn metric theo schema, giữ nhãn, chiều, cửa sổ, đơn vị và điều kiện. Query ngoài schema cần được chấm là sai hoặc cần làm rõ theo protocol đã khóa.
- Dùng cùng validator, Prometheus snapshot và evaluator để so kết quả.

Repo hiện có 20 câu development và 80 câu test lịch sử. Gold vẫn chờ hai người đối chiếu độc lập, vì vậy công cụ xuất dữ liệu yêu cầu cờ xác nhận khi dùng gold provisional. Chỉ development được phép xuất làm dữ liệu train. Bộ test lịch sử đã được dùng trong quá trình phát triển và không phải holdout độc lập. Muốn kết luận khả năng khái quát, cần tạo và review một tập mới trước khi mở kết quả.

## Quy trình đề xuất

1. Xác nhận bạn trong nhóm cung cấp checkpoint, model ID, cấu hình LoRA/full fine-tune và split dữ liệu đã dùng. Không coi model Ollama đang cài là đã được train.
2. Review gold development trước khi dùng. Tạo dữ liệu SFT riêng cho causal và encoder-decoder bằng `tools/prepare_architecture_data.py`.
3. Fine-tune hai checkpoint từ trọng số gốc. Giữ cùng dữ liệu và ngân sách token/update. Ghi tokenizer, seed, batch, learning rate, quantization, checkpoint, thời gian train và tài nguyên.
4. Chọn cấu hình bằng validation riêng. Không điều chỉnh prompt hoặc hyperparameter theo tập test mới.
5. Đánh giá hai model trên cùng câu hỏi và snapshot. Báo EX kèm đơn vị, tính đúng query/format, guard làm rõ, lỗi parse/thực thi, latency và tài nguyên. Báo nhiều seed nếu ngân sách cho phép.
6. Đặt model semantic/compiler v4 thành baseline thứ ba. Đây là hệ thống xác định theo luật, không phải model đã train.

## Xuất dữ liệu SFT

Sau khi gold development được review độc lập, tạo dữ liệu ở đường dẫn runtime chưa tồn tại:

```powershell
python -B -X utf8 tools/prepare_architecture_data.py
```

Đối với pilot trước review, cần chọn rõ ghi đè provisional và dùng output riêng:

```powershell
python -B -X utf8 tools/prepare_architecture_data.py `
  --allow-provisional-gold `
  --output-dir nl_lab/runtime/architecture_comparison/pilot_data_01
```

Công cụ mặc định từ chối ghi đè, chỉ nhận `split=development`, kiểm hash schema và schema-check mọi gold query trước khi xuất. Đầu ra là `qwen2_5_3b_chat_sft.jsonl`, `mt5_base_text2text_sft.jsonl` cùng manifest SHA-256. Hiện có 20 câu. Kết quả pilot này quá nhỏ để đại diện năng lực tổng quát hoặc tự động chia train/validation/test; nên bổ sung dữ liệu và giữ nhóm câu tương tự trong cùng split trước khi fine-tune nghiêm túc.

Với Qwen causal fine-tuning, trainer phải tính loss trên phần assistant target, mask system/user prompt và dùng chat template đúng tokenizer. Không tối ưu loss của prompt. Ghi rõ exact HF checkpoint, revision, tokenizer và cấu hình LoRA/full fine-tune trong provenance của lần chạy. mT5 dùng `input` làm encoder source và `target` làm decoder target.

## Chấm điểm chung

Mỗi model xuất một JSONL theo đúng thứ tự ID của dataset dùng chung:

```json
{"id":"L1_01","predicted_query":"ifOperStatus{job=\"nl_lab\",device=\"R3\",ifName=\"eth1\"}","unit":"enum","latency_seconds":0.12,"model_calls":1,"prompt_tokens":350,"completion_tokens":28}
```

`unit`, `latency_seconds`, `model_calls`, `prompt_tokens` và `completion_tokens` là trường tùy chọn. Nếu bỏ đơn vị thì báo riêng số prediction có unit được chấm. Latency phải được đo cùng quy ước trên cùng phần cứng và model đã warm-up; nếu không có số đo thì không so latency. Khi fine-tune trên đúng 20 câu development này, chạy chúng qua evaluator chỉ là smoke test in-sample, không phải bằng chứng so sánh hiệu năng.

Chạy cả hai qua cùng capture replay và output path mới:

```powershell
python -B -X utf8 tools/evaluate_architecture_predictions.py `
  --input data/questions/development.jsonl `
  --capture-dir nl_lab/runtime/datasetfnl `
  --predictions qwen25_3b=nl_lab/runtime/architecture_comparison/pilot_data_01/qwen.predictions.jsonl `
  --predictions mt5_base=nl_lab/runtime/architecture_comparison/pilot_data_01/mt5.predictions.jsonl `
  --output-dir nl_lab/runtime/architecture_comparison/pilot_score_01
```

Evaluator xác minh capture và replay Prometheus 3.5.0 trước khi chạy, đòi schema, `capture_id` và `eval_time` khớp dataset; replay phải không có scrape đang bật và khớp giá trị tham chiếu. Sau đó nó kiểm query theo schema, chạy gold/prediction tại cùng thời điểm, dùng comparator EX của repo và báo riêng schema rejection, lỗi truy vấn, câu không sinh query, đơn vị, độ trễ và token nếu file dự đoán cung cấp. Query hợp schema vẫn có thể sai ngữ nghĩa. Tập development được gắn nhãn kết quả phát triển, không phải test độc lập.

## Trạng thái hiện tại

Đây mới là protocol và bộ chuẩn bị dữ liệu. Chưa fine-tune, chưa tạo checkpoint, chưa chạy benchmark model. Không cần cài thư viện huấn luyện để chạy các kiểm tra của repo. Artifact huấn luyện và checkpoint nên nằm dưới `nl_lab/runtime/architecture_comparison/` hoặc kho riêng, không commit lên Git.
