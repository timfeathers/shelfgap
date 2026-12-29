"""Where a title can be streamed, rented or bought. The data is JustWatch's, by way of TMDB, and has to be credited to JustWatch."""
import time

from . import titles, wanted
from .plex import PlexError

AGE = 7 * 86400  # what a service offers changes often
FIELDS = {"flatrate": "stream", "free": "free", "ads": "free", "rent": "rent", "buy": "buy"}


def tidy(found):
    """TMDB's answer for one title: {country: {stream, free, rent, buy: [names], link}}"""
    out = {}
    for country, offers in ((found or {}).get("results") or {}).items():
        row = {"stream": [], "free": [], "rent": [], "buy": [], "link": offers.get("link") or ""}
        for field, name in FIELDS.items():
            for p in sorted(offers.get(field) or [], key=lambda p: p.get("display_priority") or 0):
                if p.get("provider_name") and p["provider_name"] not in row[name]:
                    row[name].append(p["provider_name"])
        out[country] = row
    return out


def refresh(store, key, country, progress=lambda done, total: None, pause=0.05, now=None):
    """Look up every wanted title whose answer is missing or old. Each is saved at once, so a restart loses nothing."""
    now = now or int(time.time())
    known = store.offers(country)
    todo = [t for t in wanted.everything(store) if not t["skip"] and now - known.get(t["marks"][0], {"at": 0})["at"] > AGE]
    for n, t in enumerate(todo):
        progress(n, len(todo))
        kind, number = t["kind"] if t["kind"] in titles.PATHS else None, t["tmdb"]
        if not (kind and number):
            hit = None
            for attempt in range(4):
                try:
                    hit = titles._find(t, key, full=False)[1]
                    break
                except PlexError:
                    if attempt == 3:
                        raise
                    time.sleep(pause * 20 * 4 ** attempt)
            kind, number = (hit[0], hit[1]["id"]) if hit else (None, None)
        found = tidy(wanted.ask(f"{titles.PATHS[kind]}/{number}/watch/providers", key)) if number else {}
        store.save_offers(t["marks"][0], country, found.get(country) or {}, now)
        time.sleep(pause)
    progress(len(todo), len(todo))
    store.drop_offers(now - 60 * 86400)
    store.set("offers_checked", now)
