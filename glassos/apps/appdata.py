"""Waar de appdata staat en of die schijf er is."""
import os
from ..core import paths, store
from ..core.errors import Fout

SYSTEM = "/srv/glassos/appdata"


def mountpoint():
    """Aankoppelpunt van de gekozen schijf, of None voor de systeemschijf."""
    return store.config().get("appdata_mount") or None


def chosen():
    return "appdata_mount" in store.config()


def root():
    """De plek voor nieuwe apps."""
    mount = mountpoint()
    return paths.p(mount) / "appdata" if mount else paths.p(SYSTEM)


def _mount_of(root_path):
    """Het aankoppelpunt (onder /mnt of /media) waar een appdata-pad op staat."""
    parts = paths.Path(root_path).relative_to(paths.ROOT).parts
    return "/".join(("", *parts[:2])) if len(parts) > 2 and parts[0] in ("mnt", "media") else None


def available(app_meta=None):
    mount = _mount_of(root_for(app_meta or {}))
    return not mount or os.path.ismount(paths.p(mount)) or (paths.DEV and paths.p(mount).is_dir())


def require(app_meta):
    if not available(app_meta):
        raise Fout(f"De appdata-schijf ({_mount_of(root_for(app_meta))}) is niet aangekoppeld. "
                   "De app wacht tot die er weer is.")


def root_for(app_meta):
    """Een bestaande app houdt de plek waar hij stond."""
    own = app_meta.get("appdata")
    return paths.Path(own) if own else root()
