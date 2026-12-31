"""Read a list of episodes of one series, such as "the 25 best episodes", and find them in the library.

The titles and numbers of all its episodes are known, from Plex and from the episode guide. So this looks for lines
with a number ("S03E10", "Season 3, Episode 10") or one of those titles, and joins the two when they stand close together.
"""
import difflib
import re

from . import listing
from .importer import TAIL, fold, key, loose

SEP = r"[\s,.:;|/–—-]*"
CODE = re.compile(rf"\b(?:s|seasons?|series)\s*(\d{{1,2}}){SEP}(?:ep?|eps|episodes?)\.?\s*#?(\d{{1,3}})\b|\b(\d{{1,2}})[x×](\d{{1,3}})\b", re.I)
TURNED = re.compile(r"\b(?:ep?|episode)\.?\s*#?(\d{1,3})\s*(?:,|of|from|in|\(|-|–|—)?\s*(?:s|season|series)\s*(\d{1,2})\b", re.I)
ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "one": "1", "two": "2", "three": "3", "four": "4"}
PART = re.compile(r"^(.+?)\s(?:part\s)?(\d|i{1,3}|iv|v|one|two|three|four)$")
NEAR = 4      # lines between a title and its number
LONGEST = 16  # words in a line that can be more than a mention in a text


def name(title):
    """(what a title is looked up by, the same without the number of its part)"""
    text = loose(title)
    m = PART.match(text)
    if not m:
        return text.replace(" ", ""), ""
    base = m[1].replace(" ", "")
    if " part " in f" {text} " or re.search(r"[(\[]\s*(?:part\s*)?\w+\s*[)\]]\s*$", title, re.I) or m[2] not in ROMAN.values():
        return base + ROMAN.get(m[2], m[2]), base
    return text.replace(" ", ""), ""


class Series:
    """owned: [{key, season, number, title}] from Plex. guide: [season, number, title, ...] of all episodes, if known."""
    def __init__(self, owned, guide=()):
        self.at, self.titles, self.parts, self.label = {}, {}, {}, {}
        for e in owned:
            if e["number"] is None:  # Plex has some extras without a number
                continue
            self.at.setdefault((e["season"], e["number"]), e)
            self._learn(e["title"], (e["season"], e["number"]))
        for season, number, title, *_ in guide:
            # The guide can count differently, so what Plex calls an episode goes first.
            if name(title)[0] not in self.titles and self._fits(title, (season, number)):
                self._learn(title, (season, number))

    def _fits(self, title, spot):
        mine = self.at.get(spot)
        return mine is None or not mine["title"] or re.fullmatch(r"episode \d+", mine["title"], re.I) or alike(mine["title"], title)

    def _learn(self, title, spot):
        if re.fullmatch(r"(?:episode \d+)?", self.label.get(spot, ""), re.I):
            self.label[spot] = title or self.label.get(spot, "")
        full, base = name(title)
        if not full or re.fullmatch(r"episode\d+", full):
            return
        self.titles.setdefault(full, []).append(spot)
        if base:
            self.parts.setdefault(base, []).append(spot)

    def find(self, title):
        """The episodes with this title: ([[episodes that belong together], ...]), more than one if it's not clear which."""
        full, base = name(title)
        if not full:
            return []
        if full in self.titles:
            return [[s] for s in self.titles[full]]
        if full in self.parts:
            return [sorted(self.parts[full])]
        # Each piece is shorter than the title, so this ends. "Paramount+" and "Q&A" are one piece.
        pieces = [b for b in re.split(r"\s*/\s*|\s+(?:&|and|\+)\s+", title) if b.strip()]
        bits = [self.find(b) for b in pieces] if 1 < len(pieces) <= 4 else []
        if len(bits) > 1 and all(len(b) == 1 for b in bits):
            return [[s for b in bits for s in b[0]]]
        return []

    def nearly(self, title):
        full = name(title)[0]
        close = difflib.get_close_matches(full, self.titles, 3, 0.82) if len(full) > 4 else []
        return [[s] for c in close for s in self.titles[c]]

    def coded(self, code):
        """The episodes a season and episode number can stand for."""
        return [code]


