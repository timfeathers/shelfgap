"""How files and folders are named, next to how Plex's naming guide has it. This only reports. moving.py does the renaming.

The guide: https://support.plex.tv/articles/naming-and-organizing-your-tv-show-files/
    Show (2005)/Season 01/Show (2005) - S01E01 - Title.mkv    Movie (1995)/Movie (1995).mkv
Plex reads more than that. So "worth" is what can lead Plex wrong, and "style" is what it reads fine.
"""
import re
from collections import Counter, defaultdict

from . import mistakes
from .importer import TAIL, fold, key as same_key

YEAR = r"(?:18|19|20)\d\d"
TAGS = re.compile(r"\{(?:tmdb|tvdb|imdb|edition)-[^{}]+\}", re.I)
HOLDS = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
CODE = re.compile(r"(?<![a-z0-9])s(\d{1,4})[ ._-]*((?:-?[ ._]*ep?\d{1,4}(?:-\d{1,4}(?!\d))?)+)|(?<![a-z0-9])(\d{1,2})x(\d{1,3})(?!\d)", re.I)
DATE = re.compile(rf"(?<!\d)(?:{YEAR}[ ._-]\d\d[ ._-]\d\d|\d\d[ ._-]\d\d[ ._-]{YEAR})(?!\d)")
SEASON = re.compile(r"^season[ ._-]*0*(\d{1,4})\b", re.I)
SPECIALS = re.compile(r"^(?:specials|season[ ._-]*0+)$", re.I)
SEASONLIKE = re.compile(r"^(?:season|series|staffel|saison|temporada|stagione|seizoen|s)[ ._-]*\d{1,4}(?!\w)|^specials?$|^extras?$|^(?:disc|disk|cd|dvd)[ ._-]*\d+$", re.I)
PLAIN = re.compile(r"^\W*(?:(?:episode|folge|épisode|episodio|aflevering|part|chapter)\W*\d+|tb[ad]|\d+)?\W*$", re.I)
PACK = re.compile(r"(?:s\d+(?:e\d+)*|seasons?|series|staffel|saison|temporada|stagione|seizoen|complete)$")  # a word that says which seasons are in a folder
RESOLUTION = re.compile(r"(?<![a-z0-9])(?:\d{3,4}[pi]|4k)(?![a-z0-9])", re.I)
SOURCE = re.compile(r"(?<![a-z0-9])(?:blu-?ray|b[rd]-?rip|web-?dl|web-?rip|hd-?rip|dvd-?rip|hdtv|remux|uhd)(?![a-z0-9])", re.I)
LOOSER = re.compile(r"(?<![a-z0-9])(?:web|dvd|dv|hdr(?:10)?)(?![a-z0-9]|-?(?:dl|rip)(?![a-z0-9]))", re.I)  # only behind a resolution, because Charlotte's Web isn't one
PRETTY = {"bluray": "BluRay", "brrip": "BRRip", "bdrip": "BDRip", "webdl": "WEB-DL", "webrip": "WEBRip", "hdrip": "HDRip", "dvdrip": "DVDRip"}
PLACES = {"us", "uk", "au", "ca", "nz"}
LONGEST = 200  # bytes in a name, to stay under the 255 that most drives allow


def clean(text):
    """Without the characters that some drives or systems refuse."""
    text = re.sub(r"\s*:\s+", " - ", text or "")
    text = re.sub(r'[/\\|:]', "-", text)
    text = re.sub(r'[<>"?*\x00-\x1f]', "", text)
    return re.sub(r"\s+", " ", text).strip().rstrip(".")


def titled(title, year):
    """"Show (US) (2005)": the title with its year once, at the end."""
    m = TAIL.search(title or "")
    if m and m[1]:
        title, year = title[:m.start()], int(m[1])
    return clean(title) + (f" ({year})" if year else "")


def split(path):
    parts = re.split(r"[\\/]", path)
    return parts[:-1], *re.match(r"^(.*?)(\.[A-Za-z0-9]{2,5})?$", parts[-1], re.S).groups(default="")


def plain(episode):
    """Is this only a number instead of a name?"""
    return bool(PLAIN.match(episode or ""))


def _root(folders, roots):
    """How many of these folders belong to the place of the library."""
    best = 0
    for r in roots:
        r = [p for p in re.split(r"[\\/]", r) if p]
        mine = [p for p in folders if p]
        if mine[:len(r)] == r and len(r) > best:
            best = len(r)
    return best + (len(folders) - len([p for p in folders if p]))


def _tags(text):
    return "".join(" " + t for t in dict.fromkeys(TAGS.findall(text)))


def _cut(text):
    while len(text.encode()) > LONGEST:
        text = text[:-1].rstrip()
    return text


