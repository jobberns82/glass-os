"""Gewone Linux-gebruikers (uid 1000 en hoger)."""
import pwd
from ..core import log, run, validate
from ..core.errors import Fout


def listing():
    return [{"name": u.pw_name, "uid": u.pw_uid, "full": u.pw_gecos.split(",")[0], "home": u.pw_dir}
            for u in pwd.getpwall() if 1000 <= u.pw_uid < 65534]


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
