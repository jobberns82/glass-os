"""glassOS bijwerken en terugdraaien vanaf GitHub-releases."""
import json
import re
import time
import urllib.request
from ..core import jobs, log, paths, run, store, validate
from ..core.errors import Fout

REPO = "jobberns82/glass-os"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
_cache = [0, []]
_failed = [0]


def number(version):
    return tuple(int(x) for x in version.split("."))


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "glassOS", "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def releases(max_age=3600):
    if time.time() - _cache[0] < max_age:
        return _cache[1]
    if time.time() - _failed[0] < 300 and max_age:
        raise Fout("GitHub is niet bereikbaar")
    try:
        data = json.loads(fetch(API))
    except (OSError, ValueError):
        _failed[0] = time.time()
        raise Fout("GitHub is niet bereikbaar") from None
    found = []
    for item in data:
        match = re.fullmatch(r"v(\d+\.\d+\.\d+)", item.get("tag_name", ""))
        if not match or item.get("draft") or item.get("prerelease"):
            continue
        asset = next((a for a in item.get("assets", []) if a["name"] == package(match[1])), None)
        if asset:
            found.append({"version": match[1], "notes": item.get("body", ""), "url": asset["browser_download_url"], "size": asset.get("size")})
    found.sort(key=lambda r: number(r["version"]), reverse=True)
    _cache[:] = [time.time(), found]
    return found


def package(version):
    return f"glassos_{version}_all.deb"


def state(max_age=3600):
    current = paths.version()
    found = releases(max_age)
    newest = next((r for r in found if number(r["version"]) > number(current)), None)
    previous = store.config().get("vorige_versie")
    return {"current": current, "new": newest, "previous": previous if previous != current else None,
            "older": [r["version"] for r in found if number(r["version"]) < number(current)]}


def download(version):
    validate.check("versie", version)
    target = paths.packages() / package(version)
    if target.is_file():
        return target
    release = next((r for r in releases(0) if r["version"] == version), None)
    if not release or not release["url"].startswith(f"https://github.com/{REPO}/releases/download/"):
        raise Fout(f"Versie {version} is niet gevonden op GitHub")
    data = fetch(release["url"])
    if not data.startswith(b"!<arch>") or (release.get("size") and len(data) != release["size"]):
        raise Fout("Het gedownloade pakket is beschadigd")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(target)
    return target


def _no_app_busy():
    """glassOS herstart bij het bijwerken en zou een app halverwege achterlaten."""
    if jobs.running("app:"):
        raise Fout("Er is nog een app bezig. Probeer het zo opnieuw", 409)


def install(version):
    """Start de updatetaak. Bewaart eerst de huidige versie voor terugdraaien."""
    _no_app_busy()
    current = paths.version()
    target = download(version)
    try:
        download(current)  # voor terugdraaien zonder internet
    except (Fout, OSError):
        log.add("update", f"Pakket van {current} niet bewaard; terugdraaien haalt het van GitHub")
    keep = {package(current), package(version)}
    for old in paths.packages().glob("glassos_*.deb"):
        if old.name not in keep:
            old.unlink()
    _no_app_busy()  # het downloaden duurde even
    store.set_config(vorige_versie=current)
    log.add("update", f"glassOS {current} naar {version}")
    run.must(["systemd-run", "--unit=glassos-update", "--collect",
              "/usr/lib/glassos/packaging/update.sh", str(target)], "Bijwerken starten mislukt")


def rollback(version=""):
    info = state()
    version = version or info["previous"]
    if not version or version not in info["older"] + [info["previous"]]:
        raise Fout("Deze versie is niet beschikbaar")
    install(version)
