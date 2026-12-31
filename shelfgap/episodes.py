"""Find TV episodes that have aired but aren't in the library, using TVmaze's free episode guide."""
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone

import requests

from .importer import TAIL, fold, names

API = "https://api.tvmaze.com"
PAUSE = 0.55      # TVmaze allows about 20 calls in 10 seconds
RETRY_UNMATCHED = 14 * 86400
PLAIN_TITLE = re.compile(r"^(?:episode|part|chapter|week|day)? ?\d*$|^tba$|^tbd$")


class GuideError(Exception):
    pass


class TVmaze:
    def __init__(self, pause=PAUSE):
        self.http = requests.Session()
        self.http.headers["User-Agent"] = "Shelfgap (personal Plex manager)"
        self.pause, self.last = pause, 0

    def get(self, path, **params):
        """Returns the response, or None when TVmaze has nothing at that address."""
        for attempt in range(6):
            time.sleep(max(0, self.last + self.pause - time.monotonic()))
            try:
                r = self.http.get(API + path, params=params, timeout=30, allow_redirects=False)
            except requests.RequestException as e:
                if attempt == 5:
                    raise GuideError(f"Can't reach TVmaze ({type(e).__name__}).")
                time.sleep(self.pause * 4 * (attempt + 1))
                continue
            finally:
                self.last = time.monotonic()
            if r.status_code == 404:
                return None
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(self.pause * 10 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise GuideError(f"TVmaze answered with an error ({r.status_code}).")
            return r
        raise GuideError("TVmaze is busy. Shelfgap will try again later.")

    def find(self, show):
        """TVmaze's id for a show, by id first and by exact title and year second."""
        for name, value in (("thetvdb", show["tvdb"]), ("imdb", show["imdb"])):
            if not value:
                continue
            r = self.get("/lookup/shows", **{name: value})
            if r is not None:
                found = re.search(r"/shows/(\d+)", r.headers.get("Location", ""))
                return int(found[1]) if found else r.json()["id"]
        if show["title"] and show["year"]:
            r = self.get("/search/shows", q=TAIL.sub("", show["title"]))
            for hit in r.json() if r is not None else []:
                s = hit["show"]
                if names(s["name"]) & names(show["title"]) and (s.get("premiered") or "")[:4] == str(show["year"]):
                    return s["id"]
        return None

    def guide(self, tvmaze_id):
        r = self.get(f"/shows/{tvmaze_id}", embed="episodes")
        if r is None:
            return None
        if r.status_code in (301, 302):  # two entries were merged on TVmaze
            found = re.search(r"/shows/(\d+)", r.headers.get("Location", ""))
            return self.guide(int(found[1])) if found and int(found[1]) != tvmaze_id else None
        s = r.json()
        return {"id": s["id"], "status": s.get("status") or "", "url": s.get("url") or "", "updated": s.get("updated") or 0,
                "episodes": [[e["season"], e["number"], e.get("name") or "", e.get("airdate") or "", e.get("airstamp") or ""]
                             for e in s["_embedded"]["episodes"] if e.get("number") is not None]}

    def changes(self, days):
        """{show id: time of last change}"""
        since = {"since": "day"} if days < 0.9 else {"since": "week"} if days < 6 else {"since": "month"} if days < 27 else {}
        r = self.get("/updates/shows", **since)
        return {int(k): v for k, v in r.json().items()} if r is not None else {}


def refresh(store, api, progress=lambda done, total: None):
    """Bring the saved guide up to date. Every show is saved at once, so a restart loses nothing."""
    now = int(time.time())
    shows, saved = store.shows(), store.guides()
    known = [saved[s["key"]] for s in shows if s["key"] in saved and saved[s["key"]]["tvmaze"]]
    changed = api.changes((now - int(store.get("guide_checked", 0))) / 86400) if known else {}
    work = []
    for show in shows:
        old = saved.get(show["key"])
        if old is None or (not old["tvmaze"] and now - old["checked"] > RETRY_UNMATCHED) \
                or (old["tvmaze"] and changed.get(old["tvmaze"], 0) > old["updated"]):
            work.append((show, old))
    for done, (show, old) in enumerate(work):
        progress(done, len(work))
        tvmaze_id = (old or {}).get("tvmaze") or api.find(show)
        guide = api.guide(tvmaze_id) if tvmaze_id else None
        store.save_guide(show["key"], guide, now)
    progress(len(work), len(work))
    store.set("guide_checked", now)


def has_aired(e, now):
    if e[4]:
        try:
            return datetime.fromisoformat(e[4].replace("Z", "+00:00")) <= now
        except ValueError:
            pass
    return bool(e[3]) and e[3] < now.date().isoformat()


def upcoming(store, now=None):
    """Episodes with a date that haven't aired yet, for the shows in the library, soonest first."""
    now = now or datetime.now(timezone.utc)
    ignored, owned, groups = store.ignored(), store.owned(), {}
    guides = store.guides(episodes=True)
    for show in store.shows():
        guide = guides.get(show["key"])
        if guide and guide["tvmaze"]:
            groups.setdefault(guide["tvmaze"], (guide, []))[1].append(show)
    out = []
    for guide, shows in groups.values():
        if any(s["key"] in ignored for s in shows):
            continue
        have = {(o[0], o[1]) for s in shows for o in owned.get(s["key"], [])}
        for e in json.loads(guide["episodes"]):
            if e[3] and not has_aired(e, now) and (e[0], e[1]) not in have:
                out.append({"key": shows[0]["key"], "show": shows[0]["title"], "season": e[0], "number": e[1], "title": e[2], "aired": e[3], "stamp": e[4]})
    return sorted(out, key=lambda e: (e["stamp"] or e["aired"], e["show"], e["season"], e["number"]))


def compare(owned, guide, now=None):
    """What is missing from one show. owned holds (season, number, title, airdate)."""
    now = now or datetime.now(timezone.utc)
    aired = [e for e in guide if has_aired(e, now)]
    numbers = {(o[0], o[1]) for o in owned}
    # Sites sometimes number a season differently, so a title or a whole air date also counts as a match.
    guide_titles = Counter(fold(e[2]) for e in guide)
    titles = {t for t in (fold(o[2]) for o in owned) if not PLAIN_TITLE.match(t) and guide_titles[t] == 1}
    dates, aired_on = Counter(o[3] for o in owned if o[3]), Counter(e[3] for e in aired if e[3])
    have = [(e[0], e[1]) in numbers or fold(e[2]) in titles or (e[3] and dates[e[3]] >= aired_on[e[3]]) for e in aired]
    last = max((n for n, ok in enumerate(have) if ok), default=-1)
    row = lambda e: {"season": e[0], "number": e[1], "title": e[2], "aired": e[3]}  # noqa: E731
    regular = {n for n in numbers if n[0]}
    strange = regular - {(e[0], e[1]) for e in guide}
    coming = next((e for e in guide if e[3] and not has_aired(e, now)), None)
    return {"new": [row(e) for n, e in enumerate(aired) if not have[n] and n > last],
            "gaps": [row(e) for n, e in enumerate(aired) if not have[n] and n < last],
            "next": row(coming) if coming else None,
            "odd": len(strange) > max(2, len(regular) * 0.15)}


def report(store):
    """Every show with something missing, plus the shows TVmaze doesn't know."""
    owned, ignored, groups, unmatched = store.owned(), store.ignored(), {}, []
    guides = store.guides(episodes=True)
    for show in store.shows():
        guide = guides.get(show["key"])
        if guide is None:
            continue
        if not guide["tvmaze"]:
            unmatched.append({"key": show["key"], "title": show["title"], "year": show["year"]})
            continue
        # The same show can sit in two libraries. Together they count as one.
        group = groups.setdefault(guide["tvmaze"], {"show": show, "guide": guide, "owned": []})
        group["owned"] += owned.get(show["key"], [])
    out = []
    for g in groups.values():
        found = compare(g["owned"], json.loads(g["guide"]["episodes"]))
        if found["new"] or found["gaps"]:
            out.append({"key": g["show"]["key"], "title": g["show"]["title"], "year": g["show"]["year"],
                        "status": g["guide"]["status"], "url": g["guide"]["url"],
                        "ignored": g["show"]["key"] in ignored, **found})
    return {"shows": out, "unmatched": unmatched, "compared": len(groups)}
