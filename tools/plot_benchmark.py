"""Export benchmark EX plots. Matplotlib is optional and not a pipeline dependency."""
import argparse
import hashlib
import json
from pathlib import Path


def plot(directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    directory = Path(directory)
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    modes = list(summary["modes"])
    initial = [summary["modes"][m]["initial_ex"] * 100 for m in modes]
    final = [summary["modes"][m]["ex"] * 100 for m in modes]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), constrained_layout=True)
    positions = list(range(len(modes)))
    axes[0].bar([p - .18 for p in positions], initial, width=.36, label="Initial", color="#98b5e4")
    bars = axes[0].bar([p + .18 for p in positions], final, width=.36, label="Final", color="#205fbb")
    axes[0].bar_label(bars, fmt="%.1f", padding=3, fontsize=8)
    axes[0].set(xticks=positions, xticklabels=modes, ylim=(0, 105), ylabel="Execution accuracy (%)", title="Initial and final EX")
    axes[0].legend(frameon=False)
    levels = ["L1", "L2", "L3", "L4", "L5"]
    for mode in modes:
        axes[1].plot(levels, [summary["modes"][mode]["by_level"].get(l, {}).get("ex", 0) * 100 for l in levels], marker="o", label=mode)
    axes[1].set(ylim=(0, 105), ylabel="Execution accuracy (%)", title="Final EX by question level")
    axes[1].legend(frameon=False, ncol=3, fontsize=8)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=.2)
    label = "Provisional: independent human gold review pending" if not summary["reviewed_test_set"] else "Reviewed test set"
    fig.suptitle("%s | capture %s | N=%d per mode" % (label, summary["capture_id"], summary["total"]), fontsize=11)
    fig.savefig(directory / "execution_accuracy.png", dpi=180)
    fig.savefig(directory / "execution_accuracy.svg")
    svg_path = directory / "execution_accuracy.svg"
    svg_path.write_text(svg_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    plt.close(fig)
    bundle_path = directory / "bundle.json"
    if bundle_path.exists():
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        for name in ("execution_accuracy.png", "execution_accuracy.svg"):
            bundle["files_sha256"][name] = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    plot(parser.parse_args().directory)
