"""Basic details and covers for titles that aren't in the library, from TMDB."""
import json
import threading
import time

from . import importer
from .importer import _entry, tmdb_get
from .plex import PlexError

PATHS = {"movie": "movie", "show": "tv"}
TOGETHER = {"movie": "credits,external_ids,release_dates,watch/providers", "show": "aggregate_credits,external_ids,content_ratings,watch/providers"}


def _year(result):
    date = result.get("release_date") or result.get("first_air_date") or ""
    return int(date[:4]) if date[:4].isdigit() else None


def _names(result):
    found = (result.get(k) for k in ("title", "name", "original_title", "original_name"))
    return {importer.loose(n) for n in found if n} - {""}


def _fetch(kind, number, key, full=True):
    try:
        return tmdb_get(f"{PATHS[kind]}/{number}", key, **({"append_to_response": TOGETHER[kind]} if full else {}))
    except ValueError:  # no such number
        return None


def _by_number(ref, key, full=True):
    wanted = {importer.loose(ref["title"]), importer.loose(ref["original"])} - {""}
    # Movies and shows are numbered separately, so without a kind the title has to agree.
    for kind in [ref["kind"]] if ref["kind"] in PATHS else ["movie", "show"]:
        found = _fetch(kind, ref["tmdb"], key, full)
        if found and (ref["kind"] in PATHS or not wanted or wanted & _names(found)):
            return kind, found
    return None


def _by_imdb(ref, key, full=True):
    try:
        found = tmdb_get(f"find/{ref['imdb']}", key, external_source="imdb_id")
    except ValueError:
        return None
    for field, kind, number in (("movie_results", "movie", "id"), ("tv_results", "show", "id"), ("tv_episode_results", "show", "show_id")):
        for hit in (found.get(field) or [])[:1]:
            if not full and number == "id":
                return kind, hit  # already has the cover
            data = hit.get(number) and _fetch(kind, hit[number], key, full)
            if data:
                return kind, {**data, "episode": hit.get("name") or ""} if number == "show_id" else data
    return None


def _by_name(ref, key, full=True):
    """The best result with the same title, or a near title from the right year."""
    names = {importer.loose(ref["title"]), importer.loose(ref["original"])} - {""}
    best = None
    for kind in [ref["kind"]] if ref["kind"] in PATHS else ["movie", "show"]:
        year = {("primary_release_year" if kind == "movie" else "first_air_date_year"): ref["year"]} if ref["year"] else {}
        hits = tmdb_get(f"search/{PATHS[kind]}", key, query=ref["title"], **year).get("results") or []
        if year and not any(names & _names(x) for x in hits):
            hits += tmdb_get(f"search/{PATHS[kind]}", key, query=ref["title"]).get("results") or []
        for x in hits:
            same = bool(names & _names(x))
            off = abs(_year(x) - ref["year"]) if ref["year"] and _year(x) else 0 if not ref["year"] else 5
            if not same and (off > 1 or not ref["year"]):
                continue
            score = (same, -min(off, 5), x.get("popularity") or 0)
            if best is None or score > best[0]:
                best = (score, kind, x["id"], x)
    if best and not full:
        return best[1], best[3]
    data = best and _fetch(best[1], best[2], key)
    return (best[1], data) if data else None


def _people(credits, jobs):
    out = []
    for c in credits.get("crew") or []:
        if {c.get("job"), *(j.get("job") for j in c.get("jobs") or [])} & jobs and c["name"] not in out:
            out.append(c["name"])
    return out[:8]


def _certificate(d):
    for r in (d.get("content_ratings") or {}).get("results") or []:
        if r.get("iso_3166_1") == "US":
            return r.get("rating") or ""
    for r in (d.get("release_dates") or {}).get("results") or []:
        if r.get("iso_3166_1") == "US":
            return next((x["certification"] for x in r.get("release_dates") or [] if x.get("certification")), "")
    return ""


def _find(ref, key, full=True):
    """ref is an entry from a list. Goes by TMDB number, then IMDb ID, and only then by name."""
    hit = ref["tmdb"] and _by_number(ref, key, full) or ref["imdb"] and _by_imdb(ref, key, full)
    if hit:
        return True, hit
    return False, ref["title"] and _by_name(ref, key, full) or None


_turn = threading.Lock()
KEEP, KEEP_NONE = 90 * 86400, 7 * 86400  # look again for a title without a cover after a week


def covers(refs, store, key):
    """The cover of each title, or "" if there is none, and whether TMDB stopped answering.

    One request at a time and at most ten titles a second, to go easy on TMDB. Answers are kept, so a list is only looked up once."""
    ids = [json.dumps([r["kind"], r["tmdb"], r["imdb"], importer.fold(r["title"]), r["year"]]) for r in refs]
    with _turn:
        now = int(time.time())
        kept = store.covers(ids, now - KEEP, now - KEEP_NONE)
        for ref, name in zip(refs, ids):
            if name in kept:
                continue
            start = time.monotonic()
            try:
                hit = _find(ref, key, full=False)[1]
            except PlexError:
                return [kept.get(i) for i in ids], True
            kept[name] = hit and hit[1].get("poster_path") or ""
            store.save_cover(name, kept[name], now)
            time.sleep(max(0, 0.1 - (time.monotonic() - start)))
    return [kept[i] for i in ids], False


def look_up(ref, items, key):
    from . import offers  # it builds on this module
    sure, hit = _find(ref, key)
    if not hit:
        return {"found": False}
    kind, d = hit
    credits = d.get("credits") or d.get("aggregate_credits") or {}
    title, original = d.get("title") or d.get("name") or "", d.get("original_title") or d.get("original_name") or ""
    imdb = d.get("imdb_id") or (d.get("external_ids") or {}).get("imdb_id") or None
    mine = importer.match([_entry(title, _year(d), imdb, str(d["id"]), kind, original)], items, fuzzy=False)[0]
    return {
        "found": True, "sure": sure, "type": kind, "tmdb": d["id"], "imdb": imdb, "title": title, "original": original,
        "year": _year(d), "released": d.get("release_date") or d.get("first_air_date") or "",
        "minutes": d.get("runtime") or 0, "certificate": _certificate(d), "episode": d.get("episode") or "",
        "seasons": d.get("number_of_seasons") or 0, "episodes": d.get("number_of_episodes") or 0,
        "status": d.get("status") or "", "score": d.get("vote_average") or 0, "votes": d.get("vote_count") or 0,
        "genres": [g["name"] for g in d.get("genres") or []], "tagline": d.get("tagline") or "", "summary": d.get("overview") or "",
        "studio": next((c["name"] for c in d.get("networks") or d.get("production_companies") or []), ""),
        "makers": [c["name"] for c in d.get("created_by") or []] or _people(credits, {"Director"}),
        "writers": _people(credits, {"Writer", "Screenplay", "Story", "Author", "Novel", "Teleplay"}),
        "cast": [{"name": c["name"], "role": c.get("character") or ", ".join(r["character"] for r in (c.get("roles") or [])[:2] if r.get("character"))}
                 for c in (credits.get("cast") or [])[:40]],
        "places": offers.tidy(d.get("watch/providers")),
        "poster": d.get("poster_path") or "", "art": d.get("backdrop_path") or "",
        "owned": mine["keys"][0] if mine["status"] == "owned" else None,
    }
