"""Ongebruikte Docker-images opruimen. Alleen wat geen enkele container nodig heeft."""
import json
from . import store
from ..compose import model
from ..core import log, run
from ..core.errors import Fout


def _used_ids():
    """Image-ids van alle containers, ook gestopte."""
    ids = run.run(["docker", "ps", "-aq", "--no-trunc"], timeout=60).out.split()
    if not ids:
        return set()
    result = run.run(["docker", "inspect", "-f", "{{.Image}}", *ids], timeout=60)
    return set(result.out.split())


def _wanted_refs():
    """Images uit de composes van geïnstalleerde apps, ook van apps die uit staan."""
    refs = set()
    for name in store.names():
        try:
            for service in model.form(store.read(name))["services"]:
                ref = (service.get("image") or {}).get("v")
                if ref:
                    refs.add(ref.split("@")[0])
        except Fout:
            continue  # een kapotte compose mag het opruimen niet blokkeren
    return refs


def _short(ref):
    return ref[:-7] if ref.endswith(":latest") else ref


def unused():
    """Ongebruikte images: [{id, tags, size}], grootste eerst."""
    listing = run.run(["docker", "image", "ls", "--no-trunc", "--format", "{{json .}}"], timeout=60)
    if not listing.ok:
        raise Fout("Docker gaf geen overzicht van de images")
    used, wanted = _used_ids(), {_short(r) for r in _wanted_refs()}
    found = {}
    for line in listing.out.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        item = found.setdefault(row["ID"], {"id": row["ID"], "tags": []})
        if "<none>" not in (row["Repository"], row["Tag"]):  # zonder naam of zonder tag: verwijzen op id
            item["tags"].append(f"{row['Repository']}:{row['Tag']}")
    result = []
    for item in found.values():
        if item["id"] in used or any(_short(t) in wanted for t in item["tags"]):
            continue
        size = run.run(["docker", "image", "inspect", "-f", "{{.Size}}", item["id"]], timeout=30)
        item["size"] = int(size.out.strip() or 0) if size.ok and size.out.strip().isdigit() else 0
        result.append(item)
    return sorted(result, key=lambda i: -i["size"])


def clean():
    """Verwijdert wat nu ongebruikt is. Docker weigert zelf alles wat toch in gebruik blijkt; die reden komt terug."""
    removed, freed, failed = 0, 0, []
    for item in unused():
        refs = item["tags"] or [item["id"]]
        results = [(ref, run.run(["docker", "image", "rm", ref], timeout=120)) for ref in refs]
        if all(r.ok for _, r in results):
            removed += 1
            freed += item["size"]
        else:
            ref, bad = next((ref, r) for ref, r in results if not r.ok)
            failed.append(f"{ref}: {(bad.err or bad.out).strip().splitlines()[-1] if (bad.err or bad.out).strip() else 'Docker weigerde'}")
    log.add("apps", f"{removed} ongebruikte images verwijderd" + (f", {len(failed)} geweigerd" if failed else ""))
    for line in failed:
        log.error("apps", f"Image niet verwijderd, {line}")
    return {"removed": removed, "freed": freed, "failed": failed}
