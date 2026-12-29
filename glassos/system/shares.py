"""SMB-shares. Bestaande bestanden worden nooit ongevraagd aangepast."""
import os
import pwd
import shutil
from . import users
from ..apps import appdata
from ..core import log, paths, run, store, validate
from ..core.errors import Fout

INCLUDE = "include = /etc/samba/glassos.conf"
ALLOWED = ("/mnt/", "/media/", "/srv/", "/home/")


def _file():
    return paths.etc() / "shares.json"


def listing():
    return store.read_json(_file(), [])


def installed():
    return paths.DEV or bool(shutil.which("smbd"))


def visible():
    """Samba kondigt de shares zelf aan via avahi (Mac); wsdd2 doet dat voor Windows."""
    return paths.DEV or all(shutil.which(name) for name in ("avahi-daemon", "wsdd2"))


def check_path(path):
    path = os.path.normpath(str(path))
    base = paths.p(path)
    real = os.path.realpath(base)
    root = os.path.realpath(paths.ROOT)
    visible = "/" + os.path.relpath(real, root)
    if not (visible + "/").startswith(ALLOWED) or visible.count("/") < 2 or not base.is_dir():
        raise Fout("Kies een schijf of map onder /mnt, /media, /srv of /home")
    if not path.isprintable() or "%" in path:
        raise Fout("Deze mapnaam kan niet worden gedeeld")
    return path


def inspect(path, writers):
    """Wie is nu eigenaar, en moet er iets gebeuren om te kunnen schrijven?"""
    path = check_path(path)
    info = os.stat(paths.p(path))
    try:
        owner = pwd.getpwuid(info.st_uid).pw_name
    except KeyError:
        owner = str(info.st_uid)
    empty = not any(paths.p(path).iterdir())
    system_owned = info.st_uid < 1000
    if is_appdata(path):
        return {"owner": owner, "uid": info.st_uid, "empty": empty, "warning": "",
                "note": "Dit is de appdata. Schrijvers werken als root, zodat de apps blijven werken."}
    return {"owner": owner, "uid": info.st_uid, "empty": empty, "note": "", "warning": (
        f"Eigenaar: {owner}. Geen schrijftoegang voor deze share."
        if writers and system_owned and not empty else "")}


def config(shares):
    blocks = []
    for share in shares:
        everyone = share["read"] + share["write"]
        owner = share.get("owner")
        lines = [f"[{share['name']}]", f"   path = {paths.p(share['path'])}", "   browseable = yes",
                 f"   valid users = {' '.join(everyone)}", "   read only = yes",
                 f"   write list = {' '.join(share['write'])}", "   create mask = 0664",
                 "   directory mask = 0775"]
        if owner:  # iedereen werkt als de eigenaar van de map: nooit rechtenproblemen
            lines.append(f"   force user = {owner}")
        blocks.append("\n".join(lines))
    return "# Beheerd door glassOS\n" + "\n\n".join(blocks) + "\n"


def apply(shares):
    conf = paths.p("/etc/samba/glassos.conf")
    main = paths.p("/etc/samba/smb.conf")
    before = conf.read_text() if conf.exists() else ""
    store.write_atomic(conf, config(shares))
    text = main.read_text() if main.exists() else "[global]\n"
    if INCLUDE not in text.splitlines():
        store.write_atomic(main, text.rstrip("\n") + f"\n\n{INCLUDE}\n")
    try:
        run.must(["testparm", "-s", str(main)], "Samba keurt de instellingen af")
    except Fout:  # anders start Samba na een herstart van de server niet meer
        store.write_atomic(conf, before)
        raise
    run.must(["systemctl", "reload-or-restart", "smbd"], "Samba herstarten mislukt")
    store.write_json(_file(), shares)


def appdata_path():
    """Het pad van de appdata zoals de server het ziet, of leeg als die map er nog niet is."""
    root = appdata.root()
    return "/" + os.path.relpath(root, paths.ROOT) if root.is_dir() else ""


