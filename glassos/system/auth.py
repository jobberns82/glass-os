"""Inloggen en sessies."""
import hashlib
import secrets
import threading
import time
from . import pam, users
from ..core import log, paths, store
from ..core.errors import Fout

LIFETIME = 30 * 86400
_failures = {}
_lock = threading.Lock()


def _file():
    return paths.data() / "sessies.json"


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def verify(name, password):
    """Alleen gewone accounts (uid >= 1000) met een wachtwoord."""
    if not password or name not in [u["name"] for u in users.listing()]:
        return False
    if paths.DEV:
        return password == "glassos"
    return pam.check(name, password)


def throttle(address):
    count, stamp = _failures.get(address, (0, 0))
    if count >= 5 and time.time() - stamp < 60:
        raise Fout("Te veel pogingen. Wacht een minuut.", 429)


def checked(name, password, address):
    throttle(address)
    if not verify(name, password):
        with _lock:
            now = time.time()
            for old in [a for a, (_, stamp) in _failures.items() if now - stamp > 3600]:
                del _failures[old]
            _failures[address] = (_failures.get(address, (0, 0))[0] + 1, now)
        log.error("login", f"Mislukte inlogpoging voor {name[:32]!r} vanaf {address}")
        raise Fout("Gebruikersnaam of wachtwoord klopt niet", 401)
    _failures.pop(address, None)


def login(name, password, address):
    checked(name, password, address)
    token = secrets.token_urlsafe(32)
    with _lock:
        sessions = {k: v for k, v in store.read_json(_file(), {}).items() if v["tot"] > time.time()}
        sessions[_hash(token)] = {"user": name, "tot": time.time() + LIFETIME}
        store.write_json(_file(), sessions, 0o600)
    log.add("login", f"{name} ingelogd vanaf {address}")
    return token


def user(token):
    session = store.read_json(_file(), {}).get(_hash(token or ""))
    if not session or session["tot"] < time.time():
        return None
    return session["user"]


def end_sessions(name, keep=""):
    """Na een nieuw wachtwoord of het verwijderen van een account: andere sessies van die gebruiker vervallen."""
    with _lock:
        sessions = store.read_json(_file(), {})
        kept = {k: v for k, v in sessions.items() if v["user"] != name or k == _hash(keep)}
        if kept != sessions:
            store.write_json(_file(), kept, 0o600)


def logout(token):
    with _lock:
        sessions = store.read_json(_file(), {})
        sessions.pop(_hash(token or ""), None)
        store.write_json(_file(), sessions, 0o600)
