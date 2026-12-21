"""Gewone Linux-gebruikers (uid 1000 en hoger)."""
import pwd
import re
from ..core import log, paths, run, validate
from ..core.errors import Fout


def listing():
    """Alleen gewone gebruikers (uid 1000 tot 60000). Daarboven staan accounts van programma's, zoals wsdd2 en libvirt-qemu."""
    return [{"name": u.pw_name, "uid": u.pw_uid, "full": u.pw_gecos.split(",")[0], "home": u.pw_dir}
            for u in pwd.getpwall() if 1000 <= u.pw_uid < 60000]


def get(name):
    validate.check("gebruiker", name)
    for user in listing():
        if user["name"] == name:
            return user
    raise Fout("Deze gebruiker bestaat niet", 404)


def _password(password):
    if len(password) < 6 or "\n" in password or "\r" in password:
        raise Fout("Kies een wachtwoord van minstens 6 tekens")
    return password


def set_password(name, password):
    get(name)
    _password(password)
    run.must(["chpasswd"], "Wachtwoord instellen mislukt", input=f"{name}:{password}\n")


def _full(value):
    if any(c in value for c in ":,=\n\r"):
        raise Fout("De naam mag geen : , = bevatten")
    return value


def create(name, password, full=""):
    validate.check("gebruiker", name)
    _password(password)
    run.must(["useradd", "-m", "-s", "/bin/bash", "-c", _full(full), name], "Gebruiker aanmaken mislukt")
    set_password(name, password)
    log.add("gebruiker", f"{name} aangemaakt")


def change(name, password="", full=None):
    get(name)
    if full is not None:
        run.must(["usermod", "-c", _full(full), name], "Naam wijzigen mislukt")
    if password:
        set_password(name, password)
    log.add("gebruiker", f"{name} gewijzigd")


def delete(name, current, remove_home=False):
    get(name)
    if name == current:
        raise Fout("Je kunt jezelf niet verwijderen")
    run.run(["smbpasswd", "-x", name])
    run.must(["userdel", *(["-r"] if remove_home else []), name], "Verwijderen mislukt")
    log.add("gebruiker", f"{name} verwijderd")


HASH = re.compile(r"\$[0-9a-z]+\$[^:\s]+")


def hashes():
    """{naam: versleuteld wachtwoord} uit /etc/shadow. Nooit het wachtwoord zelf; alleen echte hashes."""
    found = {}
    try:
        lines = paths.p("/etc/shadow").read_text().splitlines()
    except OSError:
        return found
    for line in lines:
        name, _, rest = line.partition(":")
        value = rest.partition(":")[0]
        if HASH.fullmatch(value):
            found[name] = value
    return found


def restore(name, full, uid, hashed):
    """Een gebruiker uit een back-up weer aanmaken met hetzelfde nummer (als dat vrij is) en wachtwoord.
    Geeft een melding terug als het nummer anders is geworden, anders ''."""
    validate.check("gebruiker", name)
    taken = {u["uid"] for u in listing()}
    same = isinstance(uid, int) and 1000 <= uid < 65534 and uid not in taken
    run.must(["useradd", "-m", "-s", "/bin/bash", "-c", _full(str(full or "")), *(["-u", str(uid)] if same else []), name],
             "Gebruiker aanmaken mislukt")
    if isinstance(hashed, str) and HASH.fullmatch(hashed):
        run.must(["chpasswd", "-e"], "Wachtwoord terugzetten mislukt", input=f"{name}:{hashed}\n")
    log.add("gebruiker", f"{name} teruggezet uit back-up")
    new = get(name)["uid"]
    return "" if new == uid else f"nieuw nummer {new} (was {uid})"
