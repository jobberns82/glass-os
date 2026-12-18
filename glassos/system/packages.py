"""apt: installeren op verzoek en systeemupdates."""
import re
from ..core import jobs, run
from ..core.errors import Fout

# avahi-daemon en wsdd2 maken shares zichtbaar in Finder en Verkenner
ALLOWED = {"samba": ["samba", "avahi-daemon", "wsdd2"], "smart": ["smartmontools"], "ntfs": ["ntfs-3g"]}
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


def upgradable():
    result = run.run(["apt", "list", "--upgradable"], timeout=120)
    found = []
    for line in result.out.splitlines():
        match = re.match(r"([^/]+)/\S+ (\S+) \S+ \[\S+[^:]*: (\S+)\]", line)
        if match:
            found.append({"name": match[1], "new": match[2], "old": match[3]})
    return found


def refresh():
    return jobs.start("apt", "Zoeken naar systeemupdates", lambda job: _stream(job, [*APT, "update"]))


def upgrade():
    def work(job):
        # in een eigen systemd-taak, zodat een herstart van glassOS de upgrade niet afbreekt
        _stream(job, ["systemd-run", "--unit=glassos-systeemupdate", "--collect", "--wait", "--pipe",
                      "--setenv=DEBIAN_FRONTEND=noninteractive", *APT, "upgrade", "-y", "--with-new-pkgs"])

    return jobs.start("apt", "Systeem bijwerken", work)
