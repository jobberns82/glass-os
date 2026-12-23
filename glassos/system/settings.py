"""Servernaam, tijdzone en eigen wachtwoord."""
import socket
from . import auth, packages, users
from ..core import log, paths, run, store, validate
from ..core.errors import Fout


def timezones():
    result = run.run(["timedatectl", "list-timezones"])
    return result.out.split() if result.ok else ["Europe/Amsterdam", "UTC"]


def current():
    zone = run.run(["timedatectl", "show", "-p", "Timezone", "--value"])
    return {"hostname": socket.gethostname(), "timezone": zone.out.strip() or "UTC", "timezones": timezones(),
            "security_updates": packages.auto_on()}


def set_hostname(name):
    validate.check("host", name)
    old = socket.gethostname()
    run.must(["hostnamectl", "set-hostname", name], "Servernaam wijzigen mislukt")
    hosts = paths.p("/etc/hosts")
    if hosts.exists():
        lines = [" ".join(name if f == old else f for f in l.split()) if l.startswith("127.0.1.1") else l
                 for l in hosts.read_text().splitlines()]
        store.write_atomic(hosts, "\n".join(lines) + "\n")
    log.add("instellingen", f"Servernaam is nu {name}")


def set_timezone(zone):
    if zone not in timezones():
        raise Fout("Onbekende tijdzone")
    run.must(["timedatectl", "set-timezone", zone], "Tijdzone wijzigen mislukt")
    log.add("instellingen", f"Tijdzone is nu {zone}")


def change_password(name, old, new, address):
    try:
        auth.checked(name, old, address)
    except Fout as error:
        if error.status != 401:  # 401 betekent voor de pagina: opnieuw inloggen
            raise
        raise Fout("Het huidige wachtwoord klopt niet") from None
    users.set_password(name, new)
    log.add("instellingen", "Eigen wachtwoord gewijzigd")


def power(what):
    """Herstarten of afsluiten. --no-block zodat het antwoord nog aankomt."""
    commands = {"restart": ("reboot", "Server herstart"), "shutdown": ("poweroff", "Server afgesloten")}
    if what not in commands:
        raise Fout("Onbekende actie")
    verb, text = commands[what]
    log.add("instellingen", text)
    run.must(["systemctl", "--no-block", verb], "Dit lukte niet")
