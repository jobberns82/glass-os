"""Monitor: metingen lezen, geschiedenis bewaren en processen beëindigen."""
import subprocess
import time
import pytest
from glassos.core.errors import Fout
from glassos.system import monitor, processes, sensors

STAT_OLD = "cpu  100 0 100 700 100 0 0 0\ncpu0 50 0 50 350 50 0 0 0\ncpu1 50 0 50 350 50 0 0 0\nintr 1\n"
STAT_NEW = "cpu  300 0 300 1200 200 0 0 0\ncpu0 150 0 150 600 100 0 0 0\ncpu1 200 0 200 500 100 0 0 0\nintr 2\n"


def test_processor_per_kern():
    old, new = sensors.parse_stat(STAT_OLD), sensors.parse_stat(STAT_NEW)
    assert sorted(old) == ["cpu", "cpu0", "cpu1"]
    totaal = sensors.usage(old["cpu"], new["cpu"])
    assert totaal == {"total": 40.0, "user": 20.0, "system": 20.0, "iowait": 10.0}
    assert sensors.usage(old["cpu0"], new["cpu0"])["total"] == 40.0
    assert sensors.usage(old["cpu1"], new["cpu1"])["total"] == 60.0
    assert sensors.usage(old["cpu"], old["cpu"])["total"] == 0.0  # geen verschil in tijd, geen deling door nul


def test_geheugen_lezen():
    info = sensors.parse_meminfo("MemTotal: 1000 kB\nMemAvailable: 400 kB\nCached: 100 kB\nSReclaimable: 20 kB\nBuffers: 5 kB\nSwapTotal: 200 kB\nSwapFree: 150 kB\n")
    mem = sensors.memory(info)
    assert (mem["total"], mem["used"], mem["percent"]) == (1024000, 614400, 60.0)
    assert mem["cached"] == 120 * 1024 and mem["swap_used"] == 50 * 1024


def test_netwerk_en_schijven_zonder_virtueel():
    net = sensors.parse_net("Inter-|\n face |\n  lo: 5 0 0 0 0 0 0 0 7 0\neth0: 10 0 0 0 0 0 0 0 20 0\nveth1: 1 0 0 0 0 0 0 0 1 0\ndocker0: 1 0 0 0 0 0 0 0 1 0\n")
    assert net == {"eth0": {"rx": 10, "tx": 20}}
    text = ("   8       0 sda 1 0 100 0 2 0 200 0 0 50 0\n   8       1 sda1 1 0 100 0 2 0 200 0 0 50 0\n"
            " 259       0 nvme0n1 1 0 10 0 1 0 20 0 0 5 0\n   7       0 loop0 1 0 1 0 0 0 0 0 0 0 0\n 253       0 dm-0 1 0 1 0 0 0 0 0 0 0 0\n")
    assert sensors.parse_disks(text) == {"sda": {"read": 51200, "write": 102400, "ms": 50}, "nvme0n1": {"read": 5120, "write": 10240, "ms": 5}}


def test_geschiedenis_in_drie_bereiken():
    serie = monitor.Series()
    for _ in range(60):
        serie.add(10)
    for _ in range(60):
        serie.add(20)
    assert len(serie.rings[0]) == 60 and set(serie.rings[0]) == {20.0} or serie.rings[0][-1] == 20.0
    assert len(serie.rings[1]) == 20 and list(serie.rings[1])[:10] == [10.0] * 10 and list(serie.rings[1])[-1] == 20.0
    assert list(serie.rings[2]) == [10.0, 20.0]  # 60 metingen per punt van 5 minuten
    serie.add(5, repeat=3)
    assert serie.counts[2] == 3


