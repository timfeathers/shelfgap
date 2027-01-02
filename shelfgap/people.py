"""What a person made, from TMDB: the movies you don't own, and a list of all of them."""
import csv
import difflib
import io
import re
import time

from . import importer
from .importer import _entry, tmdb_get
from .plex import PlexError

DOCUMENTARY = 99
WRITING = {"Writer", "Screenplay", "Story", "Author", "Novel", "Teleplay"}
ROLES = {"director": ("Directors", "Directing"), "actor": ("Actors", "Acting")}  # the folder of their lists, and TMDB's word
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


def _lesser(credit):
    part = (credit.get("character") or "").strip().lower()
    return part.startswith(("self", "himself", "herself", "themselves")) or "archive" in part or "uncredited" in part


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
        film = films.setdefault(c["id"], {"tmdb": c["id"], "title": c.get("title") or "", "original": c.get("original_title") or "",
                                          "date": out, "poster": c.get("poster_path") or "", "roles": [], "part": "", "main": False,
                                          "votes": c.get("vote_count") or 0, "score": c.get("vote_average") or 0})
        if role not in film["roles"]:
            film["roles"].append(role)
        film["part"] = film["part"] or part
        film["main"] |= bool(out and out <= today and not _lesser(c) and not c.get("video") and role != "Producer"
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


# --- a list of everything someone directed or acted in ---

LABELS = re.compile(r"^(?:directors?|writers?|producers?|act(?:or|ress)(?:es|s)?|cinematographers?|composers?|editors?|self|see full bio|biography|view|show more|share|edit|menu|sign in|watchlist|"
                    r"add to .*|list activity|known for|more|next|previous|home|people|names?|credits?|directed by|created by)$", re.I)
NUMBERED = re.compile(r"^\W?(\d{1,4})\s*[.):]\s*(\S.*)$")
JOINING = {"de", "da", "di", "del", "della", "la", "le", "van", "von", "der", "den", "ter", "bin", "ibn", "al", "el", "dos", "du", "y", "and", "st"}
MOST_NAMES = 500


def _tidy(text):
    """A name without what stands behind it: "Agnès Varda (1928-2019)", "Yasujirō Ozu - Director"."""
    return " ".join(re.split(r"\s*[(\[|•·]|\s[–—-]\s|:\s", text, maxsplit=1)[0].split()).strip(" ,;")


def _like_name(text, least=2):
    words = text.split()
    return (least <= len(words) <= 5 and len(text) <= 45 and not re.search(r"[\d!?@#/&\"]", text) and not LABELS.match(text)
            and all(w[0].isupper() or not w[0].islower() or w.lower() in JOINING or "'" in w[:3] for w in words) and not re.search(r"[a-z]{3,}\.$", text))


def names(text):
    """The names in a pasted text or an IMDb export. Returns ([{name, imdb}], whether these are surely the names and nothing else)."""
    text = importer.tidy(text)
    lines = [x.strip() for x in text.split("\n") if x.strip()]
    head = [c.strip().lower() for c in next(csv.reader(lines[:1]), [])]
    if len(head) > 1 and "name" in head:
        rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO("\n".join(lines)))]
        found = [((r["name"] or "").strip(), (re.fullmatch(r"nm\d+", str(r.get("const") or "").strip()) or [None])[0]) for r in rows]
        return _each_once(found), True
    counted = [(int(m[1]), _tidy(m[2])) for m in map(NUMBERED.match, lines) if m]
    steps = sum(abs(b[0] - a[0]) == 1 for a, b in zip(counted, counted[1:]))
    if len(counted) > 2 and steps >= .8 * (len(counted) - 1) and sum(_like_name(n, 1) for _, n in counted) >= .8 * len(counted):
        return _each_once((n, None) for _, n in counted), True
    found, plain = [], 0
    for line in lines:
        m = NUMBERED.match(line)
        line = m[2] if m else line.lstrip("-*•· ")
        parts = [_tidy(p) for p in re.split(r"[,;]", line) if p.strip()]
        if len(parts) == 2 and any(" " not in p for p in parts):
            parts = [f"{parts[1]} {parts[0]}"]  # "Kurosawa, Akira"
        good = [p for p in parts if _like_name(p)]
        # A sentence can have names between its commas, but then it isn't a list of them.
        if len(good) == len(parts) or len(parts) == 1 and _like_name(parts[0], 1):
            plain += 1
            found += [(p, None) for p in parts]
    sure = plain >= .9 * len(lines)
    return _each_once(f for f in found if sure or " " in f[0]), sure


