from contextlib import contextmanager
from pathlib import Path
import shutil
import uuid

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def test_directory():
    base = ROOT / ".test-tmp"
    base.mkdir(exist_ok=True)
    directory = base / ("case-" + uuid.uuid4().hex)
    directory.mkdir()
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)