class Several(Series):
    """Some series together: {key: Series}. Its episodes are (key, season, number)."""
    def __init__(self, series):
        self.each = series
        self.at = {(k, *spot): e for k, s in series.items() for spot, e in s.at.items()}
        self.label = {(k, *spot): t for k, s in series.items() for spot, t in s.label.items()}
        self.titles = {}
        for k, s in series.items():
            for title, spots in s.titles.items():
                self.titles.setdefault(title, []).extend((k, *spot) for spot in spots)

    def find(self, title):
        return [[(k, *spot) for spot in pick] for k, s in self.each.items() for pick in s.find(title)]

    def coded(self, code):
        return [(k, *code) for k in self.each if (k, *code) in self.label]


def alike(a, b):
    a, b = name(a)[0], name(b)[0]
    return a == b or min(len(a), len(b)) > 3 and (a in b or b in a) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def _code(text):
    m = CODE.search(text)
    if m:
        return (int(m[1] or m[3]), int(m[2] or m[4])), m
    m = TURNED.search(text)
    return ((int(m[2]), int(m[1])), m) if m else (None, None)


def _readings(text, show):
    """What the title in a line could be, best first."""
    code, m = _code(text)
    rest = (text[:m.start()] + " \t " + text[m.end():]) if m else text
    quoted = [q for q in listing.QUOTED.findall(text)]
    out = [listing._tidy(q) for q in quoted]
    for t in [p for p in rest.split("\t") if p.strip()] + [rest.replace("\t", " ")]:
        t = listing._tidy(re.sub(r"[\s(\[:|,–—-]+$|^[\s)\]:|,–—-]+", "", re.sub(r"\(\s*\)|\[\s*\]", " ", t)))
        out += [t, *(p for _, p in listing._parts(t))]
        dated = listing._dated(t)
        out += [listing._tidy(d[0]) for d in dated]
    # "Doctor Who: Blink" and "Blink - Doctor Who"
    return [t for t in dict.fromkeys(out) if t and key(t) not in show]


def _guess(options):
    return next((t for t in options if re.search(r"[^\W\d_]", t)), "")


def _ranks(lines):
    """{line: (rank, text after it)} for the way of counting that runs on through the list."""
    best = {}
    for n, pattern in enumerate(listing.RANKED):
        found = {i: m for i, text in lines.items() if (m := pattern.match(text))}
        if (listing._sequence([int(m[1]) for m in found.values()]) or n == 0 and len(found) >= 2) and len(found) > len(best):
            best = {i: (int(m[1]), m[2]) for i, m in found.items()}
    alone = {i: int(m[1]) for i, text in lines.items() if (m := listing.ALONE.match(text))}
    if listing._sequence(list(alone.values())) and len(alone) > len(best):
        best = {i: (n, "") for i, n in alone.items()}
    return best


def _lines(text):
    lines = {}
    for i, line in enumerate(text.replace("\r", "").replace("\xa0", " ").replace("\u200b", "").split("\n")):
        line = re.sub(r"^#{1,6}\s+|\*\*|__", "", listing.MARKDOWN.sub(r"\1", line)).strip()
        if line:
            lines[i] = listing.BULLET.sub("", line)
    return lines


def _is(pick, code):
    return any(spot[-2:] == code for spot in pick)


def _near(pick, code):
    """Whether a site only counts a little differently, for example because of a pilot that was never shown."""
    return any(s[-2] == code[0] and abs(s[-1] - code[1]) <= 2 for s in pick)


