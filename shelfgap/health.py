"""The optional drive health add-on: a second container that saves each disk's own health report.

It is the only part of Shelfgap that can reach the disks, so it is kept small, has no network, and
imports nothing else from the app. It only asks the disks questions: no tests are started, and no
setting or data is changed. Serial numbers are left out of what is saved.

    python -I health.py FOLDER [--once]
"""
import json
import os
import subprocess
import sys
import time

KEEP = ("smart_status", "temperature", "power_on_time", "power_cycle_count", "ata_smart_attributes",
        "ata_smart_self_test_log", "nvme_smart_health_information_log", "rotation_rate")


def run(*command):
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    return json.loads(done.stdout or "{}")


def ask(disk, *kind):
    # A sleeping disk is left asleep.
    return run("smartctl", "--json", "-n", "standby", "-i", "-H", "-A", "-l", "selftest", *kind, "/dev/" + disk)


def words(data):
    return " ".join(m.get("string", "") for m in data.get("smartctl", {}).get("messages", []))


def told(data):
    return "smart_status" in data and ("ata_smart_attributes" in data or "nvme_smart_health_information_log" in data)


def asleep(data):
    return not told(data) and "STANDBY" in (words(data) + json.dumps(data.get("power_mode", ""))).upper()


def look(folder):
    disks = [d["name"] for d in run("lsblk", "--json", "-dno", "NAME,TYPE")["blockdevices"]
             if d["type"] == "disk" and not d["name"].startswith(("zram", "ram", "nbd"))]
    for disk in disks:
        target = os.path.join(folder, disk + ".json")
        try:
            data = ask(disk)
            if not told(data) and not asleep(data):
                other = ask(disk, "-d", "sat")  # for USB cases that smartctl doesn't know
                data = other if told(other) or asleep(other) else data
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"{disk}: {type(e).__name__}", file=sys.stderr, flush=True)
            continue
        if asleep(data):
            print(f"{disk}: asleep, so it was left alone", flush=True)
            continue
        out = {"read": int(time.time()), "smart": {k: data[k] for k in KEEP if k in data}}
        with open(target + ".new", "w", encoding="utf-8") as f:
            json.dump(out, f)
        os.chmod(target + ".new", 0o644)
        os.replace(target + ".new", target)
        passed = data.get("smart_status", {}).get("passed")
        print(f"{disk}: " + ("does not share its health report" if not told(data) else "healthy" if passed else "reports a problem"), flush=True)


def main(folder, once):
    while True:
        try:
            look(folder)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            print(f"Could not look at the disks: {e}", file=sys.stderr, flush=True)
        if once:
            return
        time.sleep(3600)


if __name__ == "__main__":
    main(sys.argv[1], "--once" in sys.argv)
