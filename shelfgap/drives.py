"""The drives the container can see: free space, what is on them, and their health.

Everything here only reads. Linux itself tells the model, some temperatures and file system errors
under /sys. The drive's own health report (SMART) needs administrator rights, so a small job on the
server collects it (see health.sh) and leaves it in HEALTH_DIR.
"""
import glob
import json
import os
import re
import time
from collections import defaultdict

ROOT = os.environ.get("DRIVES_DIR", "/drives")
DAY = 86400
FORGOTTEN = 7 * DAY  # after this the add-on was probably turned off, so its last report is ignored
GONE_QUIET = 2 * DAY  # a health report older than this is too old to call a drive healthy


def _mounts():
    """Host path of everything mounted below ROOT, for example /mnt/films."""
    found = []
    try:
        with open("/proc/self/mountinfo", encoding="utf-8") as f:
            for line in f:
                point = line.split(" ")[4].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
                if point.startswith(ROOT + "/"):
                    found.append(point)
    except OSError:
        pass
    return sorted(set(found))


def drives(data_dir, sections=()):
    """One row per real drive. sections is [(library title, [host folders])]."""
    rows, seen = [], set()
    # Docker keeps the app's own data on the system drive, so that stands in for it.
    for point in [data_dir, *_mounts()]:
        try:
            dev, s = os.stat(point).st_dev, os.statvfs(point)
        except OSError:
            continue
        if dev in seen or not s.f_blocks:
            continue
        seen.add(dev)
        rows.append({"path": "/" if point == data_dir else point[len(ROOT):], "total": s.f_blocks * s.f_frsize,
                     "used": (s.f_blocks - s.f_bfree) * s.f_frsize, "free": s.f_bavail * s.f_frsize,
                     "libraries": [], "dev": f"{os.major(dev)}:{os.minor(dev)}"})
    for title, folders in sections:
        for folder in folders:
            best = home(rows, folder)
            if best and title not in best["libraries"]:
                best["libraries"].append(title)
    return rows


def home(rows, path):
    """The drive that holds a path."""
    fits = [r for r in rows if (path + "/").startswith(r["path"].rstrip("/") + "/")]
    return max(fits, key=lambda r: len(r["path"])) if fits else None


# --- hardware -------------------------------------------------------------

