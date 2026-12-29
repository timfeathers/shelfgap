"""Rolls a saved Surprise me recipe without a browser, for playlists that refresh by themselves.

The page does the same in static/surprise.js, where every click shows a new pick at once. The moods have to be the same in both.
"""
import calendar
import math
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .importer import fold

# Each mood is (genres it wants, genres it avoids).
MOODS = {
    "laugh": (["comedy"], ["horror", "war"]),
    "good": (["comedy", "family", "romance", "music", "animation"], ["horror", "war", "thriller", "crime", "suspense"]),
    "tense": (["thriller", "suspense", "action", "crime"], ["family", "comedy", "documentary"]),
    "scary": (["horror"], ["family", "comedy"]),
    "far": (["adventure", "fantasy", "science fiction", "sci fi"], ["documentary"]),
    "think": (["drama", "history", "biography", "mystery"], ["horror", "action", "comedy"]),
    "love": (["romance"], ["horror", "war"]),
    "real": (["documentary", "biography", "history"], []),
    "kids": (["family", "animation", "children", "kids"], ["horror", "thriller", "crime", "war", "adult"]),
}
PLAIN = {"what": "movie", "moods": [], "want": [], "avoid": [], "decade": "", "section": "", "floor": 6.5, "unwatched": True, "by": "hours",
         "hours": 6, "count": 10, "length": "", "lean": "", "run": 1, "more": []}


def pool(kind, mix, items, found=None):
    """The movies or shows that fit. found is what Plex's own filters say: (keys or None, keys to leave out)."""
    moods, want, avoid = [MOODS[m] for m in mix["moods"] if m in MOODS], set(mix["want"]), set(mix["avoid"])
    keys, without = found or (None, set())

    def fits(i):
        if i["type"] != kind or mix["section"] and i["section"] != int(mix["section"]) or mix["decade"] and (i["year"] or 0) // 10 * 10 != int(mix["decade"]) \
                or mix["unwatched"] and i["watched"] or mix["floor"] and not (i["rating"] or 0) >= mix["floor"]:
            return False
        long = i["minutes"] or 0
        if kind == "movie" and (long <= 0 or long > {"short": 95, "mid": 125}.get(mix["length"], math.inf) or mix["length"] == "long" and long < 125):
            return False
        if keys is not None and i["key"] not in keys or i["key"] in without or avoid & set(i["genres"]):
            return False
        if not moods and not want or want & set(i["genres"]):
            return True
        has = [fold(g) for g in i["genres"]]
        some = lambda names: any(n in g for n in names for g in has)  # noqa: E731
        return any(some(yes) and not some(no) for yes, no in moods)
    return [i for i in items if fits(i)]


def order(fitting, lean, rng):
    """A random order, in which titles that the lean favors tend to come sooner. One copy of each title."""
    place = {}
    if lean in ("fresh", "shelf", "old"):
        by = (lambda i: i["year"] or 9999) if lean == "old" else (lambda i: -(i["added"] or 0)) if lean == "fresh" else (lambda i: i["added"] or 0)
        place = {i["key"]: n for n, i in enumerate(sorted(fitting, key=by))}

    def weight(i):
        if lean == "rated":
            return max(0.2, (i["rating"] or 5) - 5) ** 3
        return 1 / (0.05 + place[i["key"]] / len(fitting)) ** 1.5 if place else 1
    out, seen = [], set()
    for i in sorted(fitting, key=lambda i: -math.log(rng.random() or 1e-9) / weight(i)):
        name = (i["type"], fold(i["title"]), i["year"])
        if name not in seen:
            seen.add(name)
            out.append(i)
    return out


def _movies(fitting, lean, count, minutes, rng):
    if count is not None:
        return [i["key"] for i in order(fitting, lean, rng)[:max(0, count)]]
    best, off = [], math.inf
    for _ in range(8):
        out, left = [], minutes
        for i in order(fitting, lean, rng):
            if left < 20:
                break
            if i["minutes"] <= left + 10:
                out.append(i["key"])
                left -= i["minutes"]
        if abs(left) < off:
            best, off = out, abs(left)
        if off <= 5:
            break
    return best


