"""Titles that Plex may have wrong: not matched, matched to something else than the file says, or without a poster."""
import re
import time
from collections import defaultdict
from difflib import SequenceMatcher

from .importer import fold, loose

YEAR = re.compile(r"(?P<open>[\s._\-\[({]+)(?P<year>(?:19|20)\d\d)(?=$|[\s._\-\])},])")
SEASON = re.compile(r"^(?:season|series|staffel|saison|specials?|extras?|s|disc|disk|cd|dvd)[\s._-]*\d*$", re.I)
NOISE = re.compile(r"\{[^}]*\}|\[(?!(?:19|20)\d\d\])[^\]]*\]")


def reads(name):
    """The title and year in the name of a file or folder, or None without a year. A year in brackets counts most, and otherwise the last one."""
    name = NOISE.sub(" ", name).strip()
    found = [m for m in YEAR.finditer(name) if re.search(r"\w", name[:m.start()]) and int(m["year"]) <= time.localtime().tm_year + 1]
    if not found:
        return None
    m = next((m for m in found if m["open"][-1] in "(["), found[-1])
    return re.sub(r"[._]+", " ", name[:m.start()]).strip(" -"), int(m["year"])


def alike(a, b):
    a, b = loose(a), loose(b)
    if not a or not b:
        return not fold(a) and not fold(b)
    x, y = set(a.split()), set(b.split())
    return a.replace(" ", "") == b.replace(" ", "") or x <= y or y <= x or SequenceMatcher(None, a, b).ratio() >= 0.6


def _names(kind, path):
    parts = [p for p in re.split(r"[\\/]", path) if p]
    if kind == "movie":
        return [re.sub(r"\.\w{2,4}$", "", parts[-1]), *parts[-2:-1]] if parts else []
    folders = [p for p in parts[:-1] if not SEASON.match(p)]
    return folders[-1:]


def doubt(item, paths):
    """What a file is called, if that is another title or another year than Plex shows. None if it fits, or if the name doesn't tell."""
    for path in paths:
        said = [(n, r) for n in _names(item["type"], path) if (r := reads(n))]
        if not said:
            continue
        fits = False
        for _, (title, year) in said:
            close = abs(year - item["year"]) <= 1 if item["year"] else True
            fits = fits or close and any(alike(title, t) for t in (item["title"], item["original"]) if t) \
                or str(year) in item["title"] and alike(f"{title} {year}", item["title"])  # Wonder Woman 1984.mkv
        if not fits:
            name, (title, year) = said[0]
            return {"file": name, "said": title, "year": year, "far": bool(item["year"]) and abs(year - item["year"]) > 1}
    return None


def report(items, files, fine):
    """fine holds the keys that someone said are right."""
    paths = defaultdict(set)
    by = {i["key"]: i for i in items}
    for f in files:
        i = by.get(f["item"])
        if i:
            # One file stands for all in the same show folder.
            paths[i["key"]].add(f["path"] if i["type"] == "movie" else re.sub(r"[^\\/]*$", "x", f["path"]))
    out = []
    for i in items:
        trouble = (i["trouble"] or "").split()
        if "own" in trouble:  # home videos have nothing to be matched to
            continue
        row = {"key": i["key"], "fine": i["key"] in fine, "unmatched": "unmatched" in trouble, "poster": "poster" in trouble,
               "doubt": None if "unmatched" in trouble else doubt(i, sorted(paths[i["key"]]))}
        if row["unmatched"] or row["poster"] or row["doubt"]:
            out.append(row)
    return out
