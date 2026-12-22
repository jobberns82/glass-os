"""Netwerkadres en gebruikte opslag."""
import os
from ..core import run


def address():
    result = run.run(["hostname", "-I"], timeout=5)
    return result.out.split()[0] if result.ok and result.out.split() else ""


def storage(mounts):
    result = []
    for label, path in mounts:
        try:
            stats = os.statvfs(path)
        except OSError:
            continue
        total = stats.f_blocks * stats.f_frsize
        free = stats.f_bavail * stats.f_frsize
        used = total - stats.f_bfree * stats.f_frsize
        if total:
            result.append({"name": label, "total": total, "used": used,
                           "percent": round(100 * used / (used + free), 1) if used + free else 0})
    return result
