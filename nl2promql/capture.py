"""Load and verify a frozen lab capture without copying its potentially large TSDB."""
from pathlib import Path

from .common import file_hash, read_json, timestamp
from .schema import SchemaRegistry


def load_capture(directory):
    root = Path(directory).expanduser().resolve()
    manifest_path, schema_path = root / "manifest.json", root / "schema.json"
    if not root.is_dir() or not manifest_path.is_file() or not schema_path.is_file():
        raise ValueError("Capture directory must contain manifest.json and schema.json")
    manifest = read_json(manifest_path)
    if manifest.get("status") != "complete" or not manifest.get("checks_passed"):
        raise ValueError("Capture must have status=complete and checks_passed=true")
    expected = manifest.get("files_sha256", {}).get("schema.json")
    if not expected or file_hash(schema_path) != expected:
        raise ValueError("Capture schema hash does not match its manifest")
    registry = SchemaRegistry.load(schema_path)
    if not registry.frozen or not registry.series or not registry.available():
        raise ValueError("Capture schema has no frozen series inventory")
    if "eval_time" not in manifest:
        raise ValueError("Capture is missing its fixed eval_time")
    evaluation_time = timestamp(manifest["eval_time"])
    if not manifest.get("start_time", 0) <= evaluation_time <= manifest.get("end_time", evaluation_time):
        raise ValueError("Capture eval_time is outside its data window")
    if manifest.get("capture_format", 1) >= 2:
        for name in ("series.jsonl", "coverage.json", "checks.json", "reference_result.json"):
            if not (root / name).is_file() or name not in manifest.get("files_sha256", {}):
                raise ValueError("Capture is missing required data/provenance: " + name)
    return registry, manifest
