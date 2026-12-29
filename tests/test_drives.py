import json
import os
import subprocess
import sys
import time

from shelfgap import drives
from shelfgap.store import Store

NOW = 1_800_000_000


def ata(**raw):
    ids = {"a" + str(n): 0 for n in (5, 187, 197, 198)} | raw
    return {"read": NOW, "smart": {"smart_status": {"passed": True}, "temperature": {"current": 38}, "power_on_time": {"hours": 900},
            "ata_smart_attributes": {"table": [{"id": int(k[1:]), "raw": {"value": v}} for k, v in ids.items()]}}}


def test_verdicts():
    hdd = {"kind": "hard disk", "file_errors": 0}
    ok = drives.health(hdd, ata(), now=NOW)
    assert (ok["state"], ok["temperature"], ok["bad"], ok["reasons"]) == ("good", 38, 0, [])
    assert drives.health(hdd, ata(a197=8), now=NOW)["state"] == "watch"
    grown = drives.health(hdd, ata(a5=20), {"bad": 4, "day": "2026-12-01"}, NOW)
    assert grown["state"] == "bad" and "4 on 2026-12-01, 20 now" in grown["reasons"][0]
    failing = ata()
    failing["smart"]["smart_status"]["passed"] = False
    assert drives.health(hdd, failing, now=NOW)["state"] == "bad"
    assert "two days" in drives.health(hdd, ata(), now=NOW + 3 * drives.DAY)["reasons"][0]
    assert drives.health(hdd, ata(), now=NOW + 8 * drives.DAY)["setup"] is False
    # A USB case that hides the report is unknown, never healthy.
    quiet = drives.health(hdd, {"read": NOW, "smart": {}}, now=NOW)
    assert (quiet["state"], quiet["told"], quiet["setup"]) == ("unknown", False, True)
    assert drives.health(hdd, None, now=NOW)["setup"] is False
    assert drives.health({"kind": "hard disk", "file_errors": 2}, None, now=NOW)["state"] == "watch"
    worn = {"read": NOW, "smart": {"smart_status": {"passed": True}, "nvme_smart_health_information_log": {
        "critical_warning": 0, "percentage_used": 3, "available_spare": 0, "available_spare_threshold": 5, "media_errors": 0, "data_units_written": 1000}}}
    out = drives.health({"kind": "SSD"}, worn, now=NOW)
    assert out["state"] == "bad" and out["written"] == 512000000


def test_contents_and_pace():
    rows = [{"path": "/"}, {"path": "/mnt/films"}]
    f = lambda item, path, size, days: {"item": item, "section": 1, "path": path, "size": size, "added": NOW - days * drives.DAY}  # noqa: E731
    files = [f(1, "/mnt/films/a.mkv", 90, 10), f(1, "/mnt/films/a2.mkv", 90, 60), f(2, "/mnt/films/b", 5, 400), f(3, "/mnt/filmsextra/c", 7, 1)]
    out = drives.contents(rows, "/mnt/films", files, NOW)
    assert out["titles"] == [[1, 180, 2], [2, 5, 1]] and out["libraries"] == [[1, 185]]
    assert (out["month"], out["quarter"], sum(out["months"].values())) == (90, 180, 185)
    assert drives.pace([], out, NOW) == {"rate": 2, "from": "added", "days": 90}
    log = [{"at": NOW - 40 * drives.DAY, "used": 100}, {"at": NOW, "used": 500}]
    assert drives.pace(log, out, NOW) == {"rate": 10, "from": "measured", "days": 40}
    assert drives.pace(log[1:], drives.contents(rows, "/mnt/films", files[:1], NOW), NOW) is None


def test_log(tmp_path):
    s = Store(str(tmp_path))
    s.log_drive("2026-12-29", "/", 1, 5, 10, 40, 0, 1)
    s.log_drive("2026-12-29", "/", 2, 6, 10, None, None, None)
    (row,) = s.drive_log("/")
    assert (row["at"], row["used"], row["temperature"], row["bad"], row["wear"]) == (2, 6, 40, 0, 1)


def test_hardware(tmp_path):
    disk = tmp_path / "devices/pci0/usb4/4-2/block/sda"
    for name, text in {"sda1/partition": "1", "queue/rotational": "1", "device/model": "Expansion HDD   "}.items():
        (disk / name).parent.mkdir(parents=True, exist_ok=True)
        (disk / name).write_text(text + "\n")
    (tmp_path / "dev/block").mkdir(parents=True)
    (tmp_path / "dev/block/8:1").symlink_to(disk / "sda1")
    (tmp_path / "fs/ext4/sda1").mkdir(parents=True)
    (tmp_path / "fs/ext4/sda1/errors_count").write_text("0\n")
    got = drives.hardware("8:1", str(tmp_path))
    assert (got["disk"], got["model"], got["kind"], got["usb"], got["file_errors"]) == ("sda", "Expansion HDD", "hard disk", True, 0)
    assert drives.hardware("9:9", str(tmp_path)) == {}


def test_collector(tmp_path):
    """With stand-ins for lsblk and smartctl: one good disk, one hidden behind USB, one asleep."""
    bins, out = tmp_path / "bin", tmp_path / "out"
    bins.mkdir()
    out.mkdir()
    (bins / "lsblk").write_text('#!/bin/sh\necho \'{"blockdevices":[{"name":"nvme0n1","type":"disk"},{"name":"sda","type":"disk"},{"name":"sdb","type":"disk"},{"name":"loop0","type":"loop"}]}\'\n')
    good = json.dumps({"serial_number": "SECRET", **ata()["smart"]})
    (bins / "smartctl").write_text(f"""#!/bin/sh
case "$*" in
  *nvme0n1) echo '{good}';;
  *sdb) echo '{{"smartctl":{{"messages":[{{"string":"Device is in STANDBY mode, exit(2)"}}]}}}}'; exit 2;;
  *) echo '{{"smartctl":{{"messages":[{{"string":"Unknown USB bridge"}}]}}}}'; exit 1;;
esac
""")
    for f in bins.iterdir():
        f.chmod(0o755)
    (out / "sdb.json").write_text('{"read": 5}')
    script = os.path.join(os.path.dirname(__file__), "../shelfgap/health.py")
    r = subprocess.run([sys.executable, "-I", script, str(out), "--once"], env={"PATH": f"{bins}:/usr/bin:/bin"}, capture_output=True, text=True, check=True)
    assert "nvme0n1: healthy" in r.stdout and "sda: does not share" in r.stdout and "sdb: asleep" in r.stdout
    saved = (out / "nvme0n1.json").read_text()
    assert "SECRET" not in saved and json.loads(saved)["read"] > time.time() - 60
    assert json.loads((out / "sda.json").read_text())["smart"] == {} and (out / "sdb.json").read_text() == '{"read": 5}'
    assert drives.health({}, drives.health_file(str(out), "nvme0n1"))["state"] == "good"