def read(text, series, titles=(), names=None, others=None):
    """Returns (rows, lines left out). titles are the names of the series itself.

    For Several series, names finds the names of those in a line, and others those of the rest of the library.

    A row is {title, rank, line, status, picks: [[(season, number), ...], ...]}, with status owned, check or missing."""
    show = {k for t in titles for k in (key(t), key(TAIL.sub("", t)))}
    lines = _lines(text)
    ranks, rows, now, heads = _ranks(lines), [], None, []

    def add(i, **more):
        row = {"title": "", "rank": None, "line": i, "code": None, "found": [], "guess": "", "named": set(), "other": False, **more}
        rows.append(row)
        return row
    order = {i: n for n, i in enumerate(lines)}
    used = set()
    for i, line in lines.items():
        rank, body = ranks.get(i, (None, line))
        if rank is not None:
            now = add(i, rank=rank)
            used.add(i)
            if not body:
                continue
        words = len(body.split())
        code, _ = _code(body)
        if words > LONGEST and rank is None:
            continue
        options = _readings(body, show) if words <= LONGEST else [listing._tidy(q) for q in listing.QUOTED.findall(body)] + _readings(" ".join(body.split()[:LONGEST]), show)
        named = names.mentions(body)[:3] if names and words <= LONGEST + 6 else []
        for _, rest in named:
            options += [t for t in _readings(rest, show) if t not in options]
        title, found = next(((t, f) for t in options if (f := series.find(t))), ("", []))
        named = {s["key"] for group, rest in named for s in group if not found or key(title) in key(rest)}
        if code and len(found) > 1 and any(_is(f, code) for f in found):  # two episodes with the same title
            found = [f for f in found if _is(f, code)]
        if not found and not code:
            if named:
                heads.append((order[i], named))
                if now and now["rank"] is not None and not now["named"] and order[i] - order[now["line"]] <= NEAR:
                    now["named"] = named
                if len(body.split()) <= 6:
                    used.add(i)
                    if not [t for t in options if key(TAIL.sub("", t)) not in show]:
                        continue
            if now and now["rank"] is not None and not now["title"] and not now["found"] and order[i] - order[now["line"]] <= 2 and listing.Text._kind({"text": body, "body": body, "often": False}) not in ("fact", "label", "prose", "year"):
                now["guess"] = now["guess"] or _guess(options)
            continue
        close = now is not None and order[i] - order[now["line"]] <= NEAR
        joins = close and rank is None and not (found and now["found"]) and not (code and now["code"])
        if joins and code and now["found"] and not found and not any(_is(f, code) for f in now["found"]) and options and now["rank"] is None \
                and any(series.at.get(s) and alike(series.label.get(s, ""), options[0]) for s in series.coded(code)):
            joins = False  # a line about the next one
        if joins:
            now["line"] = now["line"] if now["rank"] is not None else i
        elif rank is None:
            if ranks:
                continue  # a mention in the text around the ranked ones
            now = add(i)
        used.add(i)
        now["code"] = now["code"] or code
        now["named"] = now["named"] or named
        if others and not named and not now["named"]:
            now["other"] = now["other"] or any(key(title) in key(rest) if found else _code(rest)[0] == code for _, rest in others.mentions(body)[:3])
        if found:
            now["found"], now["title"] = found, title
        elif not now["found"]:
            now["guess"] = now["guess"] or _guess(options)
    if names:
        _under(rows, heads, order)
    out, seen = [], {}
    for r in rows:
        r = _settle_among(r, series) if names else _settle(r, series)
        if r is None:
            continue
        mark = tuple(r["picks"][0]) if r["status"] != "check" and r["picks"] else (fold(r["title"]), r["line"])
        if mark in seen:  # the short list above the long one, or a title that comes back in the text
            seen[mark]["rank"] = seen[mark]["rank"] or r["rank"]
            continue
        seen[mark] = r
        out.append(r)
    return out, [{"line": i, "text": t[:300]} for i, t in lines.items() if i not in used]


def _settle(r, series):
    """Weigh the title and the number of one row."""
    code, found, title = r["code"], r["found"], r["title"] or r["guess"]
    base = {"rank": r["rank"], "line": r["line"], "by": "title" if found else "number" if code else ""}
    if found:
        if code and not any(code in f for f in found):
            # The site counts differently, or it's another episode. The title says more than the number.
            mine = code in series.at and not series._fits(title, code) and not (len(found) == 1 and _near(found[0], code))
            picks, sure = found, len(found) == 1 and not mine
            if mine:
                picks = [*found, [code]]
        else:
            picks, sure = found, len(found) == 1
    elif code:
        picks = [[code]]
        # A line can hold more than a title, so only a clearly other title raises a question.
        sure = not r["guess"] or code not in series.label or alike(series.label[code], r["guess"])
        title = title if not sure or code not in series.label else series.label[code]
    else:
        if not title:
            return None
        picks, sure = series.nearly(title), False
    have = [p for p in picks if any(s in series.at for s in p)]
    if not have:
        return {**base, "title": title or series.label.get(picks[0][0], "") if picks else title, "status": "missing", "picks": picks if sure else []}
    return {**base, "title": title, "status": "owned" if sure or len(have) == 1 == len(picks) and found else "check", "picks": have}


