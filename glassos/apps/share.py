"""Lijst met apps voor Hub: naam, poort, link en logo. Bevat bewust geen compose-tekst of wachtwoorden.

Hub koppelt alleen deze map, alleen-lezen, en heeft daardoor geen toegang tot Docker of glassOS zelf."""
import os
from . import actions, store as apps
from ..core import paths, store
from ..core.errors import Fout


def folder():
    return paths.data() / "hub"


def write():
    """Schrijft alleen als er iets veranderd is."""
    target = folder()
    target.mkdir(parents=True, exist_ok=True)
    target.chmod(0o755)
    names, logos = apps.names(), set()
    # glassOS zelf hoort er ook bij; de link met domein vul je in Hub in.
    found = [] if "glassos" in names else [{"name": "glassos", "title": "glassOS", "url": "",
                                            "port": int(os.environ.get("GLASSOS_PORT", "8090")), "logo": 0}]
    for name in names:
        meta = apps.meta(name)
        try:
            port = actions.web_port(apps.read(name), name)
        except (Fout, OSError):
            port = None
        logo = meta.get("logo", 0)
        source = apps.folder(name) / "logo"
        if logo and source.is_file():
            copy = target / f"{name}-{logo}.logo"
            logos.add(copy.name)
            if not copy.exists():
                copy.write_bytes(source.read_bytes())
                copy.chmod(0o644)
        else:
            logo = 0
        found.append({"name": name, "title": meta.get("title") or name, "url": meta.get("url", ""),
                      "port": port, "logo": logo})
    for old in target.glob("*.logo"):
        if old.name not in logos:
            old.unlink()
    listing = target / "apps.json"
    value = {"apps": found}
    if store.read_json(listing, None) != value:
        store.write_json(listing, value)