def is_appdata(path):
    """De appdata van de apps: daar mag de eigenaar nooit veranderen, want de containers werken als root."""
    real = os.path.realpath(paths.p(path))
    root = os.path.realpath(appdata.root())
    return real == root or real.startswith(root + os.sep)


def _current():
    """De lijst om te wijzigen: is die onleesbaar, dan stopt het, anders zouden alle andere shares verdwijnen."""
    return store.read_for_change(_file(), [])


def _entry(name, path, read, write, take_ownership):
    """Controleert één share en geeft de regel terug. Wijzigt de eigenaar van een map pas hier, na alle controles."""
    name = validate.check("share", str(name).strip())
    if name.lower() in ("global", "homes", "printers", "print$"):
        raise Fout("Deze sharenaam is gereserveerd")
    path = check_path(path)
    write = sorted(set(write))
    read = sorted(set(read) - set(write))
    if not read and not write:
        raise Fout("Kies minstens één gebruiker")
    for user in read + write:
        users.get(user)
    state = inspect(path, write)
    if is_appdata(path):
        owner, claim = ("root" if write else ""), None  # schrijvers werken als root, net als de apps
    else:
        owner = state["owner"] if state["uid"] >= 1000 else ""
        claim = write[0] if state["uid"] < 1000 and write and (state["empty"] or take_ownership) else None
        owner = claim or owner
    return {"name": name, "path": path, "read": read, "write": write, "owner": owner}, claim


def _store(entries, current):
    """Eén controle en één herstart van Samba voor alle shares samen."""
    if not installed():
        raise Fout("Samba is nog niet geïnstalleerd")
    names = {e["name"].lower() for e, _ in entries}
    kept = [s for s in current if s["name"].lower() not in names]
    for entry, claim in entries:
        if claim:
            user = pwd.getpwnam(claim)
            chown_tree(paths.p(entry["path"]), user.pw_uid, user.pw_gid)
    apply(sorted(kept + [e for e, _ in entries], key=lambda s: s["name"].lower()))
    for entry, _ in entries:
        log.add("share", f"{entry['name']} opgeslagen ({entry['path']})")


def save(name, path, read, write, take_ownership=False, new=True):
    current = _current()
    entry, claim = _entry(name, path, read, write, take_ownership)
    if new and any(s["name"].lower() == entry["name"].lower() for s in current):
        raise Fout("Er bestaat al een share met deze naam")
    _store([(entry, claim)], current)


def save_many(folders, read, write, take_ownership=False):
    """Meerdere mappen tegelijk delen: één share per map, met de mapnaam als sharenaam. Alles of niets."""
    if not folders:
        raise Fout("Kies minstens één map")
    current = _current()
    taken = {s["name"].lower() for s in current}
    entries = []
    for folder in folders:
        entry, claim = _entry(os.path.basename(os.path.normpath(str(folder))), folder, read, write, take_ownership)
        if entry["name"].lower() in taken or entry["name"].lower() in {e["name"].lower() for e, _ in entries}:
            raise Fout(f"Er bestaat al een share met de naam {entry['name']}")
        entries.append((entry, claim))
    _store(entries, current)


def chown_tree(path, uid, gid):
    device = os.lstat(path).st_dev
    for base, folders, files in os.walk(path):
        folders[:] = [f for f in folders if os.lstat(os.path.join(base, f)).st_dev == device]
        for item in [base] + [os.path.join(base, f) for f in files]:
            os.lchown(item, uid, gid)


def delete(name):
    apply([s for s in _current() if s["name"] != name])
    log.add("share", f"{name} verwijderd (bestanden blijven staan)")


def set_password(user, password):
    users.get(user)
    if not installed():
        raise Fout("Samba is nog niet geïnstalleerd")
    if len(password) < 6 or "\n" in password:
        raise Fout("Kies een wachtwoord van minstens 6 tekens")
    run.must(["smbpasswd", "-s", "-a", user], "Samba-wachtwoord instellen mislukt",
             input=f"{password}\n{password}\n")


def samba_users():
    result = run.run(["pdbedit", "-L"])
    return [l.split(":")[0] for l in result.out.splitlines() if ":" in l] if result.ok else []
