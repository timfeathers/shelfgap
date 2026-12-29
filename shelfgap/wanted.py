"""Movies missing from a series, and one list of everything you're missing, using TMDB."""
import time

from . import importer, people, saved
from .importer import _entry, tmdb_get
from .plex import PlexError

DAY = 86400
LOOK_AGAIN = 90 * DAY   # a film can join a series when a sequel is announced
SERIES_AGE = 14 * DAY   # how old a series or a person's list of films may get


def ask(path, key, pause=1.0, **params):
    """Like tmdb_get, but patient, because this runs unattended over thousands of titles. None if there is no such thing."""
    for attempt in range(4):
        try:
            return tmdb_get(path, key, **params)
        except ValueError:
            return None
        except PlexError:
            if attempt == 3:
                raise
            time.sleep(pause * 4 ** attempt)


def mark(item):
    return f"movie:{item['tmdb']}" if item["tmdb"] else item["imdb"]


def _film(part):
    return {"tmdb": part["id"], "title": part.get("title") or "", "original": part.get("original_title") or "", "date": part.get("release_date") or "",
            "poster": part.get("poster_path") or "", "votes": part.get("vote_count") or 0, "score": part.get("vote_average") or 0}


def refresh(store, key, progress=lambda done, total: None, pause=0.05):
    """Learn which series each movie belongs to. Every answer is saved at once, so a restart loses nothing."""
    now = int(time.time())
    known = store.movie_series()
    marks = {mark(i) for i in store.for_matching() if i["type"] == "movie"} - {None}
    todo = sorted(m for m in marks if m not in known or not known[m]["series"] and now - known[m]["at"] > LOOK_AGAIN)
    for n, m in enumerate(todo):
        progress(n, len(todo))
        number = m[6:] if m.startswith("movie:") else None
        if not number:
            hits = (ask(f"find/{m}", key, external_source="imdb_id") or {}).get("movie_results") or []
            number = hits[0]["id"] if hits else None
        movie = ask(f"movie/{number}", key) if number else None
        series = (movie or {}).get("belongs_to_collection") or {}
        store.save_movie_series(m, number, series.get("id"), now)
        time.sleep(pause)
    progress(len(todo), len(todo))
    have = store.series()
    for number in sorted({s["series"] for m, s in store.movie_series().items() if s["series"] and m in marks}):
        if number not in have or now - have[number]["at"] > SERIES_AGE:
            found = ask(f"collection/{number}", key)
            if found:
                store.save_series(number, found.get("name") or "", found.get("poster_path") or "", [_film(p) for p in found.get("parts") or []], now)
            time.sleep(pause)
    for person in store.followed():
        if now - person["at"] > SERIES_AGE:
            films = people.credits(person["id"], key)
            store.follow(person["id"], person["name"], [f for f in films if f["main"]], now)
            time.sleep(pause)
    store.set("series_checked", now)


def _year(date):
    return int(date[:4]) if date[:4].isdigit() else None


def _owned(films, items):
    """For each film: the key of your copy, and the key of a title of yours that might be it."""
    matched = importer.match([_entry(f["title"], _year(f["date"]), None, str(f["tmdb"]), "movie", f["original"]) for f in films], items, fuzzy=False)
    # Without a TMDB number in the library, the same title a year apart is probably the same film.
    unsure = {i["key"] for i in items if not i["tmdb"]}
    return [(m["keys"][0], None) if m["status"] == "owned" else (None, next((k for k in m["keys"] if k in unsure), None)) for m in matched]