def quality(*names):
    """What a name says about the quality, such as ["1080p", "BluRay"]. The first name that says something counts."""
    for name in names:
        size = RESOLUTION.search(name)
        found = [*RESOLUTION.finditer(name), *SOURCE.finditer(name), *(LOOSER.finditer(name, size.end()) if size else ())]
        words = [m[0].lower().replace("-", "") for m in sorted(found, key=lambda m: m.start())]
        if words:
            return list(dict.fromkeys(PRETTY.get(w) or (w if re.match(r"\d{3}", w) else w.upper()) for w in words))
    return []


def _bracket(words):
    return f" [{' '.join(words)}]" if words else ""


class _Free:
    """Hands out paths, never the same one twice."""
    def __init__(self):
        self.used = set()

    def take(self, folder, stem, ext):
        n, name = 1, stem
        while "/".join([*folder, name + ext]).lower() in self.used:
            n += 1
            name = f"{stem} - version {n}"
        self.used.add("/".join([*folder, name + ext]).lower())
        return [*folder, name + ext]


def _names(text, item):
    """Does a name start with this title? Returns what comes after it, or None."""
    for title in (item["title"], item["original"]):
        base = TAIL.sub("", title or "")
        for t in (base, clean(base), title or "", clean(title)):
            if t and text.lower().startswith(t.lower()) and not text[len(t):len(t) + 1].isalnum():
                return text[len(t):]
    return None


def _words(text):
    return re.findall(r"\w+", fold(re.sub(r"[._]", " ", text or "")))


def _titles(item, own, stem):
    """The words of each title that a folder of this show can have: from Plex, and what the folders and the file put before the season."""
    found = [TAIL.sub("", t or "") for t in (item["title"], item["original"])]
    for text in [*own, stem]:
        m = re.search(r"(?<![a-z0-9])(?:s\d{1,4}|seasons?[ ._-]*\d+|\d{1,2}x\d{2,3})(?![a-z0-9]*[a-df-z])", text, re.I)
        if m:
            found.append(re.sub(rf"[ ._(\[-]+{YEAR}\W*$", "", text[:m.start()]))
    return [w for t in found if (w := _words(t)) and re.search(r"[^\W\d_]|\d{2}", " ".join(w))]


def _whole(folder, item, titles, shared):
    """Is this the folder of the whole show? "Show S01-S06 (2011-)" is. "Show", with other titles in it as well, is a group."""
    words = _words(HOLDS.sub(" ", folder))
    for t in titles:
        if words[:len(t)] != t:
            continue
        rest = words[len(t):]
        while rest and rest[0] in PLACES:
            rest = rest[1:]
        if any(PACK.match(w) and (not shared or re.match(r"s\d|season", w)) for w in rest[:4]):
            return True
        if not shared and (not rest or re.fullmatch(YEAR, rest[0]) and (not item["year"] or abs(int(rest[0]) - item["year"]) <= 1)):
            return True
    return False


def movie(item, files, roots, free, shared=(), keep_quality=False):
    """[{path, want, level, why}] for each file of a movie. shared are the folders that other titles use too."""
    out, versions = [], {(f["entry"], f["version"]) for f in files}
    parts, marks = Counter((f["entry"], f["version"]) for f in files), Counter()
    for f in sorted(files, key=lambda f: (f["entry"], f["version"], f["path"])):
        folders, stem, ext = split(f["path"])
        top = _root(folders, roots)
        own, tags = folders[top:], _tags(stem) or _tags(folders[-1] if len(folders) > top else "")
        name = titled(item["title"], item["year"])
        bare = HOLDS.sub("", stem).strip()
        rest = _names(bare, item)
        level, why = "", []
        # 2049 in "Blade.Runner.2049.mkv" is not the year of the movie, so only a year that fits counts.
        years = [int(y) for t in (rest if rest is not None else bare, *own[-1:]) for y in re.findall(rf"(?<!\d){YEAR}(?!\d)", t)]
        if item["year"] and not any(abs(y - item["year"]) <= 1 for y in years):
            level, why = "worth", ["no year"]
        elif not (rest is not None and item["year"] and re.match(rf"\s*\({item['year']}\)\s*(?:$|-\s*\S)", rest)):
            level, why = "style", ["written another way"]
        marks[f["entry"], f["version"]] += 1
        extra = f" - {_sharp(f['resolution'])}" if len(versions) > 1 and f["resolution"] else ""
        cut = f" - pt{marks[f['entry'], f['version']]}" if parts[f["entry"], f["version"]] > 1 else ""
        if not level and (len(versions) > 1 or cut):  # these need a difference in their names, and have one
            extra, cut = "", re.sub(r"^\s*\(\d+\)", "", rest).rstrip() if rest else ""
        # A folder that only holds this movie is renamed with it. A movie without a folder of its own gets one.
        group = own and "/".join(folders) in shared and not any(abs(int(y) - (item["year"] or 0)) <= 1 for y in re.findall(rf"(?<!\d){YEAR}(?!\d)", own[-1]))
        base = own[:-1] if own and not group and (_names(HOLDS.sub("", own[-1]).strip(), item) is not None or same_key(re.sub(r"[._]", " ", own[-1])).startswith(same_key(TAIL.sub("", item["title"])))) else own
        keep = not level
        said = [w for w in quality(stem, *own[-1:]) if not extra or not RESOLUTION.fullmatch(w)] if keep_quality else []
        want = free.take(folders[:top] + ([*own] if keep else [*base, name + (_tags(own[-1]) if own and base != own else "")]), stem if keep else _cut(name + tags) + _bracket(said) + extra + cut, ext)
        out.append({"path": f["path"], "want": f["path"] if keep else "/".join(want), "level": level, "why": why})
    return out


