"""A saved record of the library: what you have, where each file was and what is in your lists.

It isn't a backup of the files. It tells you what to replace if a drive fails."""
import csv
import io
import json
import os
import re
import time
import zipfile

from . import importer
from .importer import _entry

NAME = re.compile(r"\d{4}-\d\d-\d\d-\d{4}")
WEEKLY, MONTHLY, EVERY = 8, 12, 7 * 86400
IDS = ("title", "original", "year", "imdb", "tmdb")


def _csv(head, rows):
    out = io.StringIO()
    # Spreadsheets run a cell that starts like a formula, so those get a quote mark in front.
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else "" if v is None else v  # noqa: E731
    csv.writer(out).writerows([head, *([safe(v) for v in r] for r in rows)])
    return "\ufeff" + out.getvalue()


def make(store, lists, folder, now=None):
    """lists holds {title, kind, items: [{title, year}]}. Returns the name of the new record."""
    now = now or time.time()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    name = time.strftime("%Y-%m-%d-%H%M", time.localtime(now))
    library = store.library()
    sections, owned = {s["id"]: s["title"] for s in library["sections"]}, store.owned()
    ids, titles = {i["key"]: i for i in store.for_matching()}, {i["key"]: i["title"] for i in library["items"]}
    files, size = store.files(), {}
    for f in files:
        size[f["item"]] = size.get(f["item"], 0) + f["size"]
    items = sorted(library["items"], key=lambda i: importer.fold(i["sort_title"]))
    episodes = [(key, *e) for key, rows in owned.items() for e in sorted(rows, key=lambda e: (e[0], e[1]))]
    keep = [{"key": i["key"], "type": i["type"], "size": size.get(i["key"], 0), **{f: ids[i["key"]][f] for f in IDS}} for i in items]
    day = lambda at: time.strftime("%Y-%m-%d", time.localtime(at)) if at else ""  # noqa: E731
    sheet = lambda kind: _csv(["Title", "Year", "Library", "Size in GB", "Resolution" if kind == "movie" else "Episodes", "Added", "Watched", "IMDb ID", "TMDB ID"], [  # noqa: E731
        [i["title"], i["year"], sections.get(i["section"]), round(size.get(i["key"], 0) / 1e9, 2), i["resolution"] if kind == "movie" else i["episodes"], day(i["added"]),
         "yes" if i["watched"] else "", ids[i["key"]]["imdb"], ids[i["key"]]["tmdb"]] for i in items if i["type"] == kind])
    about = {"made": int(now), "movies": sum(i["type"] == "movie" for i in items), "shows": sum(i["type"] == "show" for i in items),
             "episodes": len(episodes), "lists": len(lists), "size": sum(size.values())}
    path = os.path.join(folder, name + ".zip")
    with zipfile.ZipFile(path + ".part", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("movies.csv", sheet("movie"))
        z.writestr("tv shows.csv", sheet("show"))
        z.writestr("episodes.csv", _csv(["Show", "Season", "Episode", "Title", "Aired"], [[titles.get(k, ""), *e] for k, *e in episodes]))
        z.writestr("files.csv", _csv(["Title", "File", "Size in bytes", "Added"], [[titles.get(f["item"], ""), f["path"], f["size"], day(f["added"])] for f in files]))
        z.writestr("lists.csv", _csv(["List", "Kind", "Position", "Title", "Year"], [[x["title"], x["kind"], n, i["title"], i["year"]] for x in lists for n, i in enumerate(x["items"], 1)]))
        z.writestr("record.json", json.dumps({"items": keep, "episodes": [e[:4] for e in episodes]}))
        z.comment = json.dumps(about).encode()
    os.chmod(path + ".part", 0o600)
    os.replace(path + ".part", path)
    prune(folder)
    return name


def listing(folder):
    """Every record, newest first."""
    out = []
    for f in sorted(os.listdir(folder) if os.path.isdir(folder) else [], reverse=True):
        if f.endswith(".zip") and NAME.fullmatch(f[:-4]):
            try:
                with zipfile.ZipFile(os.path.join(folder, f)) as z:
                    out.append({"name": f[:-4], "bytes": os.path.getsize(os.path.join(folder, f)), **json.loads(z.comment)})
            except (zipfile.BadZipFile, ValueError, OSError):
                continue
    return out


def prune(folder):
    """Keep the newest ones, one a month for a year, and always the fullest one: after a drive failure, that is the one you need."""
    rows = listing(folder)
    months = {}
    for r in rows:
        months[r["name"][:7]] = r["name"]
    keep = {r["name"] for r in rows[:WEEKLY]} | {months[m] for m in sorted(months, reverse=True)[:MONTHLY]}
    if rows:
        keep.add(max(rows, key=lambda r: (r["movies"] + r["shows"] + r["episodes"], r["made"]))["name"])
    for r in rows:
        if r["name"] not in keep:
            os.remove(os.path.join(folder, r["name"] + ".zip"))


def path_of(folder, name):
    path = os.path.join(folder, name + ".zip")
    return path if NAME.fullmatch(name) and os.path.isfile(path) else None


def gone(store, path):
    """What the record has and the library doesn't have any more."""
    with zipfile.ZipFile(path) as z:
        old = json.loads(z.read("record.json"))
    items, owned = store.for_matching(), store.owned()
    same = {(i["key"], i["title"]) for i in items}
    found = importer.match([_entry(i["title"], i["year"], i["imdb"], i["tmdb"], "show" if i["type"] == "show" else "movie", i["original"] or "") for i in old["items"]], items, fuzzy=False)
    titles, now = [], {}
    for i, m in zip(old["items"], found):
        if (i["key"], i["title"]) in same:
            now[i["key"]] = [i["key"]]
        elif m["status"] == "owned":
            now[i["key"]] = m["keys"]
        else:
            titles.append({**{f: i[f] for f in IDS}, "kind": i["type"], "size": i["size"]})
    lost, names = {}, {i["key"]: i for i in old["items"]}
    have = {key: {e[:2] for k in keys for e in owned.get(k, [])} for key, keys in now.items()}
    for key, season, number, title in old["episodes"] if owned else []:
        if key in now and (season, number) not in have[key]:
            lost.setdefault(key, []).append({"season": season, "number": number, "title": title, "aired": ""})
    return {"titles": titles, "episodes": [{"key": now[k][0], "title": names[k]["title"], "year": names[k]["year"], "episodes": e} for k, e in lost.items()]}
