"""Pure telemetry conversions; missing measurements are never invented."""
from dataclasses import asdict, dataclass
import math
from pathlib import Path
import re

from .common import ROOT, load_json

CATALOG = load_json(ROOT / "catalog" / "metrics.json")
DEFINITIONS = {item["name"]: item for item in CATALOG["metrics"]}


@dataclass
class Sample:
    name: str
    labels: dict
    value: float

    def as_dict(self):
        return asdict(self)


def interface_samples(item, link, qdiscs):
    if link["ifname"] != item["ifName"]:
        raise ValueError("Interface inventory mismatch")
    labels = {"device": item["device"], "ifName": item["ifName"], "ifIndex": str(link["ifindex"])}
    stats = link.get("stats64", link.get("stats"))
    if stats is None:
        raise ValueError("Kernel returned no interface counters")
    fields = {
        "ifHCInOctets": ("rx", "bytes"), "ifHCOutOctets": ("tx", "bytes"),
        "ifInErrors": ("rx", "errors"), "ifOutErrors": ("tx", "errors"),
        "ifInDiscards": ("rx", "dropped"), "ifOutDiscards": ("tx", "dropped"),
    }
    samples = [Sample(name, labels, stats[direction][key]) for name, (direction, key) in fields.items()]
    states = {"UP": 1, "DOWN": 2, "TESTING": 3, "UNKNOWN": 4, "DORMANT": 5, "NOTPRESENT": 6, "LOWERLAYERDOWN": 7}
    samples.extend([
        Sample("ifOperStatus", labels, states.get(link.get("operstate", "UNKNOWN").upper(), 4)),
        Sample("ifAdminStatus", labels, 1 if "UP" in link.get("flags", []) else 2),
        Sample("ifHighSpeed", labels, item["mbps"]),
        Sample("ifInfo", {**labels, "peer_device": item["peer_device"], "peer_ifName": item["peer_ifName"]}, 1),
    ])
    # Never sum child qdiscs: that could double-count a packet dropped by a hierarchy.
    for qdisc in qdiscs:
        if qdisc.get("root") is True and "drops" in qdisc:
            samples.append(Sample("lab_qdisc_drops_total", labels, qdisc["drops"]))
            break
    return samples


def parse_ping(output):
    counts = re.search(r"(\d+) packets transmitted,\s*(\d+) (?:packets )?received", output)
    if not counts or int(counts[1]) <= 0:
        raise ValueError("Unrecognized ping output; cannot infer packet loss")
    sent, received = map(int, counts.groups())
    result = {"loss_ratio": (sent - received) / sent, "success": int(received > 0)}
    average = re.search(r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = [\d.]+/([\d.]+)/", output)
    if average:
        result["rtt_seconds"] = float(average[1]) / 1000
    elif received:
        raise ValueError("Replies reported but average RTT is missing")
    return result


def container_samples(root=Path("/sys/fs/cgroup")):
    root = Path(root)
    labels = {"scope": "lab_container"}
    samples = []
    cpu = root / "cpu.stat"
    if cpu.exists():
        fields = dict(line.split() for line in cpu.read_text().splitlines())
        if "usage_usec" in fields:
            samples.append(Sample("lab_container_cpu_usage_seconds_total", labels, int(fields["usage_usec"]) / 1e6))
    else:
        cpu = root / "cpuacct" / "cpuacct.usage"
        if cpu.exists():
            samples.append(Sample("lab_container_cpu_usage_seconds_total", labels, int(cpu.read_text()) / 1e9))
    for name, modern, legacy in (
        ("lab_container_memory_usage_bytes", "memory.current", "memory/memory.usage_in_bytes"),
        ("lab_container_memory_limit_bytes", "memory.max", "memory/memory.limit_in_bytes"),
    ):
        path = root / modern
        if not path.exists():
            path = root / legacy
        if path.exists():
            value = path.read_text().strip()
            if value != "max" and int(value) < 2 ** 60:
                samples.append(Sample(name, labels, int(value)))
    return samples


def escape(value):
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render(samples):
    lines, seen, series = [], set(), set()
    for sample in sorted(samples, key=lambda s: (s.name, sorted(s.labels.items()))):
        spec = DEFINITIONS[sample.name]
        if set(sample.labels) != set(spec["labels"]):
            raise ValueError("Unexpected labels for " + sample.name)
        if not math.isfinite(sample.value):
            raise ValueError("Non-finite telemetry for " + sample.name)
        key = (sample.name, tuple(sorted(sample.labels.items())))
        if key in series:
            raise ValueError("Duplicate series: " + str(key))
        series.add(key)
        if sample.name not in seen:
            lines.extend(["# HELP " + sample.name + " " + spec["description"], "# TYPE " + sample.name + " " + spec["type"]])
            seen.add(sample.name)
        labels = ",".join(key + '="' + escape(value) + '"' for key, value in sorted(sample.labels.items()))
        suffix = "{" + labels + "}" if labels else ""
        lines.append(sample.name + suffix + " " + str(sample.value))
    return "\n".join(lines) + "\n"
