"""Apps staan als map met docker-compose.yml en app.json."""
import shutil
from ..core import paths, store, validate

PREVIOUS = "docker-compose.vorige.yml"


def folder(name):
    return paths.apps() / validate.check("app", name)


def compose_file(name):
    return folder(name) / "docker-compose.yml"


def names():
    if not paths.apps().is_dir():
        return []
    return sorted(d.name for d in paths.apps().iterdir() if (d / "docker-compose.yml").is_file())


def exists(name):
    return compose_file(name).is_file()


def read(name):
    return compose_file(name).read_text()


def meta(name):
    return store.read_json(folder(name) / "app.json", {})


def set_meta(name, **changes):
    value = meta(name)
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
