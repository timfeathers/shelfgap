"""Renames files the way the naming page suggests, by way of the add-on in renamer.py, and helps Plex to keep up.

This works out the steps, and shows them first. The add-on takes them. Plex then finds the files under their new names. It
carries most things over by itself, but makes a new entry for a show whose folder changed, so what was set by hand on that
show is remembered and put back.
"""
import json
import os
import re
import socket
import threading
import time
from bisect import bisect_left
from collections import defaultdict

from .drives import ROOT
from .naming import SEASONLIKE
from .plex import PlexError

SOCKET = os.path.join(os.environ.get("RENAME_DIR", "/rename"), "socket")
MOST = {"worth": 25, "style": 100}  # titles in one batch
WAIT = 900         # seconds for Plex to find everything again
VIDEO = set(".3g2 .3gp .asf .avi .divx .dv .flv .iso .m2ts .m4v .mk3d .mkv .mov .mp4 .mpeg .mpg .mts .ogm .ogv .rmvb .ts .vob .webm .wmv".split())
EXTRA = re.compile(r"-(?:trailer|sample|behindthescenes|deleted|featurette|interview|scene|short|other)(?:-?\d+)?$", re.I)
NOTE = "Old names"  # the text file, which renamer.py knows too
BY_HAND = "another number than Plex shows"  # Plex or the file is wrong, and a new name would settle it blindly


class Off(Exception):
    """The add-on isn't there."""
    def __str__(self):
        return "The add-on for renaming doesn't answer."


def ask(what, path=None):
    """One question to the add-on."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(120)
            s.connect(path or SOCKET)
            s.sendall(json.dumps(what).encode() + b"\n")
            with s.makefile("rb") as f:
                return json.loads(f.readline())
    except (OSError, ValueError) as e:
        raise Off(str(e))


def ready(roots, path=None):
    """"on" if the add-on can rename in at least one of these folders, "read" if it may only read, "off" if it isn't there."""
    try:
        can = ask({"op": "hello", "paths": [r.rstrip("/") for r in roots if r.startswith("/")]}, path).get("can", {})
    except Off:
        return "off", {}
    return "on" if any(can.values()) else "read", can


# --- working out the steps -----------------------------------------------------

class Problem(ValueError):
    """Why a title can't be renamed."""


class _Disk:
    """What the drive will look like after the steps so far. Folders are read when they are needed."""
    def __init__(self, root):
        self.root, self.steps, self.seen = root, [], {"": {}}

    def names(self, folder):
        """{name: where it really is now} of a folder, or None if there is no such folder."""
        if folder not in self.seen:
            up, _, name = folder.rpartition("/")
            there = self.names(up).get(name) if up in self.seen and up else folder
            if not there or not os.path.isdir(self.root + there):
                return {}
            try:
                self.seen[folder] = {x: f"{there}/{x}" for x in os.listdir(self.root + there)}
            except OSError:
                raise Problem("Shelfgap can't look into its folder.")
        return self.seen[folder]

    def exists(self, path):
        up, _, name = path.rpartition("/")
        return name in self.names(up)

    def move(self, a, b):
        (up, _, name), (up2, _, name2) = a.rpartition("/"), b.rpartition("/")
        if self.exists(b):
            raise Problem(f"There already is something called {name2}.")
        self.names(up2)[name2] = self.names(up).pop(name)
        for f in [f for f in self.seen if (f + "/").startswith(a + "/")]:
            self.seen[b + f[len(a):]] = self.seen.pop(f)
        self.steps.append(["move", a, b])

    def make(self, folder, top):
        parts = folder.split("/")
        for n in range(top.count("/") + 2, len(parts) + 1):
            p = "/".join(parts[:n])
            if not self.exists(p):
                self.names(p.rpartition("/")[0])[parts[n - 1]] = None
                self.seen[p] = {}
                self.steps.append(["make", p])

    def drop(self, folder):
        up, _, name = folder.rpartition("/")
        self.names(up).pop(name)
        self.seen.pop(folder)
        self.steps.append(["drop", folder])


def _top(path, roots):
    return max((r.rstrip("/") for r in roots if path.startswith(r.rstrip("/") + "/")), key=len, default=None)


def rows_to_move(rows, state="worth"):
    """state is what the title is listed under. The style of a title that is worth fixing can follow later."""
    return [r for r in rows if r["level"] == state and BY_HAND not in r["why"]]