def _each_once(found):
    out = {}
    for name, imdb in found:
        if name:
            out.setdefault(importer.key(name) or name, {"name": name[:200], "imdb": imdb})
    return list(out.values())[:MOST_NAMES]


def _did(movie, name, role, key):
    """The number of the person with this name who directed, or acted in, a movie."""
    data = tmdb_get(f"movie/{movie}/credits", key)
    some = data.get("cast", []) if role == "actor" else [c for c in data.get("crew", []) if c.get("job") == "Director"]
    return next((c for c in some if _same(c.get("name"), name) or _same(c.get("original_name"), name)), None)


def _found(p, name=""):
    return {"person": p["id"], "name": p.get("name") or name, "known": [t for t in (k.get("title") or k.get("name") for k in p.get("known_for") or []) if t][:3]}


def search(text, role, key, most=12):
    """People on TMDB whose name fits what was typed, those best known for this role first."""
    some = tmdb_get("search/person", key, query=text).get("results", [])
    some.sort(key=lambda p: (p.get("known_for_department") != ROLES[role][1], -(p.get("popularity") or 0)))
    return [_found(p) for p in some[:most]]


def identify(name, role, owned, key, imdb=None, strict=False):
    """Who is meant: {person, name, sure, known}, or None. strict is for text where a name may be anything."""
    def answer(p, sure):
        return {**_found(p, name), "sure": sure}
    if imdb:
        try:
            people = tmdb_get(f"find/{imdb}", key, external_source="imdb_id").get("person_results") or []
        except ValueError:
            people = []
        if people:
            return answer(people[0], True)
    for movie in [m for m in owned if m["type"] == "movie" and m["tmdb"]][:4]:
        try:
            found = _did(movie["tmdb"], name, role, key)
        except (ValueError, PlexError):
            continue
        if found:
            return answer(found, True)
    people = tmdb_get("search/person", key, query=name).get("results", [])
    words = lambda text: sorted(importer.fold(text).split())  # noqa: E731
    spelled = [p for p in people if importer.key(p.get("name")) == importer.key(name) or _same(p.get("original_name"), name) or words(p.get("name")) == words(name)]
    exact = bool(spelled)
    if not spelled and not strict:
        spelled = [p for p in people if difflib.SequenceMatcher(None, importer.key(p.get("name")), importer.key(name)).ratio() >= .85]
    fits = [p for p in spelled if p.get("known_for_department") == ROLES[role][1]]
    if strict:
        spelled = fits
    if not spelled:
        return None
    return answer(max(fits or spelled, key=lambda p: p.get("popularity") or 0), exact and len(fits) == 1)


def works(number, role, items, key, today=None):
    """The movies someone directed or acted in, oldest first: what you own, and the known ones you don't."""
    today = today or time.strftime("%Y-%m-%d")
    data, films = tmdb_get(f"person/{number}/movie_credits", key), {}
    for c in data.get("cast", []) if role == "actor" else [c for c in data.get("crew", []) if c.get("job") == "Director"]:
        date = c.get("release_date") or ""
        if date and date <= today and not (role == "actor" and _lesser(c)):
            films.setdefault(c["id"], (date, c))
    films = [c for _, c in sorted(films.values(), key=lambda f: (f[0], f[1]["id"]))]
    entries = [_entry(c.get("title") or "", int(c["release_date"][:4]), None, str(c["id"]), "movie", c.get("original_title") or "") for c in films]
    return [e for c, e, m in zip(films, entries, importer.match(entries, items, fuzzy=False))
            if m["status"] == "owned" or (c.get("vote_count") or 0) >= KNOWN_ENOUGH and not c.get("video")]
