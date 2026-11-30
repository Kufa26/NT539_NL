"""Shared JSON, provenance and time utilities."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import unicodedata

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalize(text):
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def timestamp(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        text = str(value).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            raise ValueError("Time must include a timezone, e.g. 2026-11-30T10:00:00Z")
        result = parsed.timestamp()
    if not math.isfinite(result) or not 0 <= result <= 253402300799:
        raise ValueError("Time must be a finite Unix timestamp between 1970 and 9999")
    return result


def utc(value):
    return datetime.fromtimestamp(timestamp(value), timezone.utc).isoformat()