def series(store, today=None, of=None):
    """Every series you own part of, in order of release, or only the one that a movie of yours belongs to."""
    today, items = today or time.strftime("%Y-%m-%d"), store.for_matching()
    marks, known, no = {mark(i) for i in items if i["type"] == "movie"}, store.movie_series(), store.unwanted()
    numbers = {}
    for i in items:
        if i["type"] == "movie" and mark(i) in known and known[mark(i)]["tmdb"]:
            numbers.setdefault(str(known[mark(i)]["tmdb"]), i["key"])
    mine = {s["series"] for m, s in known.items() if m in marks and s["series"]}
    if of is not None:
        own = next((mark(i) for i in items if i["key"] == of), None)
        mine &= {known.get(own, {}).get("series")}
    rows = [(n, s) for n, s in store.series().items() if n in mine]
    copies = iter(_owned([f for _, s in rows for f in s["parts"]], items))
    out = []
    for number, s in rows:
        parts = []
        for f in s["parts"]:
            key, maybe = next(copies)
            key = key or numbers.get(str(f["tmdb"]))
            parts.append({**f, "key": key, "maybe": None if key else maybe, "out": bool(f["date"]) and f["date"] <= today,
                          "skip": not key and f"movie:{f['tmdb']}" in no})
        parts.sort(key=lambda f: f["date"] or "9999")
        out.append({"id": number, "name": s["name"], "poster": s["poster"], "parts": parts, "ignored": f"series:{number}" in no})
    return out


def _marks(e):
    marks = [f"{e['kind'] or 'movie'}:{e['tmdb']}"] if e["tmdb"] else []
    marks += [e["imdb"]] if e["imdb"] else []
    return marks or [f"name:{importer.loose(e['title'])}|{e['year'] or ''}|{e['kind'] or ''}"]


def _clash(a, b):
    return any(a[f] and b[f] and a[f] != b[f] for f in ("tmdb", "imdb", "kind"))


def everything(store):
    """What is missing from your lists, series and followed people, each title once, with who wants it."""
    items, no, found, by_id, by_name = store.for_matching(), store.unwanted(), [], {}, {}

    def add(e, source, **more):
        ids = [m for m in _marks(e) if not m.startswith("name:")]
        # One list knows a film by its IMDb ID and another by its TMDB number, so the name and year join them.
        name = importer.loose(e["title"])
        row = next((by_id[i] for i in ids if i in by_id), None)
        if row is None and name and e["year"]:
            near = [r for r in by_name.get(name, []) if r["year"] and abs(r["year"] - e["year"]) <= 1 and not _clash(r, e)]
            row = min(near, key=lambda r: abs(r["year"] - e["year"]), default=None)
        if row is None:
            row = {**{f: e[f] for f in saved.FIELDS}, "poster": "", "score": 0, "votes": 0, "date": "", "maybe": None, "from": []}
            found.append(row)
            by_name.setdefault(name, []).append(row)
        for f in saved.FIELDS:
            row[f] = row[f] or e[f]
        for f, v in more.items():
            row[f] = row[f] or v
        for i in ids:
            by_id[i] = row
        if source not in row["from"]:
            row["from"].append(source)

    for s in store.saved_all():
        source = {"type": "list", "kind": s["kind"], "key": s["key"], "name": s["name"]}
        for t in saved.check(s["rows"], items)[1]:
            if not t["skip"] and not t["sure"]:
                add({f: s["rows"][t["n"]][f] for f in saved.FIELDS}, source, maybe=next(iter(t["keys"]), None))
    films = [(f, {"type": "series", "key": s["id"], "name": s["name"]}, f["maybe"]) for s in series(store) if not s["ignored"]
             for f in s["parts"] if f["out"] and not f["key"]]
    followed = [(f, {"type": "person", "key": p["id"], "name": p["name"]}) for p in store.followed() for f in p["films"]]
    films += [(f, source, maybe) for (f, source), (key, maybe) in zip(followed, _owned([f for f, _ in followed], items)) if not key]
    for f, source, maybe in films:
        add(_entry(f["title"], _year(f["date"]), None, str(f["tmdb"]), "movie", f["original"]), source, maybe=maybe,
            **{k: f[k] for k in ("poster", "score", "votes", "date")})
    for row in found:
        row["marks"] = _marks(row)
        row["skip"] = any(m in no for m in row["marks"])
    return found
