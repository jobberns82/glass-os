"""Virtuele machines met een nagebootste libvirt."""
import io
import pytest
from glassos.core import paths
from glassos.core.errors import Fout
from glassos.machines import vm
from conftest import finish


@pytest.fixture
def iso(root):
    target = paths.p("/mnt/Data/machines/iso/debian.iso")
    target.parent.mkdir(parents=True)
    target.write_bytes(b"iso")
    return "/mnt/Data/machines/iso/debian.iso"


def values(path, **extra):
    return {"name": "test", "system": "linux", "memory": 2, "cpus": 1, "disk": 8, "place": "", "iso": path, **extra}


def test_maken_starten_en_verwijderen(root, iso):
    finish(vm.create(values(iso)))
    install = next(c for c in root.fake.calls if c[0] == "virt-install")
    assert "network=default,model=virtio" in install and "vnc,listen=127.0.0.1" in install and "--tpm" not in install
    assert any(c[0] == "qemu-img" for c in root.fake.calls)
    machine = vm.overview()[0]
    assert machine["name"] == "test" and machine["state"] == "aan" and machine["iso"]
    assert vm.vnc_port("test") == 5900
    with pytest.raises(Fout):
        vm.action("test", "delete")  # eerst uitzetten
    finish(vm.action("test", "off"))
    folder = paths.p("/srv/glassos/machines/test")
    assert folder.is_dir()
    finish(vm.action("test", "delete"))
    assert not folder.exists() and vm.overview() == []


def test_windows_krijgt_tpm_en_standaard_stuurprogrammas(root, iso):
    finish(vm.create(values(iso, system="win11")))
    install = next(c for c in root.fake.calls if c[0] == "virt-install")
    assert "--tpm" in install and any("bus=sata" in a for a in install) and "network=default,model=e1000e" in install


def test_ongeldige_waarden(root, iso):
    for wrong in ({"name": "Test!"}, {"system": "dos"}, {"cpus": 999}, {"disk": 2}, {"place": "/mnt/Weg"}, {"iso": "/etc/passwd"}):
        with pytest.raises(Fout):
            vm.create(values(iso, **wrong))


def test_mislukt_maken_ruimt_op(root, iso):
    root.fake.fail["virt-install"] = "kapot"
    job = finish(vm.create(values(iso)))
    assert job.state == "mislukt" and not paths.p("/srv/glassos/machines/test").exists()


def test_iso_uploaden(root):
    vm.receive(io.BytesIO(b"abc"), 3, "", "ubuntu.iso")
    assert [i["name"] for i in vm.isos()] == ["ubuntu.iso"]
    with pytest.raises(Fout):
        vm.receive(io.BytesIO(b"ab"), 3, "", "kort.iso")  # afgebroken
    assert not list(paths.p("/srv/glassos/machines/iso").glob(".*"))
    for name in ("../x.iso", "film.mkv", "ubuntu.iso"):
        with pytest.raises(Fout):
            vm.receive(io.BytesIO(b"abc"), 3, "", name)


def test_downloadlink_alleen_https(root):
    with pytest.raises(Fout):
        vm.download("http://example.com/a.iso", "")
    with pytest.raises(Fout):
        vm.download("https://example.com/a.exe", "")


def test_scherm_geeft_door(root, monkeypatch):
    """De websocket stuurt gegevens heen en weer naar de VNC-poort."""
    import base64, os, socket, threading
    from glassos.machines import console
    from glassos.system import auth
    from glassos.system.terminal import frame, read_frame
    from glassos.web import server

    vnc = socket.socket()
    vnc.bind(("127.0.0.1", 0))
    vnc.listen(1)

    def echo():
        peer, _ = vnc.accept()
        peer.sendall(b"RFB 003.008\n")
        peer.sendall(peer.recv(100).upper())
        peer.close()

    threading.Thread(target=echo, daemon=True).start()
    monkeypatch.setattr(console.vm, "vnc_port", lambda name: vnc.getsockname()[1])
    monkeypatch.setattr(auth, "user", lambda token: "job")
    httpd = server.create(0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    client = socket.create_connection(("127.0.0.1", httpd.server_port))
    key = base64.b64encode(os.urandom(16)).decode()
    client.sendall((f"GET /ws/machine?name=test HTTP/1.1\r\nHost: 127.0.0.1:{httpd.server_port}\r\n"
                    f"Origin: http://127.0.0.1:{httpd.server_port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Protocol: binary\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    stream = client.makefile("rb")
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        head += stream.read(1)
    assert b"101" in head and b"Sec-WebSocket-Protocol: binary" in head

    def unmasked(stream):
        first = stream.read(2)
        return first[0] & 0x0F, stream.read(first[1] & 0x7F)

    assert unmasked(stream) == (2, b"RFB 003.008\n")
    mask = b"\x01\x02\x03\x04"
    data = b"hallo"
    client.sendall(bytes([0x82, 0x80 | len(data)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
    assert unmasked(stream) == (2, b"HALLO")
    client.close()
    httpd.shutdown()


def test_poort_53_bezet_geeft_duidelijke_melding(root, monkeypatch):
    from glassos.core import run
    real = vm.virsh

    def virsh(*args, **kwargs):
        if args[0] == "net-info":
            return run.Result(0, "Active: no\nAutostart: yes\nBridge: virbr0\n")
        if args[0] == "net-start":
            return run.Result(1, "", "dnsmasq: failed to create listening socket for 192.168.122.1: Address already in use")
        return real(*args, **kwargs)

    monkeypatch.setattr(vm, "virsh", virsh)
    with pytest.raises(Fout, match="poort 53"):
        vm._network()
