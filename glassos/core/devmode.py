"""Ontwikkelmodus: nagebootste docker-, schijf- en systeemcommando's."""
import json
from . import paths, run

GB = 1000**3


def part(name, size, fstype="", label="", uuid="", mounts=(), used=0):
    return {"name": name, "path": f"/dev/{name}", "type": "part", "size": size, "fstype": fstype or None,
            "label": label or None, "uuid": uuid or None, "mountpoints": list(mounts) or [None],
            "fsused": used or None, "fssize": size if mounts else None}


def disk(name, size, model, serial, children):
    return {"name": name, "path": f"/dev/{name}", "type": "disk", "size": size, "model": model, "serial": serial,
            "vendor": "ATA", "fstype": None, "mountpoints": [None], "ro": False, "tran": "sata",
            "children": children}


def default_disks():
    return [
        disk("sda", 500 * GB, "Samsung SSD 870", "S6PTNZ0R1234", [
            part("sda1", 500 * GB, "ext4", "root", "aaaa-root", ["/"], 60 * GB)]),
        disk("sdb", 4000 * GB, "WDC WD40EFRX", "WD-WCC7K0AB9F2K", [
            part("sdb1", 4000 * GB, "ext4", "Media 2", "bbbb-media")]),
        disk("sdc", 2000 * GB, "Seagate ST2000DM008", "ZK20ABCD", []),
    ]


class Fake(run.Runner):
    def __init__(self):
        self.disks = default_disks()
        self.calls = []
        self.fail = {}
        self.containers = {}
        self.running = {}  # dienst -> (image-verwijzing, digests, versielabel) van wat er draait
        self.images = []
        self.drive_state = "active/idle"
        self.used_images = []

    def _part(self, path):
        for d in self.disks:
            for p in d.get("children") or []:
                if p["path"] == path:
                    return p

    def run(self, args, input=None, env=None, timeout=120, cwd=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        name = args[0]
        for needle, message in self.fail.items():
            if needle in " ".join(args):
                return run.Result(1, "", message)
        if name == "lsblk":
            return run.Result(0, json.dumps({"blockdevices": self.disks}))
        if name == "parted" and "mklabel" in args:
            next(d for d in self.disks if d["path"] == args[2])["children"] = []
        if name == "parted" and "mkpart" in args:
            device = args[4]
            target = next(d for d in self.disks if d["path"] == device)
            number = len(target["children"]) + 1
            target["children"].append(part(f"{target['name']}{number}", target["size"] // 2))
        if name == "mkfs.ext4":
            found = self._part(args[-1])
            found.update(fstype="ext4", label=args[-2], uuid=f"new-{found['name']}")
        if name == "mount" and len(args) == 2:
            from ..disks import fstab
            for entry in fstab.entries():
                if str(paths.p(entry["target"])) == args[1]:
                    uuid = entry["source"][5:]
                    for d in self.disks:
                        for p in d.get("children") or []:
                            if p["uuid"] == uuid:
                                p["mountpoints"] = [entry["target"]]
        if name == "umount":
            for d in self.disks:
                for p in d.get("children") or []:
                    if any(m and str(paths.p(m)) == args[1] for m in p["mountpoints"]):
                        p["mountpoints"] = [None]
        if name == "systemd-escape":
            return run.Result(0, args[-1].strip("/").replace("/", "-") + ".mount\n")
        if name == "smartctl":
            return run.Result(0, json.dumps({"smart_status": {"passed": True}, "temperature": {"current": 34},
                                             "power_on_time": {"hours": 12043}}))
        if name == "hdparm" and args[1] == "-C":
            return run.Result(0, f"{args[2]}:\n drive state is:  {self.drive_state}\n")
        if name == "docker":
            return self.docker(args)
        return run.Result(0, "")

    def docker(self, args):
        if args[1:3] == ["image", "ls"]:
            return run.Result(0, "\n".join(json.dumps({"ID": i["id"], "Repository": r, "Tag": t})
                                            for i in self.images for r, t in i["tags"] or [("<none>", "<none>")]))  # een tag "<none>" komt ook voor
        if args[1:3] == ["image", "inspect"]:
            return run.Result(0, str(next((i["size"] for i in self.images if i["id"] == args[-1]), 0)))
        if args[1:3] == ["image", "rm"]:
            if args[3] in getattr(self, "rm_fails", ()):
                return run.Result(1, "", "Error response from daemon: conflict: image has dependent child images")
            self.images = [i for i in self.images if args[3] != i["id"] and args[3] not in [f"{r}:{t}" for r, t in i["tags"]]]
            return run.Result(0, "")
        if args[1] == "compose" and "config" in args:
            return run.Runner.run(self, args, timeout=60) if self.real_compose else run.Result(0, "")
        if args[1] == "compose" and "up" in args:
            project = args[args.index("-p") + 1]
            text = open(args[args.index("-f") + 1]).read()
            from ..compose import model
            self.containers[project] = [s["name"] for s in model.form(text)["services"]]
        if args[1] == "compose" and "down" in args:
            self.containers.pop(args[args.index("-p") + 1], None)
        if args[1] == "compose" and "logs" in args:
            return run.Result(0, "voorbeeldlog: dienst gestart\n")
        return run.Result(0, "")

    def api(self, path):
        if path == "/version":
            return {"Version": "0-nagebootst"}
        if path.startswith("/containers/json"):
            return [{"Id": f"{app}-{s}", "Names": [f"/{app}-{s}-1"], "Image": s, "ImageID": f"sha256:{s}", "State": "running", "Status": "Up 2 minutes",
                     "Labels": {"com.docker.compose.project": app, "com.docker.compose.service": s}}
                    for app, services in self.containers.items() for s in services] + [
                        {"Id": f"los-{i}", "ImageID": i, "State": "exited", "Status": "Exited (0)"} for i in self.used_images]
        kind, _, name = path.strip("/").removesuffix("/json").partition("/")
        service = next((s for app, services in self.containers.items() for s in services if name == f"{app}-{s}"), None)
        if kind == "containers" and service:
            image, _, label = self.running.get(service, (service, [], ""))
            return {"Image": f"sha256:{service}", "Config": {"Image": image, "Labels": {"org.opencontainers.image.version": label}}}
        if kind == "images":
            return {"RepoDigests": [f"image@{d}" for d in self.running.get(name.removeprefix("sha256:"), ("", [], ""))[1]]}
        return {}

    real_compose = False

    def stream(self, args, on_line, env=None, cwd=None):
        result = self.run(args, env=env)
        for line in (result.out + result.err).splitlines():
            on_line(line)
        return result.code


DEV_USERS = [{"name": "job", "uid": 1000, "full": "Job", "home": "/home/job"}]


def activate(fake=None):
    """Alleen voor ontwikkeling: gebruiker 'job', wachtwoord 'glassos'."""
    from ..system import users
    fake = fake or Fake()
    run.use(fake)
    users.listing = lambda: list(DEV_USERS)
    paths.p("/etc").mkdir(parents=True, exist_ok=True)
    fstab = paths.p("/etc/fstab")
    if not fstab.exists():
        fstab.write_text("UUID=aaaa-root / ext4 defaults 0 1\n")
    for folder in ("/mnt", "/home", "/srv"):
        paths.p(folder).mkdir(parents=True, exist_ok=True)
    return fake
