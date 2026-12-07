"""Generate a reviewable Markdown report from completed benchmark outputs."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nl2promql.common import file_hash, read_json


def report(directory):
    directory = Path(directory)
    summary = read_json(directory / "summary.json")
    manifest = read_json(directory / "run_manifest.json")
    if manifest.get("status") != "complete":
        raise ValueError("Benchmark is incomplete or has invalid gold")
    for name, digest in manifest.get("outputs_sha256", {}).items():
        if file_hash(directory / name) != digest:
            raise ValueError("Changed benchmark output: " + name)
    def pct(value):
        return "%.1f%%" % (100 * value)
    lines = ["# Kết quả NL → PromQL", "",
             "Capture: `%s`; t_eval: `%s`." % (summary["capture_id"], summary["eval_time"]), "",
             "Trạng thái bộ câu hỏi: " + ("đã đối chiếu bởi hai người." if summary["reviewed_test_set"]
                                         else "**thử nghiệm tạm thời; chưa hoàn tất đối chiếu độc lập bởi hai người**."), "",
             "| Mode | N | EX đầu | EX cuối | Parse đầu/cuối | Chưa kiểm cú pháp đầu/cuối | Cứu / sửa sai | Latency TB / p95 (s) | Gọi LLM logic / thực |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for mode, s in summary["modes"].items():
        lines.append("| %s | %d | %s | %s | %d / %d | %d / %d | %d / %d | %.3f / %.3f | %d / %d |" % (
            mode, s["total"], pct(s["initial_ex"]), pct(s["ex"]), s["initial_parse_errors"], s["final_parse_errors"],
            s["initial_syntax_unassessed"], s["final_syntax_unassessed"],
            s["rescued"], s["corrupted"], s["latency_mean_seconds"], s["latency_p95_seconds"],
            s["logical_model_calls"], s["physical_model_calls"]))
    lines += ["", "| Mode | L1 | L2 | L3 | L4 | L5 | Empty EX | Nonempty EX | Đúng cả unit |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for mode, s in summary["modes"].items():
        vals = [pct(s["by_level"][level]["ex"]) if level in s["by_level"] else "—" for level in ("L1", "L2", "L3", "L4", "L5")]
        for key in ("empty", "nonempty"):
            subset = s["by_gold_result"][key]
            vals.append("%s (%d)" % (pct(subset["ex"]) if subset["ex"] is not None else "—", subset["total"]))
        vals.append(str(s["answer_matched_with_unit"]))
        lines.append("| %s | %s |" % (mode, " | ".join(vals)))
    lines += ["", "EX so nhãn (bỏ __name__) và giá trị với dung sai max(epsilon_abs, 1% giá trị gold).",
              "Parse error chỉ tính lỗi cú pháp do Prometheus xác nhận; schema rejection không tự bị coi là parse error.",
              "Số ứng viên chưa tới API để kiểm tra cú pháp được ghi riêng trong summary.",
              "Tỷ lệ parse error thấp khi nhiều ứng viên bị chặn trước API không chứng minh cú pháp tốt hơn.",
              "B3 và Full chia sẻ ứng viên đầu; latency logic của cả hai vẫn tính thời gian sinh ban đầu.",
              "Latency có thể gồm nạp model, cache prompt và ảnh hưởng thứ tự chạy; đây là một lần chạy, không phải so tốc độ đã lặp có kiểm soát.",
              "Empty/zero được giữ nguyên. EX không chứng minh đã phát hiện CRC hay tạo lỗi SNMP dương.",
              "Không dùng kết quả test để sửa prompt trong cùng một thí nghiệm.", "",
              "Config SHA256: `%s`." % summary["config_sha256"], ""]
    path = directory / "REPORT.md"
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(report(args.directory))
