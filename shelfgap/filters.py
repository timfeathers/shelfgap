"""Plex's own filters, asked from Plex itself, so nothing depends on what the bulk lists leave out.

Each condition is looked up on its own and gives a set of movies and shows. For shows, a filter that only
exists for episodes (such as resolution) finds shows with at least one episode that fits.
"""
import re
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import unquote

from .plex import PlexError

PEOPLE = {"actor": "Actor", "director": "Director", "writer": "Writer", "producer": "Producer"}
# These have their own control above the list.
ELSEWHERE = {"unwatched", "unwatchedLeaves", "decade"}
NAMES = {"dovi": "Dolby Vision", "location": "Folder", "label": "Label", "unmatched": "Not matched by Plex",
         "inProgress": "Partly watched", "contentRating": "Age rating", "audioLayout": "Audio channels", "videoCodec": "Video format", "audioCodec": "Audio format",
         "subtitleCodec": "Subtitle format", "audioLanguage": "Audio language", "subtitleLanguage": "Subtitle language"}


class Filters:
    """Keeps answers about people until the library is read again (make a new one then), and others for ten minutes."""
    KEEP = 600

    def __init__(self, plex):
        self.plex, self.lock = plex, threading.Lock()
        self.cache = {}

    def _once(self, key, work):
        """Do the work once, also when several requests want it at the same moment."""
        lasting = isinstance(key, str) or key[1] in PEOPLE
        with self.lock:
            at, answer = self.cache.get(key, (0, None))
            mine = answer is None or not lasting and time.time() - at > self.KEEP
            if mine:
                answer = Future()
                self.cache[key] = time.time(), answer
        if mine:
            try:
                answer.set_result(work())
            except BaseException as e:
                with self.lock:
                    if self.cache.get(key, (0, None))[1] is answer:
                        del self.cache[key]
                answer.set_exception(e)
        return answer.result()

    def _each(self, work, over):
        """Ask Plex several things side by side."""
        over = list(over)
        if len(over) < 2:
            return [work(x) for x in over]
        with ThreadPoolExecutor(min(4, len(over))) as pool:
            return list(pool.map(work, over))

    def forget(self, field):
        with self.lock:
            for key in [k for k in self.cache if k[1] == field]:
                del self.cache[key]

    def warm(self):
        """Fetch the long lists of people ahead of time, one by one, so the first click on a name is quick."""
        for field in PEOPLE:
            if field in self._offered():
                self.values(field)

    def _sections(self):
        return self._once("sections", lambda: [
            (int(s.get("key")), s.get("type")) for s in self.plex.call("/library/sections") if s.get("type") in ("movie", "show")])

    def _offered(self):
        """{field: {"title", "kind", "where": {(section, type number): its name in a query}}}"""
        def read():
            out = {}
            asks = [(section, number) for section, kind in self._sections() for number in ((1,) if kind == "movie" else (2, 4))]
            answers = self._each(lambda a: self.plex.call(f"/library/sections/{a[0]}/filters", type=a[1]), asks)
            for (section, number), offered in zip(asks, answers):
                prefix = "episode." if number == 4 else ""
                for f in offered:
                    name = f.get("filter")
                    if not name or name in ELSEWHERE:
                        continue
                    field = out.setdefault(name, {"title": NAMES.get(name, f.get("title")), "kind": f.get("filterType"), "where": {}})
                    # A show's own year or collection wins over its episodes'.
                    if number != 4 or (section, 2) not in field["where"]:
                        field["where"][section, number] = prefix + name
                if number == 4:
                    for name in PEOPLE:  # guests and episode directors, which Plex keeps on the episode
                        if name in out:
                            out[name]["where"][section, 4] = prefix + name
            return out
        return self._once("offered", read)

    def fields(self):
        kinds = dict(self._sections())
        return [{"field": name, "title": f["title"], "kind": f["kind"], "types": sorted({kinds[s] for s, _ in f["where"]})}
                for name, f in self._offered().items()]

    def credited(self, field):
        """{name: keys of the movies you own} for directors or actors."""
        def read():
            out = {}
            for section, kind in self._sections():
                if kind == "movie":
                    for name, keys in self.plex.credited(section, field).items():
                        out.setdefault(name, set()).update(keys)
            return out
        return self._once("credited " + field, read)

    def _field(self, name):
        try:
            return self._offered()[name]
        except KeyError:
            raise ValueError("Plex doesn't offer that filter.")

    def values(self, name):
        """[{"title", "ids"}] of a field, with the same name from several libraries joined."""
        field = self._field(name)

        def read():
            found = {}
            for answer in self._each(lambda a: self.plex.call(f"/library/sections/{a[0]}/{name}", type=a[1]), field["where"]):
                for d in answer:
                    if d.get("key"):
                        found.setdefault(d.get("title") or "", set()).add(unquote(d.get("key").split("/")[-1] if d.get("key").startswith("/") else d.get("key")))
            return [{"title": t, "ids": sorted(ids)} for t, ids in found.items() if t]
        return self._once(("values", name), read)

    def suggest(self, name, text, most=100):
        """Values that contain the text. Plex's list of actors only has the first few of each cast, so search it too."""
        words = text.casefold().split()
        found = {v["title"]: set(v["ids"]) for v in self.values(name) if all(w in v["title"].casefold() for w in words)}
        if name in PEOPLE and words:
            for title, field, tag in self._search(text):
                if field == name and all(w in title.casefold() for w in words):
                    found.setdefault(title, set()).add(tag)
        rows = [{"title": t, "ids": sorted(ids)} for t, ids in found.items()]
        start = text.casefold()
        if words:
            rows.sort(key=lambda r: (not r["title"].casefold().startswith(start), r["title"].casefold()))
        return {"values": rows[:most], "more": max(0, len(rows) - most)}

    def _search(self, text):
        out = set()
        results = self.plex.call("/library/search", query=text, searchTypes="people", limit=100)
        for result in results if results is not None else []:
            for tag in result.iter("Directory"):
                field, _, number = (tag.get("filter") or "").partition("=")
                if field in PEOPLE and number:
                    out.add((tag.get("tag") or "", field, number))
        return out

    def _keys(self, path, **params):
        """Every key a query gives, with the pages after the first read side by side."""
        first, total = self.plex.page(path, 0, **params)
        if total <= len(first):
            return set(first)
        with ThreadPoolExecutor(6) as pool:
            rest = pool.map(lambda start: self.plex.page(path, start, **params)[0], range(len(first), total, len(first)))
            return set(first).union(*rest)

    def matching(self, name, value):
        field = self._field(name)

        def read():
            return set().union(*self._each(lambda a: self._keys(f"/library/sections/{a[0][0]}/all", type=min(a[0][1], 2), **{a[1]: value}), field["where"].items()))
        return self._once(("keys", name, value), read)

    def find(self, conditions):
        """Titles that fit every condition: (matching keys or None for no limit, keys to leave out)."""
        wanted, unwanted = None, set()
        for c in conditions:
            name, ids = c.get("field"), c.get("ids")
            if not isinstance(name, str) or not isinstance(ids, list) or not 0 < len(ids) <= 200 or not all(isinstance(i, str) for i in ids):
                raise ValueError("Unknown filter")
            fits = set().union(*(self.matching(name, i) for i in ids))
            if c.get("not"):
                unwanted |= fits
            else:
                wanted = fits if wanted is None else wanted & fits
        return wanted, unwanted

    def person(self, name, known=()):
        """What you own with a person, by role. known holds (field, id) pairs that are certain."""
        name = name.strip()
        tags = {(f, i) for f, i in known if f in PEOPLE and re.fullmatch(r"\d+", i)}
        same = lambda title: title.strip().casefold() == name.casefold()  # noqa: E731
        tags |= {(field, tag) for title, field, tag in self._search(name) if same(title)}
        for field in PEOPLE:
            if field in self._offered():
                tags |= {(field, i) for v in self.values(field) if same(v["title"]) for i in v["ids"]}
        roles, tags = {}, [t for t in tags if t[0] in self._offered()]
        for (field, _), keys in zip(tags, self._each(lambda t: self.matching(*t), tags)):
            roles.setdefault(field, set()).update(keys)
        if not any(roles.values()):
            raise PlexError(f"Plex doesn't list anything with {name}.")
        return {f: sorted(roles[f]) for f in PEOPLE if roles.get(f)}
