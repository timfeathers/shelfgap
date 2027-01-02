"""Everything that talks to Plex. Only Plex's HTTP API is used, never its database."""
import base64
import json
import random
import threading
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor

import plexapi
import requests
from plexapi.exceptions import BadRequest, NotFound, Unauthorized
from plexapi.server import PlexServer
from plexapi.utils import joinArgs

CHUNK = 100   # titles per write request, which keeps the URL short
PAGE = 120    # titles per read request; Plex warns that it will refuse more
TYPES = {"movie": 1, "show": 2, "season": 3, "episode": 4, "collection": 18}


class PlexError(Exception):
    """A problem to show to the user as it is."""


class SignInNeeded(PlexError):
    """Plex no longer accepts the saved sign-in."""


def _int(value):
    return int(value) if value not in (None, "") else None


def _guid(el, source):
    for guid in el.findall("Guid"):
        gid = guid.get("id", "")
        if gid.startswith(source + "://"):
            return gid.split("://", 1)[1]
    return None


def _trouble(el, own):
    """What Plex itself says is wrong with a title. own is a library of home videos, where nothing gets matched."""
    guid = el.get("guid") or ""
    return "own" if own else " ".join(["unmatched"] * (guid.startswith("local:") or "agents.none:" in guid) + ["poster"] * (not el.get("thumb")))


def _files(el, item, section):
    """The files behind a movie or episode. A title can have several versions, each in several parts."""
    return [{"item": item, "section": section, "path": part.get("file"), "size": _int(part.get("size")) or 0,
             "added": _int(el.get("addedAt")), "entry": int(el.get("ratingKey")), "version": n, "resolution": media.get("videoResolution")}
            for n, media in enumerate(el.findall("Media")) for part in media.findall("Part") if part.get("file")]


def _ratings(el):
    """[(who, score)], with scores the way each site writes them."""
    out = []
    for value, image in ((el.get("rating"), el.get("ratingImage")), (el.get("audienceRating"), el.get("audienceRatingImage"))):
        if not value:
            continue
        site, score = (image or "").split(":")[0], float(value)
        if site == "rottentomatoes":
            who = "Rotten Tomatoes audience" if "upright" in image or "spilled" in image else "Rotten Tomatoes"
            out.append([who, f"{round(score * 10)}%"])
        else:
            out.append([{"imdb": "IMDb", "themoviedb": "TMDB", "thetvdb": "TVDB"}.get(site, "Rating"), f"{score:.1f}"])
    return out


def _file_details(el):
    out = []
    for media in el.findall("Media"):
        for part in media.findall("Part"):
            spoken, subtitles = [], []
            for s in part.findall("Stream"):
                names = {"2": spoken, "3": subtitles}.get(s.get("streamType"))
                name = s.get("language") or "Unknown"
                if names is not None and name not in names:
                    names.append(name)
            out.append({"path": part.get("file") or "", "size": _int(part.get("size")) or 0,
                        "resolution": media.get("videoResolution") or "", "video": media.get("videoCodec") or "",
                        "audio": media.get("audioCodec") or "", "channels": _int(media.get("audioChannels")),
                        "spoken": spoken, "subtitles": subtitles})
    return out


def _label(el):
    """The fields a row in a list view needs."""
    kind = el.get("type")
    row = {"key": int(el.get("ratingKey")), "type": kind, "title": el.get("title", ""),
           "year": _int(el.get("year")), "minutes": round(int(el.get("duration") or 0) / 60000),
           "sub": "", "episodes": _int(el.get("leafCount")) if kind in ("show", "season") else None}
    if kind == "episode":
        row["sub"] = (f'{el.get("grandparentTitle", "")} · '
                      f'S{int(el.get("parentIndex") or 0):02d}E{int(el.get("index") or 0):02d}')
        row["year"] = None
    elif kind == "season":
        row["sub"] = el.get("parentTitle", "")
    if el.get("playlistItemID"):
        row["entry"] = int(el.get("playlistItemID"))
    else:
        row["entry"] = row["key"]
    return row