def plan(rows, mine, library, roots, root=None, state="worth", note=""):
    """The steps for one title.

    rows: what naming says about it. mine: {path: what naming wants, or None if it says nothing} for all its files.
    library: all paths in Plex, sorted. note: the day, to leave a text file with the old names. Returns {steps, files: [[old, new]], left: [folders that keep something]}."""
    todo = {r["path"]: r["want"] for r in rows_to_move(rows, state)}
    if not todo:
        raise Problem("Nothing here can be renamed.")
    tops = {_top(p, roots) for p in todo}
    if None in tops:
        raise Problem("Its files aren't in a folder of a Plex library.")
    disk, now = _Disk(ROOT if root is None else root), {p: p for p in mine}
    for p in sorted(todo):
        if not os.path.isfile(disk.root + p):
            raise Problem("Shelfgap can't find its files on the drive." if not os.path.lexists(disk.root + p) else "It isn't a plain file.")
    # Folders first. A folder is renamed as a whole if everything in it goes along, with the pictures and subtitles in it.
    sources = []  # folders that something left
    for deep in range(1, max(p.count("/") for p in todo) + 1):
        groups = defaultdict(set)
        for p in todo:
            parts = now[p].split("/")
            if deep < len(parts) - 1 and deep > _top(p, roots).count("/"):
                groups["/".join(parts[:deep + 1])].add(p)
        for a in sorted(groups):
            inside = [p for p in mine if now[p].startswith(a + "/")]
            wants = {"/".join(w.split("/")[:deep + 1]) if w.count("/") > deep else "" for p in inside if (w := todo.get(p) or mine[p]) is not None}
            b = next(iter(wants)) if len(wants) == 1 else ""
            holds, ends = {now[p].rpartition("/")[0] for p in inside}, {w.rpartition("/")[0] for p in inside if (w := todo.get(p) or mine[p]) is not None}
            if len(holds) == 1 and holds != {a} and SEASONLIKE.match(min(holds).rpartition("/")[2]) and not SEASONLIKE.match(a.rpartition("/")[2]) and ends == {b}:
                continue  # the season's own folder is deeper, and moves up in its turn
            if not b or a == b or b.rpartition("/")[0] != a.rpartition("/")[0]:
                b = next(iter(ends)) if holds == {a} and len(ends) == 1 else ""  # a season folder that goes to another folder
                if not b or (b + "/").startswith(a + "/"):
                    continue
            old = min(p[:len(p) - len(now[p]) + len(a)] if p.endswith(now[p][len(a):]) else "" for p in inside)  # what it is called now
            n = bisect_left(library, old + "/")
            while old and n < len(library) and library[n].startswith(old + "/") and library[n] in mine:
                n += 1
            if not old or n < len(library) and library[n].startswith(old + "/") or disk.exists(b):
                continue
            if (up := a.rpartition("/")[0]) != b.rpartition("/")[0]:
                disk.make(b.rpartition("/")[0], _top(inside[0], roots))
                sources.append(up)
            disk.move(a, b)
            for p in inside:
                now[p] = b + now[p][len(a):]
    # Then the files, with what belongs to them.
    for p in sorted(todo):
        a, b = now[p], todo[p]
        if a == b:
            continue
        folder, name = a.rsplit("/", 1)
        there, new = b.rsplit("/", 1)
        disk.make(there, _top(p, roots))
        stem, stem2 = os.path.splitext(name)[0], os.path.splitext(new)[0]
        others = [os.path.splitext(x)[0] for x in disk.names(folder) if x != name and _video(x)]
        if folder not in sources:
            sources.append(folder)
        along = [x for x in sorted(disk.names(folder)) if x != name and x.startswith(stem) and x[len(stem):][:1] in (".", "-") and not _video(x)
                 and not any(len(v) >= len(stem) and x.startswith(v) for v in others)]
        disk.move(a, b)
        now[p] = b
        for x in along:
            if len(os.fsencode(stem2 + x[len(stem):])) > 255:
                raise Problem("The new name of a file that belongs to it is too long.")
            disk.move(f"{folder}/{x}", f"{there}/{stem2}{x[len(stem):]}")
    left = []
    for folder in sorted(sources, key=lambda f: -f.count("/")):  # folders that are empty now, or only hold leftovers
        inner = folder
        while inner.count("/") > _top(folder + "/x", roots).count("/") and disk.exists(inner):
            if disk.names(inner):
                if inner == folder and not any(p.startswith(inner + "/") for p in now.values()):
                    left.append(inner)
                break
            disk.drop(inner)
            inner = inner.rpartition("/")[0]
    files = [[p, now[p]] for p in sorted(mine) if now[p] != p]
    if note:
        places = defaultdict(list)
        for old, new in files:
            folder = new.rpartition("/")[0]
            up, _, name = folder.rpartition("/")
            top = _top(new, roots)
            places[up if SEASONLIKE.match(name) and up != top else folder].append((old, new))
        for folder, pairs in sorted(places.items()):
            if folder == _top(folder + "/x", roots):  # not in the folder of the whole library
                continue
            n, name = 1, NOTE + ".txt"
            while disk.exists(f"{folder}/{name}"):
                n += 1
                name = f"{NOTE} {n}.txt"
            text = f"Shelfgap gave these files other names on {note}.\n" + "".join(f"\nNow: {new[len(folder) + 1:]}\nWas: {old[len(_top(old, roots)) + 1:]}\n" for old, new in pairs)
            disk.names(folder)[name] = None
            disk.steps.append(["note", f"{folder}/{name}", text])
    return {"steps": disk.steps, "files": files, "left": left}


