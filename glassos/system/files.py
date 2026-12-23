"""Heel eenvoudige bestandenpagina: map maken, kopiëren, knippen, plakken, verwijderen."""
import os
import shutil
from pathlib import Path
from ..apps import appdata
from ..core import jobs, log, paths
from ..core.errors import Fout

BASES = ["/mnt", "/media", "/srv", "/home"]


def roots():
    return [b for b in BASES if paths.p(b).is_dir()]


def resolve(path):
    """Echt pad binnen de toegestane mappen; snelkoppelingen naar buiten tellen niet."""
    real = os.path.realpath(paths.p(os.path.normpath("/" + str(path).lstrip("/"))))
    for base in BASES:
        root = os.path.realpath(paths.p(base))
        if real == root or real.startswith(root + os.sep):
            return Path(real)
    raise Fout("Deze map is hier niet toegankelijk")


def listing(path):
    if path in ("", "/"):
        return {"path": "/", "entries": [{"name": r[1:], "dir": True, "size": 0, "mtime": 0} for r in roots()]}
    folder = resolve(path)
    if not folder.is_dir():
        raise Fout("Deze map bestaat niet")
    entries = []
    with os.scandir(folder) as found:
        for item in found:
            try:
                info = item.stat(follow_symlinks=False)
                entries.append({"name": item.name, "dir": item.is_dir(), "size": info.st_size, "mtime": info.st_mtime})
            except OSError:
                continue
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": os.path.normpath(path), "entries": entries}


def adopt(path, parent):
    """Nieuwe items krijgen de eigenaar van de map waarin ze komen."""
    info = os.stat(parent)
    uid, gid = (info.st_uid, info.st_gid) if info.st_uid >= 1000 else (1000, 1000)
    items = [str(path)]
    if path.is_dir() and not path.is_symlink():
        items += [os.path.join(b, n) for b, d, f in os.walk(path) for n in d + f]
    for item in items:
        try:
            os.lchown(item, uid, gid)
        except OSError:
            pass  # exFAT en NTFS kennen geen eigenaren


def writable_parent(path):
    folder = resolve(path)
    if str(folder) in [os.path.realpath(paths.p(b)) for b in BASES if b != "/srv"]:
        raise Fout("Open eerst een schijf of map")
    return folder


def make_folder(path, name):
    if not name or "/" in name or name in (".", "..") or not name.isprintable():
        raise Fout("Ongeldige mapnaam")
    parent = writable_parent(path)
    target = parent / name
    if target.exists():
        raise Fout("Er bestaat al iets met deze naam")
    target.mkdir()
    adopt(target, parent)


def free_name(folder, name):
    """Nooit overschrijven: 'film (2).mkv'."""
    stem, suffix = os.path.splitext(name)
    target, number = folder / name, 2
    while os.path.lexists(target):
        target, number = folder / f"{stem} ({number}){suffix}", number + 1
    return target


def source_item(source, action, fixed):
    """Bestaand item binnen de toegestane mappen. fixed: schijven, de mappen direct onder
    /mnt, /media, /srv en /home, en de appdata-map blijven altijd staan."""
    parent = resolve(os.path.dirname(source))
    item = parent / os.path.basename(source)
    bases = [os.path.realpath(paths.p(b)) for b in BASES]
    protected = str(parent) in bases or str(item) in bases + [os.path.realpath(appdata.root())] or os.path.ismount(item)
    if not os.path.basename(source) or not os.path.lexists(item) or (fixed and protected):
        raise Fout(f"{item.name or source} kan niet worden {action}")
    return item


def paste(sources, destination, move):
    folder = writable_parent(destination)
    items = []
    for source in sources:
        item = source_item(source, "verplaatst" if move else "gekopieerd", fixed=move)
        if str(folder) == str(item) or str(folder).startswith(str(item) + os.sep):
            raise Fout("Een map kan niet in zichzelf worden geplakt")
        items.append(item)
    if not items:
        raise Fout("Niets om te plakken")

    def work(job):
        for item in items:
            if move and item.parent == folder:
                continue
            target = free_name(folder, item.name)
            job.line(f"{item.name} {'verplaatsen' if move else 'kopiëren'}")
            try:
                if move:
                    same = os.lstat(item).st_dev == os.stat(folder).st_dev
                    shutil.move(str(item), str(target))
                    if not same:
                        adopt(target, folder)
                else:
                    if item.is_dir() and not item.is_symlink():
                        shutil.copytree(item, target, symlinks=True)
                    else:
                        shutil.copy2(item, target, follow_symlinks=False)
                    adopt(target, folder)
            except (OSError, shutil.Error) as error:
                if not move and target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target, ignore_errors=True)
                elif not move:
                    target.unlink(missing_ok=True)
                raise Fout(f"{item.name}: {getattr(error, 'strerror', None) or 'plakken mislukt'}") from None
        log.add("bestanden", f"{len(items)} item(s) {'verplaatst' if move else 'gekopieerd'} naar {destination}")

    return jobs.start("bestanden", "Verplaatsen" if move else "Kopiëren", work)


def mounts_inside(folder):
    """Een andere schijf die in deze map is aangekoppeld, wordt nooit mee verwijderd."""
    device = os.lstat(folder).st_dev
    for base, folders, _ in os.walk(folder):
        for name in folders:
            if os.lstat(os.path.join(base, name)).st_dev != device:
                return True
    return False


def delete(sources):
    items = [source_item(source, "verwijderd", fixed=True) for source in sources]
    if not items:
        raise Fout("Niets geselecteerd")

    def work(job):
        for item in items:
            job.line(f"{item.name} verwijderen")
            folder = item.is_dir() and not item.is_symlink()
            if folder and mounts_inside(item):
                raise Fout(f"{item.name}: hierin is een schijf aangekoppeld")
            try:
                shutil.rmtree(item) if folder else os.unlink(item)
            except OSError as error:
                raise Fout(f"{item.name}: {error.strerror or 'verwijderen mislukt'}") from None
        log.add("bestanden", f"{len(items)} item(s) verwijderd")

    return jobs.start("bestanden", "Verwijderen", work)
