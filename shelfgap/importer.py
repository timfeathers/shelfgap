"""Read lists of titles from pasted text, CSV files or TMDB, and match them to the library."""
import csv
import difflib
import functools
import io
import re
import unicodedata

import requests

from .plex import PlexError

IMDB_ID = re.compile(r"\btt\d{7,9}\b")
YEAR = r"(?:18|19|20)\d\d"
SHOW_WORDS = re.compile(r"\bTV (?:Mini[ -]?)?Series\b", re.I)
MAX = 5000

COLUMNS = {"imdb": ("const", "imdbid", "tconst", "imdb"), "tmdb": ("tmdbid", "tmdb"),
           "title": ("title", "name", "movie", "film", "show"), "year": ("year", "releaseyear"),
           "kind": ("titletype", "type", "mediatype"), "url": ("url", "link"),
           "original": ("originaltitle",), "rank": ("position", "rank", "place")}


class NeedKey(Exception):
    """A TMDB link was given, but no TMDB key is saved yet."""


@functools.lru_cache(maxsize=60000)
def fold(text):
    text = unicodedata.normalize("NFD", (text or "").replace("&", " and ")).lower()
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"['’`]", "", text)
    return " ".join(re.findall(r"[^\W_]+", text))


@functools.lru_cache(maxsize=60000)
def loose(text):
    return re.sub(r"^(?:the|a|an) (?=\S)", "", fold(text))


# Plex tells shows with the same name apart in the title itself: "Doctor Who (2005)", "The Office (US)".
TAIL = re.compile(rf"\s*[(\[](?:({YEAR})|[A-Z]{{2,3}})[)\]]\s*$|(?<=\S)\s+(?:US|UK)$")
SEASON = re.compile(r"(?<=\w)\W*\b(?:season|series)\s+\d{1,2}$", re.I)


@functools.lru_cache(maxsize=60000)
def key(title):
    """What a title is looked up by. Spaces don't count, so S.W.A.T. is SWAT and SG-1 is SG1."""
    return loose(title).replace(" ", "")


@functools.lru_cache(maxsize=60000)
def names(title, original=""):
    """Everything a title can be looked up by, also without the year or country behind it."""
    return frozenset(key(t) for t in (title, TAIL.sub("", title or ""), original, TAIL.sub("", original or ""))) - {""}


def years(item):
    """The years an item can be from. The one in its title isn't always the one Plex keeps beside it."""
    m = TAIL.search(item["title"])
    return {y for y in (item["year"], m and m[1] and int(m[1])) if y}


@functools.lru_cache(maxsize=60000)
def _short(title):
    """Shorter names people use for it: "Cosmos" for "Cosmos: A Spacetime Odyssey", "Jessica Jones" for "Marvel's Jessica Jones"."""
    title = TAIL.sub("", title or "")
    return frozenset(key(t) for t in (re.split(r":\s|\s[–—-]\s", title)[0], re.sub(r"^[^:]{2,30}?['’]s\s+(?=\S)", "", title))) - {"", key(title)}


def _kind(text):
    text = (text or "").lower().replace(" ", "").replace("-", "")
    if "episode" in text:
        return "episode"
    if text in ("tv", "show", "series") or "series" in text or "tvshow" in text:
        return "show"
    return "movie" if text in ("movie", "film", "tvmovie", "video", "short", "tvspecial", "tvshort") else None


def _entry(title="", year=None, imdb=None, tmdb=None, kind=None, original="", **more):
    return {**more, "title": title.strip(), "year": year, "imdb": imdb, "tmdb": tmdb, "kind": kind,
            "original": original.strip()}


def tidy(text):
    return text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\u200b", "")


def read_several(text, items, kind=None):
    """[{name, title, start, end, entries, left}] if the text holds several lists, each with its lines in the text."""
    from . import listing, several
    text = tidy(text)
    if _parse_csv(text) is not None:
        return []
    lib, out = listing.Library([i for i in items if kind in (None, i["type"])]), []
    for part in several.split(text):
        entries, left = read(part.pop("text"), lib, kind=kind)
        if len(entries) > 1:
            out.append({**part, "entries": entries, "left": left})
    return out if len(out) > 1 else []


def read(text, items=(), plain=False, kind=None):
    """Turn whatever was pasted into entries, in the order of the list. Returns (entries, lines that were left out).

    items is the library, which helps to tell titles from the text around them. plain takes every line as a title.
    kind is what the list is about, "movie" or "show", for the titles that don't say it themselves."""
    from . import listing, several  # they build on this module
    text = tidy(text)
    if not isinstance(items, listing.Library):
        items = listing.Library([i for i in items if kind in (None, i["type"])])
    left, entries = [], _parse_csv(text)
    if entries is None and plain:
        entries = [_entry(line, line=n) for n, line in enumerate(x.strip() for x in text.split("\n")) if line]
    elif entries is None:
        entries, left = listing.Text("\n".join(several.join(text.split("\n"))), items).read()
        first, rest = entries[:1], entries[1:]
        # A page's own name for its list, above titles that have a year or a rank, isn't a title.
        if (len(rest) > 2 and not (first[0]["year"] or first[0]["imdb"] or first[0].get("rank")) and listing.HEADING.search(first[0]["title"])
                and sum(bool(e["year"] or e.get("rank")) for e in rest) > len(rest) * .8
                and not items.knows(first[0]["title"])):
            entries, left = rest, [{"text": first[0]["title"], "line": first[0]["line"]}] + left
    return _once(entries, kind), left[:MAX]