def _read(*parts):
    try:
        with open(os.path.join(*parts), encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _number(*parts):
    text = _read(*parts)
    return int(text) if re.fullmatch(r"-?\d+", text) else None


def hardware(dev, sys="/sys"):
    """What Linux knows about the disk behind a device number, without special rights."""
    part = os.path.realpath(os.path.join(sys, "dev/block", dev))
    if not os.path.isdir(part):
        return {}
    disk = os.path.dirname(part) if os.path.exists(os.path.join(part, "partition")) else part
    heat = [t for p in ("device/hwmon*/temp1_input", "device/hwmon/hwmon*/temp1_input", "device/device/hwmon/hwmon*/temp1_input")
            for t in [_number(f) for f in glob.glob(os.path.join(disk, p))] if t and 0 < t < 150000]
    fs = os.path.join(sys, "fs/ext4", os.path.basename(part))
    return {"disk": os.path.basename(disk), "model": _read(disk, "device/model"),
            "kind": "hard disk" if _read(disk, "queue/rotational") == "1" else "SSD",
            "usb": bool(re.search(r"/usb\d", disk)), "temperature": round(heat[0] / 1000) if heat else None,
            "file_errors": _number(fs, "errors_count"), "last_file_error": _number(fs, "last_error_time") or None}


def health_file(folder, disk):
    if not disk or not re.fullmatch(r"\w+", disk):
        return None
    try:
        data = json.loads(_read(folder, disk + ".json") or "null")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _dig(data, *keys):
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def health(hw, report, past=None, now=None):
    """A verdict in plain words. state is good, watch, bad or unknown; past is an older log row."""
    now = now or time.time()
    if now - (_dig(report, "read") or 0) > FORGOTTEN:
        report = None
    smart = _dig(report, "smart") or {}
    nvme = smart.get("nvme_smart_health_information_log") or {}
    table = _dig(smart, "ata_smart_attributes", "table") or []
    raw = {a.get("id"): _dig(a, "raw", "value") for a in table if isinstance(a, dict)}
    passed = _dig(smart, "smart_status", "passed")
    told = passed is not None and (bool(raw) or bool(nvme))
    read = _dig(report, "read") or 0
    temp = _dig(smart, "temperature", "current") if told and now - read < DAY else None
    temp = temp if temp else hw.get("temperature")
    tests = _dig(smart, "ata_smart_self_test_log", "standard", "table") or []
    bad = sum(raw.get(n) or 0 for n in (5, 197, 198)) if raw else nvme.get("media_errors")
    out = {"told": told, "read": read or None, "setup": report is not None, "passed": passed, "temperature": temp,
           "hours": _dig(smart, "power_on_time", "hours"), "bad": bad, "wear": nvme.get("percentage_used"),
           "written": nvme["data_units_written"] * 512000 if nvme.get("data_units_written") else None}
    serious, watch = [], []
    if passed is False:
        serious.append("The drive itself says it is failing. Copy anything you can't replace to another drive now.")
    if nvme.get("critical_warning"):
        serious.append("The SSD is reporting a critical warning.")
    if nvme and nvme.get("available_spare", 100) < (nvme.get("available_spare_threshold") or 0):
        serious.append("The SSD has almost no spare space left to replace worn parts.")
    if raw.get(197) or raw.get(198):
        n = max(raw.get(197) or 0, raw.get(198) or 0)
        watch.append(f"{n:,} {'spot' if n == 1 else 'spots'} on the disk can't be read reliably.")
    if raw.get(5):
        watch.append(f"The disk has replaced {raw[5]:,} worn-out {'spot' if raw[5] == 1 else 'spots'} with spare ones. "
                     "A small number that stays the same is fine.")
    if raw.get(187):
        watch.append(f"The disk failed to read something {raw[187]:,} {'time' if raw[187] == 1 else 'times'} in its life.")
    if nvme.get("media_errors"):
        watch.append(f"The SSD has counted {nvme['media_errors']:,} data errors.")
    if past and past.get("bad") is not None and bad is not None and bad > past["bad"]:
        serious.append(f"Damaged spots are growing: {past['bad']:,} on {past['day']}, {bad:,} now. Plan to replace this drive.")
    if (nvme.get("percentage_used") or 0) >= 80:
        watch.append(f"The SSD has used {nvme['percentage_used']}% of the writing it is rated for.")
    if tests and _dig(tests[0], "status", "passed") is False:
        serious.append("The drive's last self-test found a problem.")
    if hw.get("file_errors"):
        watch.append(f"Linux has logged {hw['file_errors']:,} file system {'error' if hw['file_errors'] == 1 else 'errors'} on this drive.")
    limit = 60 if hw.get("kind") == "hard disk" else 75
    if temp and temp >= limit:
        watch.append(f"It is running hot, at {temp} °C.")
    stale = told and now - read > GONE_QUIET
    if stale:
        watch.append("The last health reading is more than two days old, so this may be out of date.")
    out["reasons"] = serious + watch
    out["state"] = "bad" if serious else "watch" if watch else "good" if told else "unknown"
    return out


# --- what is on a drive -----------------------------------------------------

def contents(rows, path, files, now=None):
    """Sizes on one drive, from the files Plex lists: per library, per title, and per month added."""
    now = now or time.time()
    libraries, titles, months, recent, oldest = defaultdict(int), {}, defaultdict(int), defaultdict(int), now
    for f in files:
        where = home(rows, f["path"])
        if not where or where["path"] != path:
            continue
        size, added = f["size"], f["added"] or 0
        libraries[f["section"]] += size
        t = titles.setdefault(f["item"], [f["item"], 0, 0])
        t[1] += size
        t[2] += 1
        if added:
            oldest = min(oldest, added)
            months[time.strftime("%Y-%m", time.localtime(added))] += size
            for days in (30, 90):
                if now - added < days * DAY:
                    recent[days] += size
    return {"libraries": sorted(([k, v] for k, v in libraries.items()), key=lambda x: -x[1]),
            "titles": sorted(titles.values(), key=lambda t: -t[1]), "months": dict(months),
            "month": recent[30], "quarter": recent[90], "since": oldest}


def pace(log, found, now=None):
    """Bytes a day this drive is filling by, and how that is known. None if it can't be told yet."""
    now = now or time.time()
    if len(log) > 1:
        first = next((r for r in log if now - r["at"] < 92 * DAY), log[-1])
        span = (log[-1]["at"] - first["at"]) / DAY
        if span >= 28:
            return {"rate": (log[-1]["used"] - first["used"]) / span, "from": "measured", "days": round(span)}
    if found and now - found["since"] > 90 * DAY:
        return {"rate": found["quarter"] / 90, "from": "added", "days": 90}
    return None