def _sharp(resolution):
    return resolution + "p" if resolution.isdigit() else resolution.upper()


def show(item, files, episodes, roots, free, titles=None, shared=(), keep_quality=False):
    """The same for the episodes of a show. episodes is {key: {season, number, title, aired}}. shared are the folders that other titles use too."""
    out, titles = [], titles or {}
    by_path, versions = defaultdict(list), defaultdict(set)
    for f in files:
        by_path[f["path"]].append(f)
        versions[f["entry"]].add(f["version"])
    parts, marks = Counter((f["entry"], f["version"]) for f in files), Counter()
    name = titled(item["title"], item["year"])
    for path in sorted(by_path):
        rows = by_path[path]
        eps = sorted((episodes[f["entry"]] for f in rows if f["entry"] in episodes), key=lambda e: (e["season"], e["number"] or 0))
        folders, stem, ext = split(path)
        top = _root(folders, roots)
        own = folders[top:]
        at = len(own)
        while at and SEASONLIKE.match(own[at - 1]) and at > 1:
            at -= 1
        # The outermost folder that is about this show is its folder, whatever the folders in it are called.
        known = _titles(item, own, stem)
        at = next((n for n in range(1, at) if _whole(own[n - 1], item, known, "/".join(folders[:top + n]) in shared)), at)
        upper, mine, seasons = own[:max(at - 1, 0)], own[at - 1] if at else "", own[at:]
        if not eps or any(e["number"] is None for e in eps):
            continue
        season, numbers = eps[0]["season"], [e["number"] for e in eps if e["season"] == eps[0]["season"]]
        why, minor = [], []
        # The folder of the show
        rest = _names(HOLDS.sub("", mine).strip(), item) if mine else None
        if not mine:
            why.append("no folder for the show")
        elif item["year"] and not re.search(rf"(?<!\d){YEAR}(?!\d)", mine):
            why.append("no year in the show's folder")
        elif not (rest is not None and re.match(rf"\s*(?:\([A-Z]{{2,3}}\)\s*)?(?:\({YEAR}\))?\s*$", rest)):
            minor.append("the show's folder is written another way")
        keep_mine = bool(mine) and not why and not minor
        # The folder of the season
        between = next((n for n, s in enumerate(seasons) if SPECIALS.match(s) or SEASON.match(s)), 0)
        if between:
            why.append("a folder too many")
            seasons = seasons[between:]
        said = SPECIALS.match(seasons[0]) and (0,) or (m := SEASON.match(seasons[0])) and (int(m[1]),) if seasons else None
        if not seasons:
            why.append("no season folder")
        elif not said:
            why.append("the season folder isn't called Season")
        elif said[0] != season:
            why.append("another season's folder")
        keep_season = bool(said) and said[0] == season
        # The file
        bare = HOLDS.sub(" ", stem)
        code, date = CODE.search(bare), DATE.search(bare)
        keep_file = False
        if not code and not date:
            why.append("no S01E01 in the name")
        elif code and (int(code[1] or code[3]) != season or not {int(n) for n in re.findall(r"\d+", code[2] or code[4])} & set(numbers)):
            why.append("another number than Plex shows")
        elif _names(bare.strip(), item) is None or not re.match(r"\s*(?:\([A-Z]{2,3}\))?\s*(?:\(\d{4}\))?\s*-\s*(?:s\d+e\d+|\d+[ ._-]\d+[ ._-]\d+)(?:-?e?\d+)*\s*(?:$|-\s*\S)", _names(bare.strip(), item), re.I):
            minor.append("written another way")
        else:
            keep_file = True
        first = rows[0]
        mark = (first["entry"], first["version"])
        marks[mark] += 1
        number = f"S{season:02d}E{numbers[0]:02d}" + (f"-E{numbers[-1]:02d}" if numbers[-1] != numbers[0] else "")
        called = [t for e in eps if not plain(t := titles.get((e["season"], e["number"])) if plain(e["title"]) else e["title"]) and t]
        new = _cut(f"{name} - {number}" + (f" - {clean(' & '.join(called))}" if called else "")) + _tags(stem)
        said = quality(stem, *reversed(own)) if keep_quality else []
        if len(versions[first["entry"]]) > 1 and first["resolution"] and not any(RESOLUTION.fullmatch(w) for w in said):
            said = [_sharp(first["resolution"]), *said]
        new += _bracket(said)
        if parts[mark] > 1 and len(rows) == 1:
            new += f" - pt{marks[mark]}"
        folder = [*folders[:top], *upper, mine if keep_mine else name + _tags(mine), *([seasons[0]] if keep_season else [f"Season {season:02d}"])]
        want = free.take(folder, stem if keep_file else new, ext)
        level = "worth" if why else "style" if minor else ""
        out.append({"path": path, "want": "/".join(want) if level else path, "level": level, "why": why or minor})
    return out


