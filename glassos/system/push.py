"""Meldingen in de browser (web push, RFC 8030, 8291 en 8292). Alleen bij echte problemen."""
import base64
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from . import warnings
from ..core import log, paths, store
from ..core.errors import Fout

SUBJECT = "https://github.com/jobberns82/glass-os"
SERVICES = ("googleapis.com", "push.apple.com", "mozilla.com", "windows.com")  # alleen de pushdiensten van de browsers
MAX_DEVICES = 10
PERSIST = 300           # een probleem moet zo lang (seconden) aanhouden
PAUSE = 15 * 60         # hooguit één bericht per kwartier
REPEAT = 6 * 3600       # hetzelfde probleem hooguit één keer per 6 uur
QUIET = (23, 7)         # 's nachts niets; daarna één bericht met wat nog speelt
_seen, _state = {}, {"last": 0, "check": 0}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _file():
    return paths.data() / "push.json"


def _load():
    return store.read_json(_file(), {})


def _save(value):
    store.write_json(_file(), value, 0o600)  # bevat de privésleutel en de apparaten


def _point(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def vapid():
    """De sleutel waarmee glassOS zich bij de pushdienst bekendmaakt; wordt eenmalig gemaakt."""
    with store.lock:
        data = _load()
        if not data.get("private"):
            key = ec.generate_private_key(ec.SECP256R1())
            data["private"] = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()).decode()
            _save(data)
        key = serialization.load_pem_private_key(data["private"].encode(), None)
        return key, b64(_point(key))


def encrypt(payload, p256dh, auth, private=None, salt=None):
    """aes128gcm volgens RFC 8291. De laatste twee parameters zijn alleen voor de test met het voorbeeld uit de RFC."""
    ua = unb64(p256dh)
    sender = private or ec.generate_private_key(ec.SECP256R1())
    sender_point = _point(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua))
    secret = HKDF(hashes.SHA256(), 32, unb64(auth), b"WebPush: info\0" + ua + sender_point).derive(shared)
    salt = salt or os.urandom(16)
    key = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(secret)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(secret)
    body = AESGCM(key).encrypt(nonce, payload + b"\2", None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(sender_point)]) + sender_point + body


def _token(endpoint, key):
    url = urlparse(endpoint)
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = b64(json.dumps({"aud": f"{url.scheme}://{url.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": SUBJECT}).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{claims}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def check_endpoint(endpoint):
    url = urlparse(str(endpoint))
    host = url.hostname or ""
    if url.scheme != "https" or not any(host == s or host.endswith("." + s) for s in SERVICES):
        raise Fout("Dit adres hoort niet bij een pushdienst van een browser")
    return str(endpoint)


def subscribe(endpoint, p256dh, auth):
    check_endpoint(endpoint)
    try:
        if len(unb64(p256dh)) != 65 or len(unb64(auth)) != 16:
            raise ValueError
    except ValueError:
        raise Fout("Ongeldige koppeling met de browser") from None
    with store.lock:
        data = _load()
        devices = [d for d in data.get("devices", []) if d["endpoint"] != endpoint]
        devices.append({"endpoint": endpoint, "p256dh": p256dh, "auth": auth})
        data["devices"] = devices[-MAX_DEVICES:]
        _save(data)
    vapid()
    log.add("meldingen", "Meldingen aangezet op een apparaat")


def unsubscribe(endpoint):
    with store.lock:
        data = _load()
        data["devices"] = [d for d in data.get("devices", []) if d["endpoint"] != endpoint]
        _save(data)


def devices():
    return len(_load().get("devices", []))


def _post(device, payload, key):
    request = urllib.request.Request(device["endpoint"], encrypt(payload, device["p256dh"], device["auth"]), method="POST", headers={
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "normal",
        "Authorization": f"vapid t={_token(device['endpoint'], key)}, k={b64(_point(key))}"})
    try:
        urllib.request.urlopen(request, timeout=15).close()
        return True
    except urllib.error.HTTPError as error:
        if error.code in (404, 410):  # het apparaat is niet meer geabonneerd
            unsubscribe(device["endpoint"])
        else:
            log.error("meldingen", f"De pushdienst weigerde een melding ({error.code})")
    except OSError as error:
        log.error("meldingen", f"Melding versturen mislukt: {error.__class__.__name__}")
    return False


def send(title, text):
    """Naar alle apparaten. Geeft het aantal terug dat de pushdienst aannam."""
    key = vapid()[0]
    payload = json.dumps({"title": title, "body": text}, ensure_ascii=False).encode()
    return sum(_post(d, payload, key) for d in _load().get("devices", []))


def quiet(hour):
    return hour >= QUIET[0] or hour < QUIET[1]


def pending(found, now, hour, sent):
    """Welke problemen nu gemeld mogen worden. Dit zijn de regels tegen een stortvloed aan meldingen."""
    for text in list(_seen):
        if text not in found:
            del _seen[text]
    for text in found:
        _seen.setdefault(text, now)
    if quiet(hour) or now - _state["last"] < PAUSE:
        return []
    return [t for t in found if now - _seen[t] >= PERSIST and now - sent.get(t, 0) >= REPEAT]


def tick(now=None, hour=None):
    """Elke minuut vanuit de bewaking. Doet niets zolang er geen apparaten zijn."""
    now = now or time.time()
    if now - _state["check"] < 60 or not devices():
        return
    _state["check"] = now
    data = _load()
    found = [w["tekst"] for w in warnings.current()]
    due = pending(found, now, time.localtime(now).tm_hour if hour is None else hour, data.get("sent", {}))
    if not due:
        return
    text = due[0] if len(due) == 1 else f"{len(due)} meldingen: " + "; ".join(due)
    if send("glassOS", text):
        _state["last"] = now
        with store.lock:
            data = _load()
            data["sent"] = {**{t: s for t, s in data.get("sent", {}).items() if now - s < REPEAT}, **{t: now for t in due}}
            _save(data)
