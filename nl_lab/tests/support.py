"""Workspace-local scratch directories, also usable by restricted Windows runners."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import uuid


@contextmanager
def test_directory():
    root = (Path(__file__).resolve().parents[1] / "runtime" / "test-work").resolve()
    folder = root / uuid.uuid4().hex
    folder.mkdir(parents=True)
    try:
        yield str(folder)
    finally:
        if folder.resolve().parent != root:
            raise RuntimeError("Scratch path escaped the test directory")
        shutil.rmtree(folder)