@pytest.fixture
def sys_tree(tmp_path, monkeypatch):
    """Een nagebootste /sys met een processor-, een schijf-, een NVMe- en een GPU-sensor."""
    def put(path, text):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    put("class/hwmon/hwmon0/name", "k10temp\n")
    put("class/hwmon/hwmon0/temp1_input", "54250\n")
    put("class/hwmon/hwmon0/temp1_label", "Tctl\n")
    put("class/hwmon/hwmon1/name", "drivetemp\n")
    put("class/hwmon/hwmon1/temp1_input", "31000\n")
    put("class/hwmon/hwmon2/name", "nvme\n")
    put("class/hwmon/hwmon2/temp1_input", "41850\n")
    put("class/hwmon/hwmon2/temp1_label", "Composite\n")
    put("class/hwmon/hwmon2/fan1_input", "1200\n")
    put("class/drm/card0/device/vendor", "0x1002\n")
    put("class/drm/card0/device/gpu_busy_percent", "37\n")
    put("class/drm/card0/device/mem_info_vram_used", "1000\n")
    put("class/drm/card0/device/mem_info_vram_total", "4000\n")
    put("class/drm/card0/device/hwmon/hwmon9/temp1_input", "48000\n")
    put("class/drm/card0/device/hwmon/hwmon9/power1_average", "12500000\n")
    put("class/drm/card0-HDMI-A-1/device/vendor", "0x1002\n")   # een aansluiting is geen kaart
    put("devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "3000000\n")
    put("devices/system/cpu/cpu1/cpufreq/scaling_cur_freq", "4000000\n")
    monkeypatch.setattr(sensors, "SYS", str(tmp_path))
    return tmp_path


def test_sensoren_zonder_schijfsensor(sys_tree):
    temps, fans = sensors.hwmon()
    assert [(t["key"], t["value"]) for t in temps] == [("temp.k10temp.Tctl", 54.25), ("temp.nvme.Composite", 41.85)]
    assert fans == [{"key": "fan.nvme.1", "chip": "nvme", "label": "Ventilator 1", "value": 1200}]
    assert sensors.cpu_temp(temps) == 54.25
    assert sensors.cpu_temp([]) is None
    assert sensors.frequency() == 3500


def test_hardware_uit_de_firmware(sys_tree):
    def put(path, text):
        (sys_tree / path).parent.mkdir(parents=True, exist_ok=True)
        (sys_tree / path).write_text(text)
    put("class/dmi/id/board_vendor", "ASRock\n")
    put("class/dmi/id/board_name", "B550M\n")
    put("class/dmi/id/sys_vendor", "To Be Filled By O.E.M.\n")   # fabrieksvulling telt niet
    put("class/dmi/id/bios_version", "P3.20\n")
    put("class/dmi/id/bios_date", "01/05/2022\n")
    assert sensors.hardware() == {"board": "ASRock B550M", "product": "", "bios": "P3.20 · 01/05/2022"}


def test_gpu_amd(sys_tree):
    [gpu] = sensors.gpus()
    assert (gpu["busy"], gpu["vram_used"], gpu["vram_total"], gpu["temp"], gpu["power"], gpu["index"]) == (37, 1000, 4000, 48.0, 12.5, 0)


@pytest.fixture
def proc_tree(tmp_path, monkeypatch):
    def process(pid, comm, ticks, start, cmdline=""):
        folder = tmp_path / str(pid)
        folder.mkdir(exist_ok=True)
        (folder / "stat").write_text(f"{pid} ({comm}) S 1 1 1 0 -1 0 0 0 0 0 {ticks} 0 0 0 20 0 3 0 {start} 0 0\n")
        (folder / "statm").write_text("10 5 0 0 0 0 0\n")
        (folder / "cmdline").write_bytes(cmdline.encode())
    process(10, "naam met spaties", 100, 7, "/usr/bin/naam met spaties\0--vlag")
    process(11, "kort", 0, 8, "kort")
    process(12, "kworker", 0, 9)   # zonder opdrachtregel: een kernelthread
    monkeypatch.setattr(sensors, "PROC", str(tmp_path))
    return process


def test_processen_en_verbruik(proc_tree, monkeypatch):
    monkeypatch.setattr(processes.os, "sysconf", lambda name: 100 if name == "SC_CLK_TCK" else 4096)
    eerst = processes.scan()
    assert sorted(eerst) == [10, 11]
    assert eerst[10]["name"] == "naam met spaties" and eerst[10]["mem"] == 5 * 4096
    assert eerst[10]["cmd"] == "/usr/bin/naam met spaties --vlag"
    proc_tree(10, "naam met spaties", 200, 7, "/usr/bin/naam met spaties")
    tweede = processes.scan()
    lijst = processes.with_cpu(eerst, tweede, 2.0, 2)   # 100 ticks = 1 s processortijd in 2 s op 2 kernen
    assert lijst[0]["pid"] == 10 and lijst[0]["cpu"] == 25.0 and lijst[1]["cpu"] == 0.0
    assert [p["system"] for p in lijst] == [monitor.os.getuid() < 1000] * 2


def test_beeindigen_alleen_hetzelfde_proces(root):
    kind = subprocess.Popen(["sleep", "60"])
    try:
        begin = processes.start_of(kind.pid)
        assert begin
        with pytest.raises(Fout, match="al gestopt"):
            processes.terminate(kind.pid, begin + 1)       # een ander proces met dit nummer: niet aanraken
        assert kind.poll() is None
        processes.terminate(kind.pid, begin)
        assert kind.wait(5) != 0
    finally:
        kind.kill()
        kind.wait()
    with pytest.raises(Fout, match="al gestopt"):
        processes.terminate(kind.pid, begin)


def test_beeindigen_weigert_systeem_en_onzin():
    import os
    for pid in (0, 1, os.getpid(), "x", None):
        with pytest.raises(Fout):
            processes.terminate(pid, 1)


def test_meting_geeft_cijfers_en_geschiedenis(root):
    monitor.sample()
    time.sleep(0.2)
    monitor.sample()
    nu = monitor.snapshot()
    assert 0 <= nu["cpu"]["total"] <= 100 and nu["mem"]["total"] > 0 and nu["cpu"]["count"] >= 1
    assert len(nu["cpu"]["cores"]) == nu["cpu"]["count"] or nu["cpu"]["cores"]
    assert processes.listing()
    geschiedenis = monitor.history("cpu,mem")
    assert "cpu" in geschiedenis["series"] and "mem.pct" in geschiedenis["series"]
    assert set(geschiedenis["ranges"]) == {"5m", "1u", "24u"}
    assert "cpu.core.0" not in monitor.history("mem")["series"]


def _stats(cpu, rx, tx, rd, wr, mem=100, cache=20):
    return {"cpu_stats": {"cpu_usage": {"total_usage": cpu}}, "memory_stats": {"usage": mem, "stats": {"inactive_file": cache}},
            "networks": {"eth0": {"rx_bytes": rx, "tx_bytes": tx}, "eth1": {"rx_bytes": 1, "tx_bytes": 1}},
            "blkio_stats": {"io_service_bytes_recursive": [{"op": "read", "value": rd}, {"op": "Write", "value": wr}, {"op": "Sync", "value": 9}]}}


def test_verbruik_uit_docker():
    assert monitor.container_usage(_stats(5, 10, 20, 30, 40)) == {"cpu": 5, "mem": 80, "rx": 11, "tx": 21, "read": 30, "write": 40}
    leeg = monitor.container_usage({"memory_stats": {}, "blkio_stats": {"io_service_bytes_recursive": None}})   # net gestopt
    assert set(leeg.values()) == {0}


def test_containers_met_verbruik_en_status(root, monkeypatch):
    web = {"com.docker.compose.project": "web", "com.docker.compose.service": "web"}
    rijen = [{"Id": "aaa", "Names": ["/web-1"], "State": "running", "Status": "Up 2 hours (unhealthy)", "Image": "nginx", "Labels": web},
             {"Id": "bbb", "Names": ["/db-1"], "State": "restarting", "Status": "Restarting (1) 5 seconds ago", "Image": "pg", "Labels": {}},
             {"Id": "ccc", "Names": ["/oud-1"], "State": "exited", "Status": "Exited (0) 3 days ago", "Image": "x", "Labels": None}]
    klok, teller = [1000.0], [_stats(0, 5_000_000_000, 0, 0, 0)]

    def docker(path):
        if path.startswith("/containers/json"):
            return rijen
        if path.endswith("/json"):
            return {"RestartCount": 7 if "bbb" in path else 0}
        return teller[0]
    root.fake.api = docker
    monkeypatch.setattr(monitor.time, "monotonic", lambda: klok[0])
    monitor._counters.clear()
    monitor.sample_containers()
    klok[0] += 10
    cpus = monitor.os.cpu_count() or 1
    # Een klein verschil op een grote teller moet zichtbaar zijn: 'docker stats' rondt dat weg.
    teller[0] = _stats(int(10e9 * cpus / 4), 5_000_000_000 + 1500, 500, 100, 200)
    rows = {r["name"]: r for r in monitor.sample_containers()}
    assert rows["web-1"]["cpu"] == 25.0 and rows["web-1"]["rx"] == 150 and rows["web-1"]["net"] == 200
    assert rows["web-1"]["read"] == 10 and rows["web-1"]["write"] == 20 and rows["web-1"]["mem"] == 80
    assert rows["web-1"]["health"] == "niet gezond" and rows["web-1"]["project"] == "web"
    assert rows["db-1"]["restarts"] == 7 and rows["oud-1"]["cpu"] == 0
    tekst = " ".join(f["tekst"] for f in monitor.findings())
    assert "db-1 herstart steeds" in tekst and "web-1 is niet gezond" in tekst and "oud-1" not in tekst
    assert "ct.web-1.cpu" in monitor.history("ct.web-1.")["series"]
    # Een herstarte container begint weer bij nul: geen negatieve snelheid. Een verdwenen container laat niets achter.
    klok[0] += 10
    teller[0] = _stats(0, 0, 0, 0, 0)
    assert monitor.sample_containers()[2]["net"] == 0
    rijen.clear()
    assert monitor.sample_containers() == [] and not monitor._counters


def test_docker_antwoordt_niet(root, monkeypatch, tmp_path):
    from glassos.apps import store
    from glassos.core import dockerapi
    from glassos.system import warnings
    monkeypatch.setattr(dockerapi, "SOCKET", str(tmp_path / "geen.sock"))
    root.fake.api = dockerapi.get
    assert monitor.sample_containers() == [] and monitor._latest["docker"] is False
    assert not warnings.current()                                   # zonder apps is Docker niet nodig
    store.save("demo", "services:\n  a:\n    image: x\n")
    assert [w["tekst"] for w in warnings.current()] == ["Docker antwoordt niet"]


def test_processen_worden_alleen_op_verzoek_gelezen(proc_tree, monkeypatch):
    klok = [1000.0]
    monkeypatch.setattr(processes.time, "monotonic", lambda: klok[0])
    monkeypatch.setattr(processes.time, "sleep", lambda s: klok.__setitem__(0, klok[0] + s))
    monkeypatch.setattr(processes, "_last", {})
    for name in ("_latest", "_prev", "_series"):                    # de verzonnen cijfers blijven in deze test
        monkeypatch.setattr(monitor, name, {})
    monitor._sample()
    assert not processes._last                                      # de achtergrondmeting laat processen met rust
    eerste = processes.listing()
    assert len(eerste) == 2 and klok[0] == 1000.5                   # eerste keer: twee metingen kort na elkaar
    klok[0] += 1
    assert processes.listing() is eerste                            # vlak erna: zelfde antwoord
    klok[0] += 5
    assert processes.listing() is not eerste and klok[0] == 1006.5
