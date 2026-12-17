"""Wie gebruikt een aankoppelpunt: apps, shares, appdata en processen."""
import os
from ..apps import actions, appdata, rights, store
from ..core import paths
from ..core.errors import Fout
from ..system import shares


def under(path, mount):
    path, mount = os.path.normpath(path), os.path.normpath(mount)
    return path == mount or path.startswith(mount + "/")


def users(mounts):
    result = {"apps": [], "shares": [], "appdata": False, "processen": []}
    for mount in mounts:
        real = str(paths.p(mount))
        chosen = appdata.mountpoint()
        result["appdata"] = result["appdata"] or bool(chosen and under(chosen, mount))
        for name in store.names():
            try:
                hosts = [h for _, _, h in rights.mounts(store.read(name), actions.env(name))]
            except (Fout, OSError):
                continue
            if any(under(h, mount) or under(h, real) for h in hosts) and name not in result["apps"]:
                result["apps"].append(name)
        result["shares"] += [s["name"] for s in shares.listing() if under(s["path"], mount)]
    return result


def processes(mount):
    """Processen met een geopend bestand of werkmap onder het aankoppelpunt."""
    real, found = str(paths.p(mount)), []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        base = f"/proc/{pid}"
        try:
            links = [f"{base}/cwd", f"{base}/root"] + [f"{base}/fd/{f}" for f in os.listdir(f"{base}/fd")]
            if any(under(os.readlink(link), real) for link in links):
                with open(f"{base}/comm") as handle:
                    found.append(f"{handle.read().strip()} (proces {pid})")
        except OSError:
            continue
    return found[:10]
