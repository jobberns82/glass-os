"""Gewone JSON-bestanden, atomisch geschreven."""
import json
import os
import tempfile
import threading
from . import paths

_lock = threading.RLock()


def write_atomic(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def write_json(path, value, mode=0o644):
    write_atomic(path, json.dumps(value, indent=2, ensure_ascii=False), mode)


def config():
    return read_json(paths.etc() / "config.json", {})


def set_config(**changes):
    with _lock:
        value = config()
        value.update(changes)
        write_json(paths.etc() / "config.json", value)
        return value