def _under(rows, heads, order):
    """Give each row the show whose name stands on a line of its own above it, or below it. The list does it one way."""
    if not heads or not rows or rows[0]["rank"] is not None:
        return
    ways = []
    for step in (-1, 1):
        near = [next((names for at, names in heads[::step] if (at - order[r["line"]]) * step > 0), set()) for r in rows]
        sure = [(r, n) for r, n in zip(rows, near) if len(r["found"]) == 1 and n]
        ways.append((sum(1 if r["found"][0][0][0] in n else -1 for r, n in sure), near))
    first = 0 if heads[0][0] < order[rows[0]["line"]] else 1
    near = max((ways[first], ways[1 - first]), key=lambda w: w[0])
    for r, names in zip(rows, near[1]):
        if not r["named"] and near[0] >= 0:
            r["near"] = names


def _settle_among(r, series):
    """The same as _settle, when the episode can be of one of Several series."""
    code, title = r["code"], r["title"] or r["guess"]
    named, near = r["named"], r.get("near", set())
    mine = lambda picks, keys: [p for p in picks if p[0][0] in keys]  # noqa: E731
    base = {"rank": r["rank"], "line": r["line"], "by": "title" if r["found"] else "number" if code else ""}
    if r["found"]:
        picks = r["found"]
        picks = [p for p in picks if _is(p, code)] or picks
        picks = mine(picks, named) or (picks if named else mine(picks, near)) or picks
        # The line names another show than the only one that has this title.
        sure = len(picks) == 1 and not r["other"] and (not named or picks[0][0][0] in named)
        if sure and code and not _is(picks[0], code):
            spot = (picks[0][0][0], *code)
            if spot in series.at and not series._fits(title, spot) and not _near(picks[0], code):
                picks, sure = [*picks, [spot]], False
    elif code:
        picks = [[s] for s in series.coded(code)]
        picks = mine(picks, named) if named else mine(picks, near) or picks
        sure = len(picks) == 1 and bool(named or near)
        if r["guess"]:
            fit = [p for p in picks if alike(series.label[p[0]], r["guess"])]
            # A number alone says nothing if the title is of none of these shows.
            picks, sure = fit or (picks if named else []), len(fit) == 1
        if sure:
            title = series.label[picks[0][0]] or title
    else:
        if not title:
            return None
        picks, sure = series.nearly(title), False
        picks = mine(picks, named) if named else picks
    have = [p for p in picks if any(s in series.at for s in p)]
    if not have:
        return {**base, "title": title or (series.label[picks[0][0]] if picks else ""), "status": "missing", "picks": picks if sure else []}
    return {**base, "title": title, "status": "owned" if sure else "check", "picks": have}


def named(shows, *texts):
    """The shows a page is about, going by its name, address and first lines. Shows that share a name all count."""
    heads = [f" {fold(re.sub(r'[-_/.+]', ' ', t))} " for t in texts if t]
    best, out = 0, []
    for s in shows:
        title = fold(TAIL.sub("", s["title"]))
        spots = [n for n, head in enumerate(heads) if f" {title} " in head] if title else []
        if spots:
            score = len(title) + (1000 if spots[0] < 2 else 0)
            if score > best:
                best, out = score, []
            if score == best:
                out.append(s)
    return out


# --- lists that mix several shows ----------------------------------------------

TOKEN = re.compile(r"[^\W_]+(?:['’`][^\W_]+)*|&")
LINK = re.compile(r"(?:^|[\s(,–—-])(?:from|of|in|on)\s*$", re.I)
QUALITY = {"owned": 3, "check": 2, "missing": 1}


