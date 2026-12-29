"""Which movies a person made that you don't own, from TMDB."""
import time

from . import importer
from .importer import _entry, tmdb_get
from .plex import PlexError

DOCUMENTARY = 99
WRITING = {"Writer", "Screenplay", "Story", "Author", "Novel", "Teleplay"}
KNOWN_ENOUGH = 20  # votes on TMDB; below this it is mostly shorts, student films and duplicates


def _same(a, b):
    return importer.loose(a or "") == importer.loose(b or "") != ""


def find_person(name, owned, key):
    """TMDB's number for a person. The cast of a movie you own settles which of several namesakes it is."""
    for movie in [m for m in owned if m["type"] == "movie" and m["tmdb"]][:4]:
        try:
            credits = tmdb_get(f"movie/{movie['tmdb']}/credits", key)
        except (ValueError, PlexError):
            continue
        for c in [*credits.get("cast", []), *credits.get("crew", [])]:
            if _same(c.get("name"), name) or _same(c.get("original_name"), name):
                return c["id"], True
    found = [p for p in tmdb_get("search/person", key, query=name).get("results", []) if _same(p.get("name"), name)]
    return (max(found, key=lambda p: p.get("popularity") or 0)["id"], False) if found else (None, False)


def role_of(credit):
    if "job" in credit:
        job = credit["job"] or ""
        return "Director" if job == "Director" else "Writer" if job in WRITING else "Producer" if job in ("Producer", "Executive Producer") else None
    return "Actor"


def credits(number, key, today=None):
    """Everything a person made, newest first. main marks the ones worth showing at once."""
    today = today or time.strftime("%Y-%m-%d")
    data, films = tmdb_get(f"person/{number}/movie_credits", key), {}
    for c in [*data.get("cast", []), *data.get("crew", [])]:
        role = role_of(c)
        if not role:
            continue
        part = (c.get("character") or "").strip()
        out = (c.get("release_date") or "")
        lesser = part.lower().startswith(("self", "himself", "herself", "themselves")) or "archive" in part.lower() or "uncredited" in part.lower()
        film = films.setdefault(c["id"], {"tmdb": c["id"], "title": c.get("title") or "", "original": c.get("original_title") or "",
                                          "date": out, "poster": c.get("poster_path") or "", "roles": [], "part": "", "main": False,
                                          "votes": c.get("vote_count") or 0, "score": c.get("vote_average") or 0})
        if role not in film["roles"]:
            film["roles"].append(role)
        film["part"] = film["part"] or part
        film["main"] |= bool(out and out <= today and not lesser and not c.get("video") and role != "Producer"
                             and DOCUMENTARY not in (c.get("genre_ids") or []) and film["votes"] >= KNOWN_ENOUGH)
    return sorted(films.values(), key=lambda f: f["date"] or "9999", reverse=True)


def filmography(name, owned, items, key, today=None):
    """Movies that aren't in the library."""
    number, sure = find_person(name, owned, key)
    if number is None:
        return {"found": False, "movies": []}
    films = credits(number, key, today)
    entries = [_entry(f["title"], int(f["date"][:4]) if f["date"][:4].isdigit() else None, None, str(f["tmdb"]), "movie", f["original"]) for f in films]
    matched = importer.match(entries, items, fuzzy=False)
    # Without a TMDB number in the library, the same title a year apart is probably the same film.
    unsure = {i["key"] for i in items if not i["tmdb"]}
    return {"found": True, "sure": sure, "person": number, "owned": sum(m["status"] == "owned" for m in matched),
            "movies": [{**f, "maybe": next((k for k in m["keys"] if k in unsure), None)}
                       for f, m in zip(films, matched) if m["status"] != "owned"]}
