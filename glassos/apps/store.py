"""Apps staan als map met docker-compose.yml en app.json."""
import shutil
import time
from ..core import paths, store, validate
from ..core.errors import Fout

PREVIOUS = "docker-compose.vorige.yml"
LOGO_LIMIT = 3 * 1024 * 1024
TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif",
         b"RIFF": "image/webp", b"<svg": "image/svg+xml", b"<?xm": "image/svg+xml"}


def folder(name):
    return paths.apps() / validate.check("app", name)


def compose_file(name):
    return folder(name) / "docker-compose.yml"


def names():
    """Apps in de volgorde die de gebruiker koos; nieuwe apps achteraan, op naam."""
    if not paths.apps().is_dir():
        return []
    found = sorted(d.name for d in paths.apps().iterdir() if (d / "docker-compose.yml").is_file())
    order = {name: i for i, name in enumerate(store.config().get("app_volgorde", []))}
    return sorted(found, key=lambda name: order.get(name, len(order)))


def set_order(wanted):
    known = set(names())
    store.set_config(app_volgorde=[n for n in dict.fromkeys(str(x) for x in wanted) if n in known])


def exists(name):
    return compose_file(name).is_file()


def read(name):
    return compose_file(name).read_text()


def meta(name):
    return store.read_json(folder(name) / "app.json", {})


def set_meta(name, **changes):
    with store.lock:
        if not exists(name):  # intussen verwijderd: geen lege map achterlaten
            return {}
        value = store.read_for_change(folder(name) / "app.json", {})
        value.update(changes)
        store.write_json(folder(name) / "app.json", value)
        return value


def save(name, text):
    target = compose_file(name)
    if target.exists() and target.read_text() != text:
        shutil.copy2(target, target.parent / PREVIOUS)
    store.write_atomic(target, text, 0o600)


def delete(name):
    shutil.rmtree(folder(name))


def logo_type(data):
    return next((kind for start, kind in TYPES.items() if data.startswith(start)), None)


def save_logo(name, data):
    if len(data) > LOGO_LIMIT:
        raise Fout("Het logo is groter dan 3 MB")
    if not logo_type(data):
        raise Fout("Gebruik een PNG, JPG, GIF, WebP of SVG als logo")
    (folder(name) / "logo").write_bytes(data)
    set_meta(name, logo=max(int(time.time()), meta(name).get("logo", 0) + 1))  # uniek, want de browser bewaart het logo op dit nummer
