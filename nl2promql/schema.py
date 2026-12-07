"""Read catalog or frozen capture schemas and retrieve Vietnamese metric context."""
from copy import deepcopy
import re

from .common import fingerprint, normalize, read_json

SYNONYMS = {
    "ifHCInOctets": ["toc do nhan", "nhan them", "da nhan", "chieu nhan", "nhan byte"],
    "ifHCOutOctets": ["toc do gui", "gui them", "da gui", "chieu gui", "gui byte"],
    "ifHighSpeed": ["danh dinh", "dung luong", "su dung", "utilization"],
    "ifOperStatus": ["van hanh", "trang thai up", "khong o trang thai up"],
    "ifAdminStatus": ["quan tri", "bi tat", "shutdown"],
    "hrProcessorLoad": ["cpu", "tai bo xu ly", "tai processor"],
    "hrStorageSize": ["storage", "dung luong luu tru"],
    "hrStorageUsed": ["storage da dung", "luu tru da dung"],
    "ifInErrors": ["loi dau vao", "loi nhan"],
    "ifOutErrors": ["loi dau ra", "loi truyen", "loi gui"],
    "ifInDiscards": ["discard dau vao", "goi bi loai dau vao"],
    "ifOutDiscards": ["discard dau ra", "goi bi loai dau ra"],
}


class SchemaRegistry:
    def __init__(self, document):
        self.document = deepcopy(document)
        self.version = str(document.get("schema_version", "unknown"))
        self.digest = fingerprint(document)
        self.frozen = "series" in document or "series_inventory" in document
        self.series = document.get("series", document.get("series_inventory", []))
        if not isinstance(self.series, list) or any(not isinstance(row, dict) for row in self.series):
            raise ValueError("Frozen series inventory must be a list of label objects")
        self.observed_names = {row.get("__name__") for row in self.series}
        self.metrics = {}
        for item in document.get("metrics", []):
            name = item.get("name")
            if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z_:][a-zA-Z0-9_:]*", name):
                raise ValueError("Invalid metric name in schema")
            if name in self.metrics:
                raise ValueError("Duplicate schema metric: " + name)
            if item.get("type") not in {"counter", "gauge", "histogram", "summary", "untyped"}:
                raise ValueError("Invalid type for " + name)
            self.metrics[name] = item
        if not self.metrics:
            raise ValueError("Schema has no metrics")

    @classmethod
    def load(cls, path):
        return cls(read_json(path))

    def available(self):
        return {name: item for name, item in self.metrics.items()
                if item.get("allowed_for_nl", True)
                and (not self.frozen or (name in self.observed_names and item.get("observed_in_capture", item.get("observed", True))))}

    def labels(self, name):
        item = self.metrics[name]
        if self.frozen:
            return {key for row in self.series if row.get("__name__") == name for key in row if key != "__name__"}
        return set(item.get("labels", [])) | set(self.document.get("scrape_labels", [])) | set(item.get("label_values", {}))

    def select(self, question, limit=8):
        if not 1 <= limit <= 100:
            raise ValueError("Schema selection limit must be between 1 and 100")
        query = normalize(question)
        words = set(re.findall(r"\w+", query))
        scored = []
        for name, item in self.available().items():
            phrases = [name, *item.get("aliases_vi", []), *SYNONYMS.get(name, [])]
            score = sum(5 + len(normalize(phrase).split()) for phrase in phrases if normalize(phrase) in query)
            description = normalize(item.get("description_vi", "") + " " + item.get("description", ""))
            score += len(words & set(re.findall(r"\w+", description))) * 0.1
            scored.append((score, name))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        chosen = [name for score, name in scored if score >= 1][:limit]
        if not chosen:
            chosen = [name for _, name in scored[:limit]]
        # Utilization must receive both the numerator and the IF-MIB speed.
        required = []
        if any(term in query for term in ("bo nho", "ram", "physical memory", "storage", "luu tru", "swap")):
            required = ["hrStorageUsed", "hrStorageSize"]
        elif any(term in query for term in ("su dung", "utilization", "dung luong")):
            required = ["ifHighSpeed", "ifHCOutOctets", "ifHCInOctets"]
        for name in reversed(required):
            if name in self.available():
                chosen = [name] + [n for n in chosen if n != name]
        return chosen[:limit]

    def context(self, names=None):
        available = self.available()
        chosen = list(available) if names is None else names
        return {
            "schema_version": self.version,
            "schema_sha256": self.digest,
            "source_kind": "capture" if self.frozen else "catalog_unverified",
            "limitations": self.document.get("limitations", []),
            "status_codes": self.document.get("status_codes", {}),
            "scrape_labels": self.document.get("scrape_labels", []),
            "label_values": self.document.get("label_values", {}),
            "metrics": [{k: value for k, value in available[name].items()
                         if k in {"name", "type", "unit", "description_vi", "scope", "label_values", "allowed_for_nl"}}
                        for name in chosen if name in available],
            "observed_identities": self._identities(chosen),
        }

    def _identities(self, chosen):
        # Compact compound identities prevent inventing R4 eth2 from independent label sets.
        groups = {}
        for row in self.series:
            name = row.get("__name__")
            if name not in chosen:
                continue
            keys = ("device", "ifName", "ifIndex") if "ifName" in row else (("device", "hrDeviceIndex")
                    if "hrDeviceIndex" in row else ("device", "hrStorageIndex", "hrStorageDescr"))
            kind = "interfaces" if "ifName" in row else "processors" if "hrDeviceIndex" in row else "storage"
            groups.setdefault(kind, set()).add(tuple((k, row[k]) for k in keys if k in row))
        return {kind: [dict(v) for v in sorted(values)] for kind, values in sorted(groups.items())}
