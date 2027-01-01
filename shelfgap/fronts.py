"""Short names of folders, which stand in front of the playlists made from them: "CC" for "Corner Cinema", so "CC Kate".

Plex shows only the start of a name below a poster, so a long name in front hides the part that tells lists apart.
"""
from collections import Counter

from .importer import fold

LONGEST = 12


def tidy(code):
    return " ".join(str(code or "").split())


def join(code, name):
    return f"{code} {name}" if code else name


def known(folders, names):
    """What can stand in front of a playlist's name, and the folder it means: {folded words: folder}"""
    out = {}
    for folder, f in folders.items():
        for words in [*f.get("old", []), f.get("code") or ""]:
            if fold(words):
                out[fold(words)] = folder
    return {**out, **{fold(f): f for f in names if fold(f)}}


def plain(title, fronts):
    """The folded name with the folder's own name in front, whichever way the playlist says it."""
    name = fold(title) or title.strip().casefold()
    for front in sorted(fronts, key=len, reverse=True):
        if name.startswith(front + " "):
            return fold(fronts[front]) + name[len(front):]
    return name


def _split(title, name):
    """What stands in front of the name in the title, or None if the title doesn't end with the name."""
    if not name or not title.casefold().endswith(name.casefold()) or len(title) < len(name):
        return None
    front = title[:len(title) - len(name)]
    return front if not front or not front[-1].isalnum() else None


def plan(charts, folder, playlists, code, fronts, placed=()):
    """The new names of the playlists made from the lists of a folder: ([{key, now, want, chart}], [names that stay], [old fronts]).

    placed has the playlists you put in a folder yourself. One that lost its link to its list is found by its name. A playlist you gave a name of your own keeps it."""
    there = {p["key"]: p for p in playlists if not p["smart"]}
    uses = {}
    for c in charts:
        for x in c["lists"]:
            if x["kind"] == "playlist" and x["key"] in there:
                uses.setdefault(x["key"], []).append(c)
    placed = {key: f for (kind, key), f in dict(placed).items() if kind == "playlist"}
    mine = {key: some[0] for key, some in uses.items() if len(some) == 1 and placed.get(key, some[0]["folder"]) == folder}
    found = {key: _split(there[key]["title"], c["name"]) for key, c in mine.items()}
    count = Counter(f for f in found.values() if f)
    usual = count.most_common(1)[0][0] if count else ""
    ways = {fold(f) for f in count} | {w for w, f in fronts.items() if f == folder}
    for c in charts:
        if c["folder"] != folder or c["id"] in {m["id"] for m in mine.values()}:
            continue
        for key, p in there.items():
            front = _split(p["title"], c["name"]) if key not in uses and placed.get(key, folder) == folder else None
            if front and fold(front) in ways:
                mine[key], found[key] = c, front
                break
    rows, left = [], []
    for key, c in mine.items():
        now = there[key]["title"]
        if found[key] is not None:
            want = join(code, c["name"])
        elif usual and now.startswith(usual) and now[len(usual):].strip():
            want = join(code, now[len(usual):].strip())
        else:
            left.append(now)
            continue
        if want != now:
            rows.append({"key": key, "now": now, "want": want, "chart": c["id"]})
    return sorted(rows, key=lambda r: fold(r["want"])), sorted(left), sorted({f.strip(" :-–—|·") for f in count if fold(f)})