def _once(entries, kind=None):
    """Each title once, with its kind filled in."""
    seen, out = set(), []
    for e in entries:
        season = e["kind"] != "episode" and kind != "movie" and SEASON.search(e["title"])
        e = {**e, "kind": e["kind"] or ("show" if season else kind), "title": e["title"][:season.start()] if season else e["title"]}
        mark = e["imdb"] or (e["kind"], e["tmdb"] or (fold(e["title"]), e["year"]))
        if (e["title"] or e["imdb"] or e["tmdb"]) and mark not in seen:
            seen.add(mark)
            out.append(e)
    return out[:MAX]


def parse(text):
    return read(text)[0]


def _header(cells):
    names = [re.sub(r"[^a-z]", "", c.lower()) for c in cells]
    return {field: names.index(name) for field, options in COLUMNS.items()
            for name in reversed(options) if name in names}


def _parse_csv(text):
    lines, best = text.split("\n"), None
    # Some exports, such as Letterboxd's, put a few lines about the list before the real header.
    for n, line in enumerate(lines[:12]):
        for sep in ",\t;":
            if sep not in line:
                continue
            head = _header(next(csv.reader([line], delimiter=sep), []))
            score = sum(f in head for f in ("imdb", "tmdb", "title", "year"))
            if score and len(head) >= 2 and (best is None or score > best[0]):
                best = (score, n, sep, head)
    if best is None:
        return None
    _, n, sep, head = best
    out = []
    for row in csv.reader(io.StringIO("\n".join(lines[n + 1:])), delimiter=sep):
        def cell(field):
            at = head.get(field)
            return row[at].strip() if at is not None and at < len(row) else ""
        imdb = IMDB_ID.search(cell("imdb")) or IMDB_ID.search(cell("url"))
        year = re.search(YEAR, cell("year"))
        out.append(_entry(cell("title"), int(year[0]) if year else None, imdb[0] if imdb else None,
                          cell("tmdb") if cell("tmdb").isdigit() else None, _kind(cell("kind")),
                          cell("original"), rank=int(cell("rank")) if cell("rank").isdigit() else None))
    return out


def link(text):
    """What a pasted link points to: ("tmdb", id), ("page", address) or None."""
    text = text.strip()
    if "\n" in text or not re.match(r"https?://\S+$|[\w.-]+\.\w+/\S+$", text, re.I):
        return None
    tmdb = re.search(r"themoviedb\.org/list/(\d+)", text)
    if tmdb:
        return "tmdb", int(tmdb[1])
    if IMDB_ID.search(text) and "/title/" in text:
        return None  # one movie, not a list
    return "page", text if "://" in text else "https://" + text


def page(url, items, kind=None):
    """Reads the list on a web page. Returns (text, name, entries, left out, {link, next})."""
    from . import listing, webpage
    link, text, html = webpage.fetch(url)
    if not html:
        entries, left = read(text, items, kind=kind)
        return text, listing.heading(left, min((e.get("line") or 0 for e in entries), default=0)), entries, left, {"link": link, "next": ""}
    doc = webpage.Page(text)
    entries, left = read(doc.text(), items, kind=kind)
    if len(entries) < 5:  # some pages have nothing but posters, with the title as their description
        other = webpage.Page(text, alt=True)
        more = read(other.text(), items, kind=kind)
        if len(more[0]) > max(len(entries), 4):
            doc, (entries, left) = other, more
    known = doc.known()
    if len(known) >= 5 and len(known) >= len(entries) * .8 and (len(entries) < len(known) * .8 or all(e["year"] for e in known)):
        entries, left = _once(known, kind), []
    names = [n for n in doc.names() if listing.HEADING.search(n)]
    name = (names or [listing.heading(left, min((e.get("line") or 0 for e in entries), default=0))] or [""])[0] or next(iter(doc.names()), "")
    return doc.text(), name, entries, left, {"link": link, "next": doc.after(link)}


def tmdb_get(path, key, **params):
    if not key:
        raise NeedKey
    # TMDB hands out a short key and a long token. Either works here.
    auth = {"headers": {"Authorization": f"Bearer {key}"}} if len(key) > 40 else {}
    try:
        r = requests.get(f"https://api.themoviedb.org/3/{path}", params={**params, **({} if auth else {"api_key": key})}, timeout=20, **auth)
    except requests.RequestException as e:
        raise PlexError(f"Can't reach TMDB ({type(e).__name__}).")
    if r.status_code == 401:
        raise NeedKey
    if r.status_code == 404:
        raise ValueError("TMDB has nothing public at that link.")
    if not r.ok:
        raise PlexError(f"TMDB answered with an error ({r.status_code}).")
    return r.json()


