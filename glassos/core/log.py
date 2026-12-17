"""Logboek: wat glassOS en de server deden."""
import json
import threading
import time
from . import paths

_lock = threading.Lock()
LIMIT = 2_000_000


def add(kind, message, level="info"):
    entry = {"tijd": time.time(), "soort": kind, "tekst": message, "niveau": level}
    path = paths.data() / "logboek.jsonl"
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LIMIT:
            path.replace(path.with_suffix(".1"))
        with path.open("a") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def error(kind, message):
    add(kind, message, "fout")


def read(limit=1000):
    lines = []
    for name in ("logboek.1", "logboek.jsonl"):
        path = paths.data() / name
        if path.exists():
            lines += path.read_text(errors="replace").splitlines()
    entries = []
    for line in reversed(lines[-limit:]):
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries
