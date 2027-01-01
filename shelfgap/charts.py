"""The lists that you imported, each kept as it was published, and one ranking made from all of them.

A movie gets points from every list it is on. First place is worth 100, and each next place a little less. Only the
place counts, not how long the list is, so number 10 is worth the same in a top 10 as in a top 500. A list without an
order gives each of its titles what a title gets on average in a ranked list of that length, and at most what it gets
in a top 50, so that a short list without an order isn't worth a row of first places.
"""
import re

from . import importer, saved

LEANS = {"count": 60, "even": 60, "high": 12}  # the lower, the more a high place is worth. count goes by the number of lists first
FIELDS = saved.FIELDS


def link(text):
    """A web address that is safe to open, or nothing."""
    text = str(text or "").strip()[:1000]
    if re.match(r"[\w-]+(\.[\w-]+)+(/|$)", text):
        text = "https://" + text
    return text if re.match(r"https?://[^\s/]+\.[^\s]+$", text, re.I) else ""


def clean(rows):
    """The rows of a list from the browser: the title, its place, and what you said about it."""
    out = []
    for n, (row, r) in enumerate(zip(saved.clean(rows), rows), 1):
        place = r.get("rank")
        out.append({**{f: row[f] for f in FIELDS}, "key": row["got"], "no": row["no"], "rank": place if type(place) is int and 0 < place < 100000 else None})
    return out


def join(old, new):
    """The same list imported again takes the place of the old one, unless it is another page of it."""
    marks = {saved._mark(r) for r in old}
    both = sum(saved._mark(r) in marks for r in new)
    if both * 2 >= min(len(old), len(new)):
        return new
    return old + [r for r in new if saved._mark(r) not in marks]


def check(charts, items):
    """What the library has of each list now: {chart id: [{key, keys}]}, in the order of its rows.

    key is the title you have, and keys are likely matches that you still have to look at."""
    by_key = {i["key"] for i in items}
    spots = [(c["id"], r) for c in charts for r in c["rows"]]
    out = {c["id"]: [] for c in charts}
    for (number, r), m in zip(spots, importer.match([r for _, r in spots], items, fuzzy=False)):
        options = [k for k in m["keys"] if k not in r["no"]]
        key = r["key"] if r["key"] in by_key else options[0] if m["status"] == "owned" and options else None
        out[number].append({"key": key, "keys": [] if key else options})
    return out


def points(place, size, lean="even"):
    k = LEANS[lean]
    if place:
        return 100 * (k + 1) / (k + place)
    size = max(size, 50)
    return sum(100 * (k + 1) / (k + n) for n in range(1, size + 1)) / size


def _places(chart):
    """[(row, place or None)], where the best place counts if a title is in the list twice."""
    rows = chart["rows"]
    if not chart["ranked"]:
        return [(r, None) for r in rows]
    given = sum(bool(r["rank"]) for r in rows) >= 0.8 * len(rows)
    last, out = 0, []
    for n, r in enumerate(rows, 1):
        last = (r["rank"] or last + 1) if given else n
        out.append((r, last))
    return out


def combine(charts, items, lean="even"):
    """One row per title: {title, year, ..., key, maybe, points, places: [[chart, place or None, points]]}, best first."""
    by_key = {i["key"]: i for i in items}
    spots = [(c, r, place) for c in charts for r, place in _places(c)]
    matched = importer.match([r for _, r, _ in spots], items, fuzzy=False)
    found, by_id, by_name = [], {}, {}

    def title(e, mine, maybe):
        """The row for this title. Lists know a movie by different numbers, so the name and year join them too."""
        e = {**{f: e[f] for f in FIELDS}, **({} if not mine else {"title": mine["title"], "year": mine["year"], "imdb": mine["imdb"] or e["imdb"], "tmdb": mine["tmdb"] or e["tmdb"], "kind": mine["type"], "original": mine["original"] or ""})}
        ids = [("key", mine["key"])] if mine else []
        ids += [(e["kind"] if e["kind"] == "show" else "movie", e["tmdb"])] if e["tmdb"] else []
        ids += [e["imdb"]] if e["imdb"] else []
        names = {importer.loose(e["title"]), importer.loose(e["original"])} - {""}
        row = next((by_id[i] for i in ids if i in by_id), None)
        if row is None:
            near = {id(r): r for n in names for r in by_name.get(n, []) if not any(r[f] and e[f] and r[f] != e[f] for f in ("tmdb", "imdb", "kind"))}.values()
            if e["year"]:
                close = [r for r in near if r["year"] and abs(r["year"] - e["year"]) <= 1]
                row = min(close, key=lambda r: abs(r["year"] - e["year"]), default=None)
            elif len(near) == 1:
                row = next(iter(near))
        if row is None:
            row = {**e, "key": None, "maybe": None, "places": {}}
            found.append(row)
        for f in FIELDS:
            row[f] = row[f] or e[f]
        if mine and not row["key"]:
            row.update(key=mine["key"], rating=mine["rating"], title=mine["title"], year=mine["year"])
        row["maybe"] = row["maybe"] or maybe
        for i in ids:
            by_id[i] = row
        for n in names:
            if not any(r is row for r in by_name.setdefault(n, [])):
                by_name[n].append(row)
        return row

    # Titles without a year join the others last, when it is clear how many have that name.
    order = sorted(range(len(spots)), key=lambda n: (not (spots[n][1]["year"] or matched[n]["status"] == "owned" or spots[n][1]["key"] in by_key)))
    sizes = {c["id"]: len(c["rows"]) for c in charts}
    for n in order:
        (chart, r, place), m = spots[n], matched[n]
        options = [k for k in m["keys"] if k not in r["no"]]
        mine = by_key.get(r["key"]) or (by_key[options[0]] if m["status"] == "owned" and options else None)
        row = title(r, mine, None if mine else next(iter(options), None))
        old = row["places"].get(chart["id"])
        if old is None or place and place < old:
            row["places"][chart["id"]] = place or 0
    for row in found:
        row["places"] = sorted(([c, place or None, round(points(place, sizes[c], lean), 1)] for c, place in row["places"].items()), key=lambda p: (-p[2], p[0]))
        row["points"] = round(sum(p[2] for p in row["places"]), 1)
        if row["key"]:
            row["maybe"] = None
    # Equal points: more lists first, then the best place, then the best rated.
    found.sort(key=lambda r: (-len(r["places"]) if lean == "count" else 0, -r["points"], -len(r["places"]), min((p[1] or 9999 for p in r["places"])), -(r.get("rating") or 0), importer.loose(r["title"])))
    return found
