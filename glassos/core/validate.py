import re
from .errors import Fout

_PATTERNS = {
    "app": r"[a-z0-9][a-z0-9_-]{0,48}",
    "container": r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}",
    "service": r"[a-zA-Z0-9._-]{1,64}",
    "gebruiker": r"[a-z_][a-z0-9_-]{0,30}",
    "share": r"[^\[\]/\\:*?\"<>|=;,+\x00-\x1f%]{1,60}",
    "apparaat": r"/dev/(sd[a-z]+\d*|nvme\d+n\d+(p\d+)?|vd[a-z]+\d*|mmcblk\d+(p\d+)?)",
    "label": r"[A-Za-z0-9 _.-]{1,16}",
    "versie": r"\d+\.\d+\.\d+",
    "host": r"[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?",
}
_NAMES = {"app": "appnaam", "gebruiker": "gebruikersnaam", "share": "sharenaam", "host": "servernaam"}


def check(kind, value):
    value = str(value if value is not None else "")
    if not re.fullmatch(_PATTERNS[kind], value):
        raise Fout(f"Ongeldige {_NAMES.get(kind, kind)}: {value!r}")
    return value