DIGITS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine".split())}


def called(shows, library=None):
    """{key: names}: what lists call these shows. That's often only what stands after the colon, or its first letters.

    With library, this goes for shows that share the part before the colon with another one there. Without, for all."""
    parts = lambda s: re.split(r":\s+|\s+[–—-]\s+", TAIL.sub("", s["title"] or ""), maxsplit=1)  # noqa: E731
    family = {}
    for s in library if library is not None else shows:
        family.setdefault(key(parts(s)[0]), set()).add(s["key"])
    out = {}
    for s in shows:
        names = [t for t in (TAIL.sub("", s["title"] or ""), TAIL.sub("", s["original"] or "")) if t]
        base, *rest = parts(s)
        others = family.get(key(base), set()) - {s["key"]}
        if not rest and others:  # the first of a family of shows
            rest = ["The Original Series"]
            names.append(f"{base}: {rest[0]}")
        elif library is not None and not others:
            rest = []
        for r in rest:
            words = TOKEN.findall(r)
            names += [r, *(["".join(DIGITS.get(w.lower(), w[0]) for w in words).upper()] if len(words) > 2 else [])]
        out[s["key"]] = list(dict.fromkeys(names))
    return out


class Shows:
    """Finds the names of shows in a line of text."""
    def __init__(self, shows, library=None):
        self.by, names = {}, called(shows, library)
        for s in shows:
            for title in names[s["key"]]:
                words = tuple(fold(t) for t in TOKEN.findall(title))
                for w in {words, words[1:] if words[:1] == ("the",) else words} - {()}:
                    same = self.by.setdefault(w[0], {}).setdefault(w, [])
                    if s not in same:
                        same.append(s)

    def mentions(self, line):
        """[(shows with that name, the line without it)], the clearest first."""
        tokens = [(m.start(), m.end(), m[0]) for m in TOKEN.finditer(line)]
        words, out, at = [fold(t) for _, _, t in tokens], [], 0
        while at < len(tokens):
            best = None
            for name_, shows in self.by.get(words[at], {}).items():
                last = at + len(name_) - 1
                if last < len(tokens) and tuple(words[at:last]) == name_[:-1] and (best is None or len(name_) > len(best[0])):
                    if words[last] == name_[-1]:
                        best = name_, shows, tokens[last][1]
                    elif re.search(r"['’`]s$", tokens[last][2]) and fold(tokens[last][2][:-2]) == name_[-1]:
                        best = name_, shows, tokens[last][1]
            # "Philip's" is found under "philip" too
            if best is None and re.search(r"['’`]s$", tokens[at][2]):
                one = (fold(tokens[at][2][:-2]),)
                shows = self.by.get(one[0], {}).get(one)
                best = shows and (one, shows, tokens[at][1])
            if not best:
                at += 1
                continue
            name_, shows, end = best
            before, after = line[:tokens[at][0]], line[end:]
            alone = (not before.strip() or before.rstrip()[-1] in "\"“”«»‘’'([:–—|,·•∙/\t-" or LINK.search(before)) and \
                    (not after.strip() or after.strip()[0] in "\"“”«»‘’')]([:–—|,·•∙/\t-" or line[:end].endswith(("'s", "’s")) or CODE.match(after.strip()))
            if len(name_) > 1 or alone and not tokens[at][2][0].islower():
                year = re.match(rf"\s*[(\[]({listing.YEAR})[^)\]]{{0,8}}[)\]]", after)
                fit = [s for s in shows if year and s["year"] and abs(s["year"] - int(year[1])) <= 1]
                rest = LINK.sub(" ", before).rstrip(" ([,:") + "\t" + (after[year.end():] if fit else after)
                out.append((bool(alone), len(name_), fit or shows, rest))
            at += len(name_)
        return [x[2:] for x in sorted(out, key=lambda x: (not x[0], -x[1]))]