def _episodes(fitting, mix, count, minutes, ask, rng):
    """Blocks of [(key, minutes)]: one episode, a few in a row, or all from one show."""
    shows = order(fitting, mix["lean"], rng)
    if not shows:
        return []
    usual = sum(i["minutes"] or 40 for i in shows[:20]) / len(shows[:20])
    need, run = max(1, math.ceil(count if count is not None else minutes / usual * 1.3)), int(mix["run"])
    # A few spare shows, because some turn out to have nothing left to watch.
    shows = shows[:5 if not run else min(40, math.ceil(need / run) + 4)]
    rounds = max(1, math.ceil(need / run / max(1, len(shows) - 4))) if run else 1
    found = {i["key"]: [(e["key"], e["minutes"] or i["minutes"] or 0) for e in ask(i["key"], min(200, run * rounds if run else need), mix["unwatched"])] for i in shows}
    full = [f for f in found.values() if f]
    blocks = full[:1] if not run else [f[r * run:(r + 1) * run] for r in range(rounds) for f in full]
    out, left = [], count if count is not None else minutes
    for block in blocks:
        fits = []
        for e in block:
            cost = 1 if count is not None else e[1]
            if cost > left + (0 if count is not None else 10):
                break
            fits.append(e)
            left -= cost
        if fits:
            out.append(fits)
        if left <= 0:
            break
    return out


def roll(mix, items, ask, found=None, rng=random):
    """The keys for one playlist. ask(show, count, unwatched) gives episodes in a row."""
    mix = {**PLAIN, **mix}
    count, minutes = (int(mix["count"]), None) if mix["by"] == "count" else (None, float(mix["hours"]) * 60)
    both, blocks = mix["what"] == "both", []
    if mix["what"] != "movie":
        half = (math.ceil(count / 2) if count is not None else None, minutes / 2 if minutes else None) if both else (count, minutes)
        blocks = _episodes(pool("show", mix, items, found), mix, *half, ask, rng)
    if mix["what"] != "show":
        used = [e for b in blocks for e in b]
        rest = (count - len(used), None) if count is not None else (None, minutes - sum(m for _, m in used))
        blocks += [[(k, 0)] for k in _movies(pool("movie", mix, items, found), mix["lean"], *rest, rng)]
    if both:
        rng.shuffle(blocks)
    return [k for b in blocks for k, _ in b]


def check_plan(plan):
    """A schedule as the page sends it, or None for no schedule."""
    if not plan:
        return None
    try:
        out = {"each": plan["each"], "day": int(plan.get("day") or 0), "hour": int(plan["hour"]), "zone": str(plan["zone"])}
        ZoneInfo(out["zone"])
    except (KeyError, TypeError, ValueError, OSError):
        raise ValueError("Expected a schedule")
    if out["each"] not in ("day", "week", "month") or not 0 <= out["hour"] < 24 or not (0 <= out["day"] < 7 if out["each"] == "week" else 0 <= out["day"] <= 31):
        raise ValueError("Expected a schedule")
    return out


def next_time(plan, after):
    """The first moment after the given one. Weekdays count from Monday, and a month without a 31st uses its last day."""
    zone = ZoneInfo(plan["zone"])
    day = datetime.fromtimestamp(after, zone).date()
    for n in range(64):
        d = day + timedelta(days=n)
        if plan["each"] == "week" and d.weekday() != plan["day"] or plan["each"] == "month" and d.day != min(max(1, plan["day"]), calendar.monthrange(d.year, d.month)[1]):
            continue
        at = int(datetime(d.year, d.month, d.day, plan["hour"], tzinfo=zone).timestamp())
        if at > after:
            return at
    raise ValueError("Expected a schedule")
