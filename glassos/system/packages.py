"""apt: installeren op verzoek en systeemupdates."""
import re
import time
from ..core import jobs, log, paths, run, store
from ..core.errors import Fout

# avahi-daemon en wsdd2 maken shares zichtbaar in Finder en Verkenner
ALLOWED = {"samba": ["samba", "avahi-daemon", "wsdd2"], "smart": ["smartmontools"], "hdparm": ["hdparm"], "ntfs": ["ntfs-3g"]}
ENV = {"DEBIAN_FRONTEND": "noninteractive"}
APT = ["apt-get", "-o", "Dpkg::Options::=--force-confold", "-o", "DPkg::Lock::Timeout=300"]


def _stream(job, args):
    if run.stream(args, job.line, env=ENV):
        raise Fout("apt gaf een fout: " + (job.lines[-1] if job.lines else "onbekend"))


def install(what):
    if what not in ALLOWED:
        raise Fout("Onbekend pakket")

    def work(job):
        _stream(job, [*APT, "update"])
        _stream(job, [*APT, "install", "-y", *ALLOWED[what]])

    return jobs.start("apt", f"{ALLOWED[what][0]} installeren", work)


AUTO = "/etc/apt/apt.conf.d/20auto-upgrades"


def auto_installed():
    return run.run(["dpkg", "-s", "unattended-upgrades"], timeout=30).ok


def auto_on():
    """Staat automatisch bijwerken aan? Dat is de standaardinstelling van Debian en Ubuntu, alleen veiligheidsupdates."""
    file = paths.p(AUTO)
    return auto_installed() and file.exists() and bool(re.search(r'Unattended-Upgrade\s+"1"', file.read_text()))


def _auto_write(on):
    value = "1" if on else "0"
    store.write_atomic(paths.p(AUTO), f'APT::Periodic::Update-Package-Lists "{value}";\nAPT::Periodic::Unattended-Upgrade "{value}";\n', 0o644)
    log.add("instellingen", "Automatische veiligheidsupdates staan " + ("aan" if on else "uit"))


def set_auto(on):
    """Aan: installeert unattended-upgrades als het nog niet is gedaan. Uit: alleen de schakelaar terugzetten."""
    if not on:
        if auto_installed() or paths.p(AUTO).exists():
            _auto_write(False)
        return None
    if auto_installed():
        _auto_write(True)
        return None

    def work(job):
        _stream(job, [*APT, "update"])
        _stream(job, [*APT, "install", "-y", "unattended-upgrades"])
        _auto_write(True)

    return jobs.start("apt", "Automatische veiligheidsupdates instellen", work)


_known = {}  # 'apt list' kost veel rekentijd, dus het antwoord even bewaren


def upgradable():
    if _known.get("until", 0) > time.time():
        return _known["found"]
    result = run.run(["apt", "list", "--upgradable"], timeout=120)
    found = []
    for line in result.out.splitlines():
        match = re.match(r"([^/]+)/\S+ (\S+) \S+ \[\S+[^:]*: (\S+)\]", line)
        if match:
            found.append({"name": match[1], "new": match[2], "old": match[3]})
    _known.update(found=found, until=time.time() + 300)
    return found


def refresh():
    def work(job):
        _stream(job, [*APT, "update"])
        _known.clear()

    return jobs.start("apt", "Zoeken naar systeemupdates", work)


def upgrade():
    def work(job):
        # in een eigen systemd-taak, zodat een herstart van glassOS de upgrade niet afbreekt
        _stream(job, ["systemd-run", "--unit=glassos-systeemupdate", "--collect", "--wait", "--pipe",
                      "--setenv=DEBIAN_FRONTEND=noninteractive", *APT, "upgrade", "-y", "--with-new-pkgs"])
        _known.clear()

    return jobs.start("apt", "Systeem bijwerken", work)
