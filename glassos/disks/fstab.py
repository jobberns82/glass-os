"""fstab veilig aanpassen: eerst controleren, dan pas opslaan."""
import shutil
import tempfile
import os
from ..core import paths, run, store
from ..core.errors import Fout

MARK = "# glassOS"
TARGET = "/mnt/"


def path():
    return paths.p("/etc/fstab")


def escape(value):
    return value.replace("\\", "\\134").replace(" ", "\\040").replace("\t", "\\011")


def unescape(value):
    return value.replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")


def read():
    try:
        return path().read_text()
    except OSError:
        return ""


def entries(text=None):
    result = []
    for line in (read() if text is None else text).splitlines():
        fields = line.split()
        if len(fields) >= 3 and not fields[0].startswith("#"):
            result.append({"source": fields[0], "target": unescape(fields[1]), "type": fields[2], "line": line})
    return result


def find(uuid):
    return next((e for e in entries() if e["source"] in (f"UUID={uuid}", f'UUID="{uuid}"')), None)


def options(fstype):
    base = "defaults,nofail,x-systemd.device-timeout=10s"
    if fstype in ("vfat", "exfat", "ntfs"):
        return base + ",uid=1000,gid=1000,umask=002"
    return base


def mount_type(fstype):
    if fstype == "ntfs":
        return "ntfs-3g" if shutil.which("ntfs-3g") else "ntfs3"
    return fstype


def line_for(uuid, mountpoint, fstype):
    check = 2 if fstype.startswith("ext") else 0
    return f"UUID={uuid} {escape(mountpoint)} {mount_type(fstype)} {options(fstype)} 0 {check}"


def _verify(text):
    with tempfile.NamedTemporaryFile("w", delete=False) as handle:
        handle.write(text)
    try:
        result = run.run(["findmnt", "--verify", "--tab-file", handle.name])
    finally:
        os.unlink(handle.name)
    if not result.ok and "0 parse errors, 0 errors" not in result.out + result.err:
        detail = (result.out + result.err).strip().splitlines()
        raise Fout("De nieuwe fstab-regel is niet goed en is niet opgeslagen: " + (detail[-1] if detail else ""))


def write(text):
    if path().exists():
        shutil.copy2(path(), path().with_name("fstab.glassos-vorige"))
    store.write_atomic(path(), text)
    run.run(["systemctl", "daemon-reload"])


def add(uuid, mountpoint, fstype):
    text = read()
    if text and not text.endswith("\n"):
        text += "\n"
    line = line_for(uuid, mountpoint, fstype)
    _verify(line + "\n")  # alleen de nieuwe regel: een afwezige andere schijf mag niet blokkeren
    write(f"{text}{MARK}\n{line}\n")


def remove(uuid):
    """Verwijdert alleen regels die glassOS zelf heeft toegevoegd."""
    lines = read().splitlines()
    keep, i, removed = [], 0, False
    while i < len(lines):
        if lines[i] == MARK and i + 1 < len(lines) and lines[i + 1].startswith(f"UUID={uuid} "):
            i += 2
            removed = True
            continue
        keep.append(lines[i])
        i += 1
    if removed:
        write("\n".join(keep) + "\n")
    return removed
