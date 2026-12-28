"""Eigenaar van appdata gelijkzetten met PUID:PGID. Nooit chmod 777."""
import os
import stat
from pathlib import Path
from ..compose import model, variables as var, yamltext as y

FILE_SUFFIXES = {".yml", ".yaml", ".json", ".conf", ".ini", ".toml", ".xml", ".db", ".sqlite", ".env"}


def chown(path, uid, gid):
    os.lchown(path, uid, gid)


def _number(value, default=None):
    value = value.strip()
    return int(value) if value.isdigit() else default


def _env(node, env):
    rows = model.env_rows(y.get(node, "environment"))
    result = {}
    for row in rows:
        if row["kind"] == "bare":
            result[row["key"]] = env.get(row["key"], "")
        else:
            result[row["key"]] = var.interpolate(row["value"], env)
    return result


def identity(node, env):
    """(uid, gid) als de service PUID/PGID opgeeft, anders None."""
    values = _env(node, env)
    if "PUID" not in values and "PGID" not in values:
        return None
    return _number(values.get("PUID", ""), 1000), _number(values.get("PGID", ""), 1000)


def user_of(text):
    """'472' of '1000:100' uit user: of de image; namen en root tellen niet."""
    uid, _, gid = text.partition(":")
    if not uid.isdigit() or int(uid) == 0:
        return None
    return int(uid), _number(gid, int(uid))


def mounts(text, env):
    """[(service-node, image, hostpad)] voor alle bind-mounts."""
    root = y.parse(text)
    services = y.get(root, "services") if root else None
    result = []
    for _, node in services.value if isinstance(services, y.Map) else []:
        volumes = y.get(node, "volumes")
        for item in volumes.value if isinstance(volumes, y.Seq) else []:
            host = var.interpolate(model.volume_row(item)["host"], env)
            if host.startswith("/"):
                result.append((node, var.interpolate(y.string(y.get(node, "image")), env), host))
    return result


def inside(path, base):
    """Ligt het echte pad onder base (en is het niet base zelf)?"""
    real, root = os.path.realpath(path), os.path.realpath(base)
    return real != root and real.startswith(root + os.sep)


def _make(path, uid, gid, base):
    missing = []
    current = Path(path)
    while not current.exists() and inside(current, base):
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        directory.mkdir(exist_ok=True)
        chown(directory, uid, gid)
    return len(missing)


def _fix(path, uid, gid, skip):
    """Loopt de map door zonder snelkoppelingen te volgen. Een draaiende app mag intussen bestanden weghalen."""
    changed = 0
    folder, name = os.path.split(os.path.normpath(path))
    stack = [os.path.join(os.path.realpath(folder), name)]  # echte paden, dus rechtstreeks te vergelijken met skip
    while stack:
        current = stack.pop()
        try:
            info = os.lstat(current)
            if info.st_uid != uid or info.st_gid != gid:
                chown(current, uid, gid)
                changed += 1
            if stat.S_ISDIR(info.st_mode):
                with os.scandir(current) as entries:
                    stack += [e.path for e in entries if e.path not in skip]
        except FileNotFoundError:
            continue
    return changed


def writable(path, uid, gid):
    info = os.stat(path)
    return bool((info.st_uid == uid and info.st_mode & 0o200) or (info.st_gid == gid and info.st_mode & 0o020)
                or info.st_mode & 0o002)


def blocked(item):
    """Kan de app nog steeds niet in deze map schrijven? Wordt telkens opnieuw bekeken, dus een oude uitslag blijft niet staan."""
    try:
        return not writable(item["pad"], item["uid"], item["gid"])
    except OSError:
        return False  # de map is weg of de schijf is los: dat meldt glassOS elders


def create_missing(path, uid, gid, bases):
    """Een map buiten de appdata die nog niet bestaat: meteen met de juiste eigenaar maken."""
    base = next((b for b in bases if inside(path, b)), None)
    return _make(path, uid, gid, base) if base else 0


def apply(text, env, appdata, image_user=lambda image: "", others=(), bases=()):
    """Zet de rechten goed. Geeft (aantal aangepast, meldingen, paden buiten appdata)."""
    Path(appdata).mkdir(parents=True, exist_ok=True)
    targets, outside = {}, []
    for node, image, host in mounts(text, env):
        owner = identity(node, env)
        if not inside(host, appdata):
            if owner and os.path.realpath(host) != os.path.realpath(appdata):
                if os.path.isdir(host):
                    if not writable(host, *owner):
                        outside.append({"pad": host, "uid": owner[0], "gid": owner[1]})
                elif not os.path.exists(host):
                    try:
                        create_missing(host, *owner, bases)
                    except OSError:
                        pass  # Docker meldt het zelf als de map niet te maken is
            continue
        fix = owner is not None
        if not owner:
            owner = user_of(y.string(y.get(node, "user"))) or (None if os.path.exists(host) else user_of(image_user(image)))
        if owner:
            targets.setdefault(os.path.normpath(host), (owner, fix))
    changed, notes = 0, []
    for host in sorted(targets, key=len):
        (uid, gid), fix = targets[host]
        skip = {os.path.realpath(o) for o in list(targets) + list(others) if o != host}
        try:
            folder = os.path.dirname(host) if os.path.splitext(host)[1].lower() in FILE_SUFFIXES else host
            changed += _make(folder, uid, gid, appdata)
            if fix and os.path.exists(host):
                changed += _fix(host, uid, gid, skip)
        except OSError as error:
            notes.append(f"De eigenaar van {host} kon niet worden aangepast ({error.strerror}). "
                         "Gebruik voor appdata een schijf met ext4. De app is wel gestart.")
    return changed, notes, outside


def give(path, uid, gid):
    """Alleen op verzoek: een map buiten appdata aan een gebruiker geven."""
    return _fix(os.path.realpath(path), uid, gid, set())