def _unit(lines, shows, load):
    """The best reading of a few lines that are about one episode: (row, show, other shows it could be), or None."""
    options = []
    for n, line in enumerate(lines):
        for group, rest in shows.mentions(line)[:3] if len(line.split()) <= LONGEST + 6 else []:
            for show in group[:4]:
                text = "\n".join([*lines[:n], rest, *lines[n + 1:]])
                rows = read(text, load(show))[0]
                rows = [r for r in rows if r["picks"]] or rows
                if rows:
                    r = max(rows[:2], key=lambda r: QUALITY[r["status"]])
                    options.append(((QUALITY[r["status"]], bool(r["picks"]), r["by"] == "title", -n), r, show))
        if options and max(o[0] for o in options)[0] == 3:
            break
    if not options:
        return None
    top = max(o[0] for o in options)
    best = [o for o in options if o[0] == top]
    return best[0][1], best[0][2], [(r, s) for _, r, s in best[1:] if s["key"] != best[0][2]["key"]]


def mixed(text, shows, load):
    """Like read, for a list of episodes of different shows. load gives the Series of a show.

    Each pick holds (show, season, number)."""
    lines, finder = _lines(text), Shows(shows, shows)
    ranks, order = _ranks(lines), list(lines)
    short = lambda i: len(lines[i].split()) <= LONGEST  # noqa: E731
    kinds = ("fact", "label", "year")
    if ranks:
        units = []
        for n, i in enumerate(order):
            if i in ranks:
                block = [ranks[i][1]] if ranks[i][1] else []
                for k in order[n + 1:n + 1 + NEAR]:
                    if k in ranks:
                        break
                    if short(k):
                        block.append(lines[k])
                units.append((i, ranks[i][0], block))
        found = [(i, rank, block, _unit(block, finder, load)) for i, rank, block in units]
    else:
        # The name of the show can stand above the episode, below it, or in the same line. The list does it one way.
        marks = [n for n, i in enumerate(order) if short(i) and finder.mentions(lines[i])]
        ways = []
        for before, after in ((0, 0), (0, 2), (1, 1), (2, 0)):
            way = []
            for m, n in enumerate(marks):
                low = max(n - before, marks[m - 1] + 1 if m else 0)
                high = min(n + after, marks[m + 1] - 1 if m + 1 < len(marks) else len(order) - 1)
                block = [lines[order[k]] for k in range(low, high + 1) if short(order[k])]
                hit = _unit(block, finder, load)
                if hit and hit[0]["picks"]:
                    way.append((order[n], None, block, hit))
            ways.append((sum(QUALITY[h[0]["status"]] for *_, h in way), -before - after, way))
        found = max(ways, key=lambda w: w[:2])[2] if ways else []
        have = {i for i, *_ in found}
        # An episode of a show that isn't in the library.
        found += [(i, None, [lines[i]], None) for i in order if i not in have and short(i) and _code(lines[i])[0]
                  and not any(lines[i] in block for _, _, block, _ in found)]
        found.sort(key=lambda f: f[0])
    out, seen, used = [], set(), set(ranks)
    for i, rank, block, hit in found:
        row = {"title": "", "rank": rank, "line": i, "status": "missing", "picks": []}
        used.add(i)
        if hit and hit[0]["picks"]:
            r, show, others = hit
            row.update(title=r["title"], status=r["status"], picks=[[(show["key"], *p) for p in pick] for pick in r["picks"]])
            if others and r["status"] != "missing":
                row["status"] = "check"
                row["picks"] += [[(s["key"], *p) for p in pick] for x, s in others for pick in x["picks"]]
        else:
            lead = [b for b in block if listing.Text._kind({"text": b, "body": b, "often": False}) not in kinds]
            row["title"] = listing._tidy((lead or block or [""])[0])
        if not row["title"] and not row["picks"]:
            continue
        mark = tuple(row["picks"][0]) if row["picks"] and row["status"] != "check" else (fold(row["title"]), i)
        if mark not in seen:
            seen.add(mark)
            out.append(row)
    taken = {b for _, _, block, hit in found if hit for b in block}
    return out, [{"line": i, "text": t[:300]} for i, t in lines.items() if i not in used and t not in taken]