def _video(name):
    base, ext = os.path.splitext(name)
    return ext.lower() in VIDEO and not EXTRA.search(base)


# --- one batch, from the drive to Plex ------------------------------------------

class Mover:
    """Runs one batch at a time, in the background. A batch is {titles: [{key, now, type, title, section, files, state, error}]}.

    key is what the notes of the add-on go by, now the key that Plex has for the title at the moment.

    The state of a title: "todo", "moved" (the files have their new names, Plex may not know yet), "done", "failed" or "undone"."""
    def __init__(self, store, plex, log, ask=ask):
        self.store, self.plex, self.log, self.ask = store, plex, log, ask
        self.lock, self.now = threading.Lock(), {"running": False, "done": 0, "total": 0, "say": "", "error": ""}
        for b in store.renames():
            if b["state"] == "running":  # Shelfgap was stopped halfway
                store.rename_put(b["id"], "stopped", b["data"])

    def start(self, work, *args):
        if not self.lock.acquire(blocking=False):
            raise ValueError("Shelfgap is still busy with other names.")
        self.now = {"running": True, "say": "Getting ready…", "done": 0, "total": 0, "error": ""}

        def go():
            try:
                work(*args)
            except Exception as e:
                self.log("Renaming stopped")
                self.now["error"] = str(e) if isinstance(e, (ValueError, Off, PlexError)) else f"It stopped with an error ({type(e).__name__})."
            finally:
                self.now["running"] = False
                self.lock.release()
        threading.Thread(target=go, daemon=True).start()

    def wait(self):
        while self.now["running"]:
            time.sleep(1)

    def rename(self, titles):
        """titles have steps as well, straight from plan()."""
        data = {"titles": [{**{k: t[k] for k in ("key", "type", "title", "section", "files")}, "now": t["key"], "state": "todo", "error": ""} for t in titles]}
        number = self.store.rename_add(int(time.time()), data)
        steps, p = {t["key"]: t["steps"] for t in titles}, self.plex()
        playing = p.playing()
        data["lists"] = self._lists(p, data["titles"])
        self.now.update(total=len(titles))
        off = None
        try:
            for t in data["titles"]:
                self.now.update(say=f"Renaming {t['title']}…")
                try:
                    if t["key"] in playing:
                        raise Problem("Someone is watching this. Try again later.")
                    if not {old for old, _ in t["files"]} <= p.files_of(t["type"], t["key"]):
                        raise Problem("Its files have changed since Shelfgap read them. Press Refresh library first.")
                    t["kept"] = p.keep(t["key"])
                    self.store.rename_put(number, "running", data)
                    r = self.ask({"op": "run", "batch": number, "key": t["key"], "steps": steps[t["key"]]})
                    if not r["ok"]:
                        raise Problem(r["error"] + (f" Not everything could be put back: {r['stuck']}" if r.get("stuck") else ""))
                    t["state"] = "moved"
                except (ValueError, PlexError) as e:
                    t.update(state="failed", error=str(e), kept=None)
                except Off as e:
                    off = e
                    break
                self.now["done"] += 1
                self.store.rename_put(number, "running", data)
            self.follow(data)
            if off:
                raise off
        finally:
            self._end(number, data)

    def undo(self, number):
        b = next((b for b in self.store.renames() if b["id"] == number), None)
        titles = [t for t in b["data"]["titles"] if t["state"] in ("moved", "done")] if b else []
        if not titles:
            raise ValueError("There is nothing to put back.")
        data, p = b["data"], self.plex()
        playing = p.playing()
        data["lists"] = self._lists(p, titles, 1)
        self.now.update(total=len(titles))
        self.store.rename_put(number, "running", data)
        try:
            for t in reversed(titles):
                self.now.update(say=f"Putting back {t['title']}…")
                if t["now"] in playing:
                    t["error"] = "Someone is watching this. Try again later."
                    continue
                try:
                    t["kept"] = t.get("kept") or p.keep(t["now"])  # an older one was never put back
                except PlexError:  # Plex may have lost it, which is no reason to keep the new names
                    pass
                r = self.ask({"op": "undo", "batch": number, "key": t["key"]})
                if r["ok"]:
                    t.update(state="back", error="")
                else:
                    t["error"] = r["error"]
                self.now["done"] += 1
                self.store.rename_put(number, "running", data)
            self.follow(data, back=True)
        finally:
            self._end(number, data)

    def _end(self, number, data):
        states = {t["state"] for t in data["titles"]}
        self.store.rename_put(number, "stopped" if states & {"todo", "moved", "back"} else "done" if "done" in states else "undone" if "undone" in states else "failed", data)

    def finish(self, number):
        """Help Plex along after Shelfgap was stopped, or after Plex took too long."""
        b = next((b for b in self.store.renames() if b["id"] == number), None)
        if not b:
            raise ValueError("There is nothing to finish.")
        data = b["data"]
        for t in data["titles"]:
            if t["state"] == "todo":  # it was busy with this one, or didn't get to it
                r = self.ask({"op": "undo", "batch": number, "key": t["key"]})
                t.update(error=r.get("error", "Shelfgap was stopped before it got to this."))
                if r["ok"]:
                    t["state"] = "failed"
        self.store.rename_put(number, "running", data)
        try:
            self.follow(data)
            self.follow(data, back=True)
        finally:
            self._end(number, data)

    def follow(self, data, back=False):
        """Have Plex look at the new places, wait until it knows them all, and put back what it dropped."""
        titles = [t for t in data["titles"] if t["state"] == ("back" if back else "moved")]
        if not titles:
            return
        p = self.plex()
        roots = [f for _, folders in p.folders() for f in folders if f]
        self.now.update(say="Plex is reading the new names…", done=0, total=len(titles))
        want = {t["key"]: [(new, old) if back else (old, new) for old, new in t["files"]] for t in titles}
        for t in titles:
            places = set()
            for _, new in want[t["key"]]:
                top = _top(new, roots)
                rest = new[len(top) + 1:].split("/") if top else []
                places.add("/".join([top, rest[0]]) if len(rest) > 1 else top or os.path.dirname(new))
            for place in sorted(places):
                p.scan(t["section"], place)
        since, again, todo, keys = time.time(), False, list(titles), {}
        while todo and time.time() < since + (240 if again and not p.busy() else WAIT):
            time.sleep(1)
            if p.busy() and time.time() < since + 120:
                continue
            for t in list(todo):
                last = want[t["key"]][-1][1]
                if p.at(t["section"], t["type"], last):
                    try:
                        entries = self._settle(p, t, want[t["key"]])
                        if entries is None:  # Plex doesn't know all of them yet
                            continue
                        keys.update(entries)
                        t.update(state="undone" if back else "done", kept=None)
                    except (PlexError, ValueError) as e:
                        t["error"] = f"The files are renamed, but Plex didn't take everything over: {e}"
                        t["state"] = "undone" if back else "done"
                    todo.remove(t)
                    self.now["done"] += 1
            if todo and not again and time.time() > since + 60 and not p.busy():
                again = True
                for t in todo:  # ask once more, for the whole library
                    p.scan(t["section"], _top(want[t["key"]][-1][1], roots) or "")
        # Plex takes playlists along. This makes sure.
        for number, rows in (data.get("lists") or {}).items():
            have = {r["key"] for r in p.rows("playlist", number)}
            if any(k in keys and keys[k] not in have for k in rows):
                p.refill(number, list(dict.fromkeys(keys.get(k, k) for k in rows)))
        for t in todo:
            t["error"] = "Plex hasn't found the files under these names yet."

    def _settle(self, p, t, files):
        kept = t.get("kept")
        items, entries, before = {}, {}, {f["path"]: f["entry"] for f in self.store.files()}
        for old, new in files:
            now = p.at(t["section"], t["type"], new)
            if not now:
                return None
            items[t["now"]] = now["item"]
            if old in before:
                entries[before[old]] = now["entry"]
        was, t["now"] = t["now"], items[t["now"]]
        self.store.moved(files, items, entries)
        if kept and t["now"] != was:
            if p.guid(t["now"])[0] != kept["guid"] and kept["guid"].startswith("plex://"):  # Plex took it for something else
                p.match(t["now"], kept["guid"], kept["title"])
                time.sleep(2)
            p.bring_back(t["now"], kept)
        return entries

    def _lists(self, p, titles, side=0):
        """{playlist: what is in it} for the playlists with something of these titles."""
        paths = {f[side] for t in titles for f in t["files"]}
        mine = {f["entry"] for f in self.store.files() if f["path"] in paths}
        rows = {x["key"]: [r["key"] for r in p.rows("playlist", x["key"])] for x in p.lists() if x["kind"] == "playlist" and not x["smart"]}
        return {str(k): r for k, r in rows.items() if mine & set(r)}