def moves(now, want):
    """The fewest moves that turn the order now into want, as [(entry, the one before it)]. Both hold the same entries."""
    at, tails, ends, back = {e: n for n, e in enumerate(now)}, [], [], {}
    for e in want:  # the longest run that is in the right order already can stay where it is
        n = bisect_left(tails, at[e])
        tails[n:n + 1], ends[n:n + 1] = [at[e]], [e]
        back[e] = ends[n - 1] if n else None
    stay, e = set(), ends[-1] if ends else None
    while e is not None:
        stay.add(e)
        e = back[e]
    return [(e, want[n - 1] if n else None) for n, e in enumerate(want) if e not in stay]


class Plex:
    def __init__(self, url, token, client_id):
        plexapi.X_PLEX_IDENTIFIER = client_id
        plexapi.BASE_HEADERS.update({
            "X-Plex-Client-Identifier": client_id, "X-Plex-Product": "Shelfgap",
            "X-Plex-Device-Name": "Shelfgap"})
        try:
            self.server = PlexServer(url, token or None, timeout=30)
            # Shared users can sign in too, but only the owner may read the settings.
            self.server.query("/:/prefs")
        except Unauthorized:
            raise PlexError("Plex did not accept this sign-in. Use the account that owns the server.")
        except (requests.RequestException, BadRequest, NotFound) as e:
            raise PlexError(f"Can't reach Plex at {url} ({type(e).__name__}).")
        self.name = self.server.friendlyName

    # --- plumbing ---------------------------------------------------------

    def call(self, path, method="get", /, **params):
        if params:
            path += joinArgs(params)
        try:
            return self.server.query(path, method=getattr(self.server._session, method))
        except NotFound:
            raise PlexError("Plex can't find that any more. It may have been deleted elsewhere.")
        except Unauthorized:
            raise SignInNeeded("Plex refused the request. Reload this page to sign in again.")
        except BadRequest as e:
            if str(e).startswith("(409)"):
                raise PlexError("Plex is still holding that name for a collection that was deleted or renamed. "
                                "Choose a slightly different name.")
            raise PlexError("Plex refused that change.")
        except requests.RequestException as e:
            raise PlexError(f"Plex didn't answer ({type(e).__name__}).")

    def pages(self, path, **params):
        start = 0
        while True:
            data = self.call(path, **params, **{
                "X-Plex-Container-Start": start, "X-Plex-Container-Size": PAGE})
            rows = list(data) if data is not None else []
            yield from (r for r in rows if r.get("ratingKey"))
            start += PAGE
            total = _int(data.get("totalSize")) if data is not None else 0
            if len(rows) < PAGE or (total is not None and start >= total) or len(rows) > PAGE:
                return

    def page(self, path, start, **params):
        """One page of keys, and how many there are in all."""
        data = self.call(path, **params, includeFields="ratingKey",
                         excludeElements="Media,Genre,Director,Writer,Role,Country,Guid,Rating,Image,UltraBlurColors",
                         **{"X-Plex-Container-Start": start, "X-Plex-Container-Size": PAGE})
        keys = [int(e.get("ratingKey")) for e in data if e.get("ratingKey")]
        return keys, _int(data.get("totalSize")) or len(keys)

    def credited(self, section, field):
        """{name: keys of the movies}, as far as Plex's bulk list says: all directors, but only the first few actors."""
        out, tag = {}, {"director": "Director", "actor": "Role"}[field]
        rest = ",".join(x for x in "Media,Genre,Director,Writer,Role,Country,Guid,Rating,Image,UltraBlurColors".split(",") if x != tag)
        for el in self.pages(f"/library/sections/{section}/all", type=TYPES["movie"], excludeElements=rest):
            for person in el.findall(tag):
                if person.get("tag"):
                    out.setdefault(person.get("tag").strip(), set()).add(int(el.get("ratingKey")))
        return out

    def uri(self, keys):
        return f"{self.server._uriRoot()}/library/metadata/{','.join(map(str, keys))}"

    # --- library ----------------------------------------------------------

    def read_library(self, progress=lambda n: None):
        sections, items, files = [], [], []
        for sec in self.call("/library/sections"):
            if sec.get("type") not in ("movie", "show"):
                continue
            sid, kind = int(sec.get("key")), sec.get("type")
            sections.append({"id": sid, "title": sec.get("title"), "type": kind})
            genres, own = self._genres(sid, TYPES[kind]), (sec.get("agent") or "").endswith("agents.none")
            for el in self.pages(f"/library/sections/{sid}/all", type=TYPES[kind], includeGuids=1):
                key = int(el.get("ratingKey"))
                media = el.find("Media")
                if kind == "movie":
                    files += _files(el, key, sid)
                leaves = _int(el.get("leafCount"))
                watched = (int(el.get("viewedLeafCount") or 0) >= leaves > 0) if kind == "show" and leaves \
                    else int(el.get("viewCount") or 0) > 0
                rating = el.get("audienceRating") or el.get("rating")
                items.append({
                    "key": key, "type": kind, "title": el.get("title", ""),
                    "sort_title": el.get("titleSort") or el.get("title", ""),
                    "year": _int(el.get("year")), "section": sid,
                    "minutes": round(int(el.get("duration") or 0) / 60000),
                    "rating": float(rating) if rating else None,
                    "added": _int(el.get("addedAt")), "genres": json.dumps(genres.get(key, [])),
                    "watched": int(watched), "episodes": leaves if kind == "show" else None,
                    "resolution": media.get("videoResolution") if media is not None else None,
                    "imdb": _guid(el, "imdb"), "tmdb": _guid(el, "tmdb"), "tvdb": _guid(el, "tvdb"),
                    "original": el.get("originalTitle") or "", "trouble": _trouble(el, own)})
                if len(items) % 250 == 0:
                    progress(len(items))
        progress(len(items))
        return sections, items, files

    def read_episodes(self):
        """Every episode in every TV library as (show key, season, number, title, air date), and their files."""
        out, files = [], []
        for sec in self.call("/library/sections"):
            if sec.get("type") == "show":
                for el in self.pages(f"/library/sections/{sec.get('key')}/all", type=4):
                    if el.get("grandparentRatingKey"):
                        about = {"season": int(el.get("parentIndex") or 0), "number": _int(el.get("index")), "title": el.get("title", ""), "aired": el.get("originallyAvailableAt") or ""}
                        files += [{**f, **about} for f in _files(el, int(el.get("grandparentRatingKey")), int(sec.get("key")))]
                    if el.get("grandparentRatingKey") and el.get("index"):
                        out.append((int(el.get("grandparentRatingKey")), int(el.get("parentIndex") or 0),
                                    int(el.get("index")), el.get("title", ""), el.get("originallyAvailableAt") or ""))
        return out, files

    def name_episode(self, section, key, title, lock=True):
        """Gives an episode a name. A locked name stays when Plex refreshes the details."""
        self.call(f"/library/sections/{int(section)}/all", "put", **{"type": TYPES["episode"], "id": int(key), "title.value": title, "title.locked": int(lock)})

    # --- files that get another name --------------------------------------

    def scan(self, section, folder):
        """Have Plex look at one folder of a library."""
        self.call(f"/library/sections/{int(section)}/refresh", path=folder)

    def busy(self):
        """Is Plex reading a library or its details right now?"""
        return any(d.get("refreshing") == "1" for d in self.call("/library/sections")) \
            or any((a.get("type") or "").startswith("library.update") for a in self.call("/activities"))

    def playing(self):
        """The files that someone is watching."""
        return {p.get("file") for v in self.call("/status/sessions") for p in v.iter("Part") if p.get("file")} | \
            {int(v.get(k)) for v in self.call("/status/sessions") for k in ("ratingKey", "grandparentRatingKey") if (v.get(k) or "").isdigit()}

    def at(self, section, kind, path):
        """What Plex has for a file: {entry, item} or None."""
        for el in self.call(f"/library/sections/{int(section)}/all", type=TYPES["movie" if kind == "movie" else "episode"], file=path):
            if any(p.get("file") == path for p in el.iter("Part")):
                key = int(el.get("ratingKey"))
                return {"entry": key, "item": key if kind == "movie" else _int(el.get("grandparentRatingKey"))}
        return None

    def files_of(self, kind, key):
        """The paths Plex has now for a movie or show."""
        path = f"/library/metadata/{int(key)}" + ("" if kind == "movie" else "/allLeaves")
        return {p.get("file") for el in self.pages(path) for p in el.iter("Part") if p.get("file")}

    def guid(self, key):
        data = self.call(f"/library/metadata/{int(key)}")
        return data[0].get("guid") or "", data[0].get("title") or ""

    def match(self, key, guid, title):
        self.call(f"/library/metadata/{int(key)}/match", "put", guid=guid, name=title)

    WORDS = ("title", "titleSort", "originalTitle", "summary", "tagline", "studio", "contentRating", "originallyAvailableAt")
    TAGS = {"genre": "Genre", "label": "Label", "country": "Country"}
    PICTURES = {"thumb": "posters", "art": "arts"}

    def keep(self, key, deep=True):
        """What was set by hand on a show, and on its seasons."""
        el = self.call(f"/library/metadata/{int(key)}", includePreferences=1)[0]
        locked = {f.get("name") for f in el.findall("Field") if f.get("locked") == "1"}
        out = {"type": el.get("type"), "section": _int(el.get("librarySectionID")), "guid": el.get("guid") or "", "title": el.get("title") or "", "added": el.get("addedAt"),
               "added_locked": "addedAt" in locked, "stars": el.get("userRating"), "words": {f: el.get(f) or "" for f in self.WORDS if f in locked},
               "tags": {f: [t.get("tag") for t in el.findall(name)] for f, name in self.TAGS.items() if f in locked or f == "label" and el.find(name) is not None},
               "prefs": {s.get("id"): s.get("value") for s in el.iter("Setting") if s.get("value") != s.get("default")}, "pictures": {}, "lists": [], "seasons": {}}
        for f in self.PICTURES:
            if f in locked and el.get(f):
                r = self.server._session.get(self.server.url(el.get(f)), headers=self.server._headers(), timeout=30)
                if r.ok:
                    out["pictures"][f] = base64.b64encode(r.content).decode()
        if deep:
            names = {c.get("tag") for c in el.findall("Collection")}
            if names:
                for c in self.pages(f"/library/sections/{out['section']}/collections"):
                    if c.get("title") in names and c.get("smart") != "1":
                        rows = [r["key"] for r in self.rows("collection", c.get("ratingKey"))]
                        if int(key) in rows:
                            out["lists"].append({"key": int(c.get("ratingKey")), "rows": rows, "was": int(key), "sorted": c.get("collectionSort") == "2"})
            for s in self.pages(f"/library/metadata/{int(key)}/children") if out["type"] == "show" else ():
                out["seasons"][s.get("index")] = self.keep(s.get("ratingKey"), False)
        return out

    def bring_back(self, key, kept, deep=True):
        """Put that on the new entry of the same show."""
        if kept["type"] == "movie":  # Plex takes the rest along by itself
            kept = {**kept, "words": {}, "tags": {}, "added": None, "stars": None, "prefs": {}, "pictures": {}, "seasons": {}}
        args = {"type": TYPES[kept["type"]], "id": int(key)}
        for f, value in kept["words"].items():
            args.update({f"{f}.value": value, f"{f}.locked": 1})
        for f, tags in kept["tags"].items():
            args.update({f"{f}[{n}].tag.tag": t for n, t in enumerate(tags)})
            args[f"{f}.locked"] = 1
        if deep and kept["added"]:
            args.update({"addedAt.value": kept["added"], "addedAt.locked": int(kept["added_locked"])})
        if len(args) > 2:
            self.call(f"/library/sections/{kept['section']}/all", "put", **args)
        if kept["stars"]:
            self.call("/:/rate", "put", key=int(key), identifier="com.plexapp.plugins.library", rating=kept["stars"])
        if kept["prefs"]:
            self.call(f"/library/metadata/{int(key)}/prefs", "put", **kept["prefs"])
        for f, picture in kept["pictures"].items():
            self.picture(f"/library/metadata/{int(key)}/{self.PICTURES[f]}", picture)
        if deep:
            for c in kept["lists"]:
                now = {r["key"] for r in self.rows("collection", c["key"])}
                if int(key) not in now:
                    self.add("collection", c["key"], [int(key)])
                    if c["sorted"]:
                        want = [int(key) if k not in now else k for k in c["rows"] if k in now or k == c["was"]]
                        self.arrange("collection", c["key"], [r["key"] for r in self.rows("collection", c["key"])], want)
            for s in self.pages(f"/library/metadata/{int(key)}/children") if kept["seasons"] else ():
                old = kept["seasons"].get(s.get("index"))
                if old and any(old[k] for k in ("words", "tags", "prefs", "pictures", "stars")):
                    self.bring_back(s.get("ratingKey"), old, False)

    def looks(self, kind, key):
        """What was set by hand on a playlist or collection, such as its poster, for looks_back."""
        if kind == "collection":
            kept = self.keep(key, False)
            return {**kept, "words": {k: v for k, v in kept["words"].items() if k not in ("title", "summary")}}
        el, out = self.call(f"/playlists/{int(key)}")[0], {"pictures": {}}
        if el.get("thumb"):  # without one, Plex makes a picture of what is in it
            r = self.server._session.get(self.server.url(el.get("thumb")), headers=self.server._headers(), timeout=30)
            if r.ok:
                out["pictures"]["thumb"] = base64.b64encode(r.content).decode()
        return out

    def looks_back(self, kind, key, kept):
        if kind == "collection":
            self.bring_back(key, {**kept, "section": self.meta(kind, key)["section"]}, False)
        elif kept["pictures"]:
            self.picture(f"/library/metadata/{int(key)}/posters", kept["pictures"]["thumb"])

    def picture(self, path, picture):
        r = self.server._session.post(self.server.url(path), headers=self.server._headers(), data=base64.b64decode(picture), timeout=60)
        if not r.ok:
            raise PlexError("Plex refused a picture.")

    def folders(self):
        """Where each library lives, as [(title, [folders])]."""
        return [(sec.get("title"), [loc.get("path") for loc in sec.findall("Location")])
                for sec in self.call("/library/sections")]

    def _genres(self, section, kind):
        """Plex shortens the genre list in bulk reads, so ask per genre instead."""
        found = {}
        for genre in self.call(f"/library/sections/{section}/genre", type=kind):
            for el in self.pages(f"/library/sections/{section}/all", type=kind, genre=genre.get("key"),
                                 includeFields="ratingKey", excludeElements="Media,Genre,Director,Writer,"
                                 "Role,Country,Guid,Rating,Image,UltraBlurColors"):
                found.setdefault(int(el.get("ratingKey")), []).append(genre.get("title"))
        return found

    def seasons(self, show):
        out = {}
        for el in self.pages(f"/library/metadata/{show}/allLeaves"):
            season = int(el.get("parentIndex") or 0)
            out.setdefault(season, []).append({
                "key": int(el.get("ratingKey")), "number": _int(el.get("index")), "title": el.get("title", "")})
        return [{"season": n, "episodes": eps} for n, eps in sorted(out.items())]

    def pick_episodes(self, show, count, unwatched):
        """Episodes in a row: from the first one not watched yet, or else from a random spot."""
        rows = [{"key": int(e.get("ratingKey")), "season": int(e.get("parentIndex") or 0), "number": _int(e.get("index")) or 0, "title": e.get("title", ""),
                 "minutes": round(int(e.get("duration") or 0) / 60000), "watched": bool(_int(e.get("viewCount")))}
                for e in self.pages(f"/library/metadata/{int(show)}/allLeaves") if int(e.get("parentIndex") or 0)]
        rows.sort(key=lambda e: (e["season"], e["number"]))
        if unwatched:
            rows = [e for e in rows if not e["watched"]]
            return rows[:count]
        start = random.randint(0, max(0, len(rows) - count))
        return rows[start:start + count]

    def refill(self, key, keys):
        """Put exactly these in a playlist, in this order. The new ones go in first, so it is never empty."""
        self.add("playlist", key, keys)
        rows = self.rows("playlist", key)
        self.remove("playlist", key, [r["entry"] for r in rows if r["key"] not in set(keys)])
        entry = {r["key"]: r["entry"] for r in rows}
        want = [entry[k] for k in keys if k in entry]
        self.arrange("playlist", key, [r["entry"] for r in rows if r["entry"] in set(want)], want)

    def existing(self, keys):
        """The given keys that Plex still has, in the same order."""
        found = set()
        for i in range(0, len(keys), CHUNK):
            part = keys[i:i + CHUNK]
            try:
                data = self.server.query(f"/library/metadata/{','.join(map(str, part))}")
            except NotFound:
                continue
            except requests.RequestException as e:
                raise PlexError(f"Plex didn't answer ({type(e).__name__}).")
            found.update(int(el.get("ratingKey")) for el in data)
        return [k for k in keys if k in found]

    def details(self, key):
        """Everything the details window shows about a movie, show, season or episode."""
        data = self.call(f"/library/metadata/{int(key)}")
        el = next((e for e in data if e.get("ratingKey")), None)
        if el is None:
            raise PlexError("Plex can't find that any more. It may have been deleted elsewhere.")
        kind = el.get("type")
        tags = lambda name: [t.get("tag") for t in el.findall(name) if t.get("tag")]  # noqa: E731
        named = lambda name: [{"name": t.get("tag"), "id": t.get("id") or ""} for t in el.findall(name) if t.get("tag")]  # noqa: E731
        out = {"key": int(el.get("ratingKey")), "type": kind, "title": el.get("title", ""),
               "original": el.get("originalTitle") or "", "year": _int(el.get("year")),
               "section": _int(el.get("librarySectionID")), "summary": el.get("summary") or "", "tagline": el.get("tagline") or "",
               "certificate": el.get("contentRating") or "", "studio": el.get("studio") or "",
               "minutes": round(int(el.get("duration") or 0) / 60000), "released": el.get("originallyAvailableAt") or "",
               "added": _int(el.get("addedAt")), "plays": _int(el.get("viewCount")) or 0, "last_played": _int(el.get("lastViewedAt")),
               "genres": named("Genre"), "directors": named("Director"), "writers": named("Writer"), "producers": named("Producer"), "collections": tags("Collection"),
               "cast": [{"name": r.get("tag"), "id": r.get("id") or "", "role": r.get("role") or ""} for r in el.findall("Role") if r.get("tag")],
               "ratings": _ratings(el), "imdb": _guid(el, "imdb"), "files": _file_details(el), "art": bool(el.get("art")),
               "server": self.server.machineIdentifier}
        if kind == "show":
            out.update(episodes=_int(el.get("leafCount")) or 0, watched=_int(el.get("viewedLeafCount")) or 0)
            out["seasons"] = [
                {"key": int(s.get("ratingKey")), "title": s.get("title", ""), "episodes": _int(s.get("leafCount")) or 0,
                 "watched": _int(s.get("viewedLeafCount")) or 0} for s in self.pages(f"/library/metadata/{int(key)}/children")]
        elif kind == "episode":
            out.update(show=_int(el.get("grandparentRatingKey")), show_title=el.get("grandparentTitle") or "",
                       season=_int(el.get("parentIndex")), number=_int(el.get("index")))
        elif kind == "season":
            out.update(show=_int(el.get("parentRatingKey")), show_title=el.get("parentTitle") or "")
        return out

    def season(self, key):
        return [{"key": int(e.get("ratingKey")), "number": _int(e.get("index")), "title": e.get("title", ""),
                 "summary": e.get("summary") or "", "aired": e.get("originallyAvailableAt") or "",
                 "minutes": round(int(e.get("duration") or 0) / 60000), "watched": bool(_int(e.get("viewCount")))}
                for e in self.pages(f"/library/metadata/{int(key)}/children")]

    def thumb(self, key, width, height, art="thumb"):
        art = f"/library/metadata/{key}/{art}"
        return self.server._session.get(
            self.server.url("/photo/:/transcode" + joinArgs(
                {"url": art, "width": width, "height": height, "minSize": 1, "upscale": 1})),
            headers=self.server._headers(), timeout=20)

    # --- playlists and collections -----------------------------------------

    def _path(self, kind, key):
        return f"/playlists/{int(key)}" if kind == "playlist" else f"/library/collections/{int(key)}"

    def _meta(self, kind, el):
        meta = {"kind": kind, "key": int(el.get("ratingKey")), "title": el.get("title", ""),
                "summary": el.get("summary", ""), "smart": el.get("smart") == "1",
                "count": int(el.get("leafCount" if kind == "playlist" else "childCount") or 0),
                "changed": _int(el.get("updatedAt")) or _int(el.get("addedAt")) or 0}
        if kind == "collection":
            meta.update(section=_int(el.get("librarySectionID")), subtype=el.get("subtype"),
                        sort=int(el.get("collectionSort") or 0))
        else:
            meta["minutes"] = round(int(el.get("duration") or 0) / 60000)
        return meta

    def playlists(self):
        return [self._meta("playlist", el) for el in self.pages("/playlists", playlistType="video")]

    def lists(self):
        out = self.playlists()
        sections = [int(sec.get("key")) for sec in self.call("/library/sections") if sec.get("type") in ("movie", "show")]
        with ThreadPoolExecutor(4) as pool:
            for sid, found in zip(sections, pool.map(lambda s: list(self.pages(f"/library/sections/{s}/collections")), sections)):
                out += [{**self._meta("collection", el), "section": sid} for el in found]
        return out

    def meta(self, kind, key):
        path = self._path(kind, key) if kind == "playlist" else f"/library/metadata/{int(key)}"
        data = self.call(path)
        want = "playlist" if kind == "playlist" else "collection"
        if data is None or not len(data) or data[0].get("type") != want:
            raise PlexError(f"That {kind} no longer exists in Plex.")
        return self._meta(kind, data[0])

    def rows(self, kind, key):
        tail = "/items" if kind == "playlist" else "/children"
        return [_label(el) for el in self.pages(self._path(kind, key) + tail)]

    def contents(self, keys):
        """The titles of many playlists: {key: [title keys]}"""
        with ThreadPoolExecutor(4) as pool:
            return dict(pool.map(lambda key: (key, [r["key"] for r in self.rows("playlist", key)]), keys))

    def _editable(self, kind, key):
        meta = self.meta(kind, key)
        if meta["smart"]:
            raise PlexError(f"“{meta['title']}” is a smart {kind}: Plex fills it from a filter, "
                            "so its titles can't be changed by hand.")
        return meta

    def expand(self, items):
        """Turn shows into their episodes, because that is what a playlist holds."""
        out = []
        for key, kind in items:
            if kind in ("show", "season"):
                leaves = "allLeaves" if kind == "show" else "children"
                out += [int(el.get("ratingKey")) for el in self.pages(f"/library/metadata/{key}/{leaves}")]
            else:
                out.append(key)
        return list(dict.fromkeys(out))

    def name_taken(self, section, title, but=None):
        return any(el.get("title", "").casefold() == title.casefold() and int(el.get("ratingKey")) != but
                   for el in self.pages(f"/library/sections/{section}/collections"))

    def _check_name(self, section, title, but=None):
        """Plex mixes up the contents of two collections with one name, so never make a second."""
        if self.name_taken(section, title, but):
            raise ValueError(f"This library already has a collection called “{title}”. Add to that one, "
                             "or choose another name.")

    def create(self, kind, title, keys, section=None, subtype=None):
        if kind == "collection":
            self._check_name(section, title)
        first = keys[:CHUNK]
        if kind == "playlist":
            args = {"type": "video", "title": title, "smart": 0, "uri": self.uri(first)}
            data = self.call("/playlists", "post", **args)
        else:
            args = {"type": TYPES[subtype], "title": title, "smart": 0, "sectionId": section}
            if first:
                args["uri"] = self.uri(first)
            data = self.call("/library/collections", "post", **args)
        key = int(data[0].get("ratingKey"))
        self._put(kind, key, keys[CHUNK:])
        return key

    def _put(self, kind, key, keys):
        for i in range(0, len(keys), CHUNK):
            self.call(self._path(kind, key) + "/items", "put", uri=self.uri(keys[i:i + CHUNK]))

    def add(self, kind, key, keys):
        """Add keys that aren't in the list yet. Returns how many Plex really added."""
        self._editable(kind, key)
        before = self.rows(kind, key)
        have = {r["key"] for r in before}
        self._put(kind, key, [k for k in keys if k not in have])
        return len(self.rows(kind, key)) - len(before)

    def edit(self, kind, key, title=None, summary=None):
        meta = self.meta(kind, key)
        if kind == "playlist":
            args = {k: v for k, v in (("title", title), ("summary", summary)) if v is not None}
            self.call(self._path(kind, key), "put", **args)
            return
        if title is not None and title != meta["title"]:
            self._check_name(meta["section"], title, meta["key"])
        args = {"type": 18, "id": int(key)}
        for field, value in (("title", title), ("summary", summary)):
            if value is not None:
                args.update({f"{field}.value": value, f"{field}.locked": 1})
        # The shorter /library/metadata route leaves the old name behind on every title.
        self.call(f"/library/sections/{meta['section']}/all", "put", **args)

    def remove(self, kind, key, entries):
        self._editable(kind, key)
        for entry in entries:
            self.call(f"{self._path(kind, key)}/items/{int(entry)}", "delete")

    def move(self, kind, key, entry, after=None):
        meta = self._editable(kind, key)
        if kind == "collection" and meta["sort"] != 2:
            self._make_custom(key)
        args = {"after": int(after)} if after else {}
        self.call(f"{self._path(kind, key)}/items/{int(entry)}/move", "put", **args)

    def _make_custom(self, key):
        """Switch a collection to hand-sorted, starting from the order on screen."""
        self.keep_order(key, [r["key"] for r in self.rows("collection", key)])

    def set_sort(self, key, sort):
        self.call(f"/library/metadata/{int(key)}/prefs", "put", collectionSort=int(sort))

    def keep_order(self, key, keys):
        """Show a collection in exactly this order."""
        self.set_sort(key, 2)
        now = [r["key"] for r in self.rows("collection", key)]
        self.arrange("collection", key, now, [k for k in keys if k in set(now)])

    def arrange(self, kind, key, now, want):
        for entry, previous in moves([e for e in now if e in set(want)], want):
            args = {"after": previous} if previous else {}
            self.call(f"{self._path(kind, key)}/items/{entry}/move", "put", **args)

    def delete(self, kind, key):
        self.call(self._path(kind, key), "delete")


class PinSignIn:
    """Sign in at plex.tv/link, so nobody has to dig out and paste a token."""
    PINS = "https://plex.tv/api/v2/pins"

    def __init__(self, client_id):
        self.headers = {"X-Plex-Client-Identifier": client_id, "X-Plex-Product": "Shelfgap",
                        "Accept": "application/json"}
        self.lock = threading.Lock()
        self.pin = None

    def start(self):
        with self.lock:
            try:
                r = requests.post(self.PINS, headers=self.headers, timeout=15)
                r.raise_for_status()
            except requests.RequestException as e:
                raise PlexError(f"Can't reach plex.tv to start the sign-in ({type(e).__name__}).")
            self.pin = r.json()
            return self.pin["code"]

    def token(self):
        with self.lock:
            if not self.pin:
                raise PlexError("Start the sign-in again.")
            try:
                r = requests.get(f"{self.PINS}/{self.pin['id']}", headers=self.headers, timeout=15)
            except requests.RequestException as e:
                raise PlexError(f"Can't reach plex.tv ({type(e).__name__}).")
            if r.status_code == 404:
                self.pin = None
                raise PlexError("That code expired. Start the sign-in again.")
            return r.json().get("authToken") if r.ok else None
