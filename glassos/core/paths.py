"""Alle paden op één plek. GLASSOS_ROOT verplaatst alles (ontwikkeling en tests)."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("GLASSOS_ROOT", "/"))
DEV = os.environ.get("GLASSOS_DEV") == "1"
CODE = Path(__file__).resolve().parents[2]


def p(path):
    return ROOT / str(path).lstrip("/")


def etc():
    return p("/etc/glassos")


def data():
    return p("/var/lib/glassos")


def apps():
    return data() / "apps"


def packages():
    return data() / "pakketten"


def web():
    return CODE / "web"


def version():
    return (CODE / "VERSIE").read_text().strip()