def report(items, files, episodes, roots, fine=(), guides=None, keep_quality=False):
    """[{key, state, why, files, off, sample}] for every title with a name that differs. state is worth, style or match.

    keep_quality: new names end with what the old ones say about the quality, such as [1080p BluRay]."""
    by, eps, out, free = defaultdict(list), {e["key"]: e for e in episodes}, [], _Free()
    for f in files:
        by[f["item"]].append(f)
    folders = {}  # {folder: the title in it, or None for more than one}
    for path, i in {("/".join(split(f["path"])[0]), f["item"]) for f in files}:
        while path:
            if folders.setdefault(path, i) != i:
                folders[path] = None
            path = path.rpartition("/")[0]
    shared = {f for f, i in folders.items() if i is None}
    for i in items:
        mine, trouble = by.get(i["key"]), (i["trouble"] or "").split()
        if not mine or "own" in trouble:
            continue
        paths = {f["path"] if i["type"] == "movie" else re.sub(r"[^\\/]*$", "x", f["path"]) for f in mine}
        if "unmatched" in trouble or i["key"] not in fine and mistakes.doubt(i, sorted(paths)):
            out.append({"key": i["key"], "state": "match", "why": ["not matched" if "unmatched" in trouble else "maybe the wrong match"], "files": len(paths), "off": 0, "rows": []})
            continue
        rows = movie(i, mine, roots, free, shared, keep_quality) if i["type"] == "movie" else show(i, mine, eps, roots, free, (guides or {}).get(i["key"]), shared, keep_quality)
        off = [r for r in rows if r["level"]]
        if off:
            state = "worth" if any(r["level"] == "worth" for r in off) else "style"
            whys = Counter(w for r in off if r["level"] == state for w in r["why"])
            out.append({"key": i["key"], "state": state, "why": [w for w, _ in whys.most_common(3)], "files": len(rows), "off": len(off), "rows": off, "fine": [r["path"] for r in rows if not r["level"]]})
    return out


def nameless(shows, episodes, guides):
    """Episodes that Plex only calls "Episode 5", with the name from the episode guide.

    guides is {show: [[season, number, title, aired, ...]]}. sure: the date or the other names of the season agree,
    so both count the same way."""
    by, out = defaultdict(list), []
    for e in episodes:
        by[e["show"]].append(e)
    for s in shows:
        guide = {(g[0], g[1]): g for g in guides.get(s["key"], [])}
        found = []
        for season in {e["season"] for e in by[s["key"]]}:
            mine = [e for e in by[s["key"]] if e["season"] == season]
            known = [(e, guide[season, e["number"]]) for e in mine if not plain(e["title"]) and (season, e["number"]) in guide]
            agree = len(known) >= 2 and sum(fold(e["title"]) == fold(g[2]) for e, g in known) >= 0.8 * len(known)
            clash = len(known) >= 2 and sum(fold(e["title"]) == fold(g[2]) for e, g in known) < 0.5 * len(known)
            for e in mine:
                g = guide.get((season, e["number"]))
                if g and plain(e["title"]) and not plain(g[2]):
                    dates = e["aired"] and g[3] and e["aired"] == g[3]
                    found.append({"key": e["key"], "season": season, "number": e["number"], "old": e["title"], "new": g[2], "sure": bool(dates or agree) and not clash})
        if found:
            out.append({"show": s["key"], "episodes": sorted(found, key=lambda e: (e["season"], e["number"]))})
    return out
