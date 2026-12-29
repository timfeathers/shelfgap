"""Remember imported lists, so titles that were missing can be added once Plex has them.

A saved list is {"name", "rows"}. Each row is one title from the source, in its order:
title, year, imdb, tmdb, kind, original, plus
  got   the Plex key that was added for it, or None while it is still missing
  skip  True if the user doesn't want it
  no    Plex keys the user said are not this title
  src   the TMDB list it came from, if Shelfgap follows that list
  left  True once it is no longer on that TMDB list
"""
from .importer import fold, match

FIELDS = ("title", "year", "imdb", "tmdb", "kind", "original")


def clean(rows):
    """Keep only what we expect from the browser."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows) or len(rows) > 5000:
        raise ValueError("Expected a list of titles")
    out = []
    for r in rows:
        row = {f: str(r[f])[:500] if r.get(f) else None for f in FIELDS}
        row["title"], row["original"] = row["title"] or "", row["original"] or ""
        row["year"] = r["year"] if type(r.get("year")) is int else None
        row["got"] = r["got"] if type(r.get("got")) is int else None
        row["skip"] = bool(r.get("skip"))
        row["no"] = [k for k in r.get("no") or [] if type(k) is int]
        out.append(row)
    return out


def _mark(row):
    return row["imdb"] or (row["kind"], row["tmdb"]) if row["imdb"] or row["tmdb"] else (fold(row["title"]), row["year"])


def merge(old, new):
    """Importing into the same list again updates its rows and adds the ones it didn't have."""
    rows, at = [dict(r) for r in old], {}
    for n, r in enumerate(rows):
        at.setdefault(_mark(r), n)
    for r in new:
        if _mark(r) in at:
            mine = rows[at[_mark(r)]]
            mine.update(got=r["got"] or mine["got"], skip=r["skip"], no=sorted({*mine["no"], *r["no"]}), src=r.get("src") or mine.get("src"), left=False)
        else:
            at[_mark(r)] = len(rows)
            rows.append(r)
    return rows


def follow(rows, entries, src):
    """Bring rows in line with the TMDB list they came from. Returns (rows, titles added, titles that left)."""
    rows, now = [dict(r) for r in rows], {_mark(e) for e in entries}
    left = [r for r in rows if r.get("src") == src and not r.get("left") and _mark(r) not in now]
    for r in left:
        r["left"] = True
    at, added, spot = {_mark(r): r for r in rows}, [], 0
    for e in entries:
        r = at.get(_mark(e))
        if r is None:
            r = at[_mark(e)] = {**clean([e])[0], "src": src}
            rows.insert(spot, r)
            added.append(r)
        elif r.get("left"):
            r["left"] = False
            added.append(r)
        spot = next(n for n, x in enumerate(rows) if x is r) + 1
    return rows, added, left


def check(rows, items, section=None):
    """Compare with the library now. Returns (number in the list, titles still open)."""
    if section is not None:
        items = [i for i in items if i["section"] == section]
    keys = {i["key"] for i in items}
    # A key can disappear, for example when a file was deleted. Then the title is missing again.
    todo = [n for n, r in enumerate(rows) if r["got"] not in keys and not r.get("left")]
    found = match([rows[n] for n in todo], items, fuzzy=False)
    out = []
    for n, m in zip(todo, found):
        r = rows[n]
        options = [k for k in m["keys"] if k not in r["no"]]
        out.append({"n": n, "title": r["title"] or r["imdb"] or "", "year": r["year"], "imdb": r["imdb"],
                    "tmdb": r["tmdb"], "kind": r["kind"], "original": r["original"], "skip": r["skip"],
                    "keys": options, "sure": m["status"] == "owned" and bool(options)})
    return sum(r["got"] in keys for r in rows), out


def before(rows, n):
    """Keys of the titles ranked above row n, nearest first."""
    return [r["got"] for r in reversed(rows[:n]) if r["got"]]
