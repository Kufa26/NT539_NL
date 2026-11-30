import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time


ROOT = Path(__file__).resolve().parents[1]


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def json_logger(name, path):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = RotatingFileHandler(
        path, maxBytes=int(os.getenv("LAB_LOG_BYTES", 33554432)),
        backupCount=int(os.getenv("LAB_LOG_BACKUPS", 8)), encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger


def event(logger, kind, **fields):
    value = {"timestamp": time.time(), "event": kind, **fields}
    logger.info(json.dumps(value, ensure_ascii=False))
    return value