def tmdb_list(list_id, key):
    """Returns (name, entries) for a public TMDB list."""
    out, page, name = [], 1, ""
    while True:
        data = tmdb_get(f"list/{list_id}", key, page=page)
        name = name or data.get("name") or ""
        for i in data.get("items") or []:
            date = i.get("release_date") or i.get("first_air_date") or ""
            out.append(_entry(i.get("title") or i.get("name") or "", int(date[:4]) if date[:4].isdigit() else None,
                              None, str(i["id"]), "show" if i.get("media_type") == "tv" else "movie",
                              i.get("original_title") or i.get("original_name") or ""))
        page += 1
        if page > (data.get("total_pages") or 1) or not data.get("items") or len(out) >= MAX:
            return name, out[:MAX]


def _alike(a, b):
    """How much two titles look alike, from 0 to 1. 0 also stands for not nearly enough."""
    m = difflib.SequenceMatcher(None, a, b)
    return m.ratio() if m.real_quick_ratio() >= 0.86 and m.quick_ratio() >= 0.86 else 0


def match(entries, items, fuzzy=True):
    """Mark every entry as owned, check (a likely match that needs a look) or missing."""
    by_imdb, by_tmdb, by_title, by_year, by_short = {}, {}, {}, {}, {}
    for i in items:
        if i["imdb"]:
            by_imdb.setdefault(i["imdb"], []).append(i)
        if i["tmdb"]:
            by_tmdb.setdefault((i["type"], i["tmdb"]), []).append(i)
        for name in names(i["title"], i["original"]):
            by_title.setdefault(name, []).append(i)
        for name in _short(i["title"]):
            by_short.setdefault(name, []).append(i)
        for y in years(i):
            by_year.setdefault(y, []).append(i)

    def find(e):
        if e["imdb"] and e["imdb"] in by_imdb:
            return "owned", by_imdb[e["imdb"]], True
        if e["tmdb"]:
            for kind in [e["kind"]] if e["kind"] else ["movie", "show"]:
                if (kind, e["tmdb"]) in by_tmdb:
                    return "owned", by_tmdb[kind, e["tmdb"]], True
        if e["kind"] == "episode":
            return "missing", [], False
        mine = names(e["title"], e["original"])
        found = {i["key"]: i for name in sorted(mine) for i in by_title.get(name, [])}.values()
        found = [i for i in found if e["kind"] in (None, i["type"])]
        if e["year"]:
            exact = [i for i in found if e["year"] in years(i)]
            if exact:
                # The same title and year with another id is probably a different film.
                clash = [i for i in exact if e["imdb"] and i["imdb"] or e["tmdb"] and i["tmdb"]]
                if len(clash) == len(exact):
                    return "check", exact, False
                exact = [i for i in exact if i not in clash]
                return ("owned" if len({i["type"] for i in exact}) == 1 else "check"), exact, True
            near = [i for i in found if any(abs(y - e["year"]) <= 1 for y in years(i))]
            if near:
                return "check", near, True
            # Lists give some shows the year of a later season.
            later = [i for i in found if e["kind"] == "show" and years(i) and min(years(i)) < e["year"]]
            if later:
                return "check", sorted(later, key=lambda i: -max(years(i))), False
            part = {i["key"]: i for i in [x for n in sorted(mine) for x in by_short.get(n, [])] + [x for n in sorted(_short(e["title"])) for x in by_title.get(n, [])]
                    if e["kind"] in (None, i["type"]) and any(abs(y - e["year"]) <= 1 for y in years(i))}
            if part:
                return "check", list(part.values())[:4], False
            name = loose(TAIL.sub("", e["title"]))
            close = [(_alike(name, loose(TAIL.sub("", i["title"]))), i)
                     for y in (-1, 0, 1) for i in by_year.get(e["year"] + y, [])
                     if e["kind"] in (None, i["type"])] if fuzzy and len(name) > 4 else []
            close = sorted({c[1]["key"]: c for c in close if c[0] >= 0.86}.values(), key=lambda c: -c[0])[:4]
            return ("check", [c[1] for c in close], False) if close else ("missing", [], False)
        if found:
            return "check", found, len({(i["type"], i["year"]) for i in found}) == 1
        return "missing", [], False

    out = []
    for e in entries:
        status, found, tick = find(e)
        out.append({"title": e["title"] or (found[0]["title"] if found else e["imdb"] or f"TMDB {e['tmdb']}"),
                    "year": e["year"], "imdb": e["imdb"], "tmdb": e["tmdb"], "kind": e["kind"],
                    "original": e["original"], "line": e.get("line"), "rank": e.get("rank"), "status": status, "tick": tick,
                    "keys": [i["key"] for i in found]})
    return out
