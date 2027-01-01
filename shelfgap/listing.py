"""Find the titles in pasted text, also when a web page left scores, plots and names of actors around them.

A list repeats itself: every title sits in the same kind of place, such as after a rank or above a year. So this
looks for the places that could hold the titles and keeps the kind that agrees best with the library. Titles you
don't own come along, because they sit in the same kind of place. Everything else is left out, and shown apart.
"""
import re
from collections import Counter

from .importer import IMDB_ID, SHOW_WORDS, YEAR, _entry, key, names
from .importer import years as item_years

RANK = r"(?:#|no\.? ?|nr\.? ?)?(\d{1,4})"
# How a rank can be written in front of a title. The first is a list on its own; the others only count in a sequence.
RANKED = [re.compile(rf"^{RANK}\s*[.)]\s+(\S.*)$", re.I), re.compile(r"^(?:#|no\.? ?|nr\.? ?)(\d{1,4})[\s:.)–—-]+(\S.*)$", re.I),
          re.compile(r"^(\d{1,4})\s*(?:[:–—|-]|\t)\s*(\S.*)$"), re.compile(r"^(\d{1,4})[.)](\S.*)$"), re.compile(r"^(\d{1,4})\s+(\S.*)$")]
ALONE = re.compile(rf"^(?:=\s*|t-)?{RANK}\s*[.):]?(?:\s*=|\s*[(\[]?\s*tied?\s*[)\]]?|\s*\(t\))?\s*[.):]?$", re.I)  # also "3 (tie)", "=3" and "T-3"
BULLET = re.compile(r"^(?:[-*•·▪●–—>]|\[[ x]?\])\s+")
MARKDOWN = re.compile(r"!?\[([^\]]*)\]\((\S*?)\)")
BRACKET = re.compile(rf"\s*[(\[]([^()\[\]]*?)\b({YEAR})\b([^()\[\]]*)[)\]]")
END = re.compile(rf"\s*[,|\t·•:–—-]\s*({YEAR})\s*$")
START = re.compile(rf"^({YEAR})\s*[|\t·•–—-]\s*((?=.*[^\W\d]).*)$")
# A year with other facts after it. Copied from IMDb's page it can run into the running time: "19942h 22mR".
YEARLY = re.compile(rf"^[(\[]?({YEAR})(?=$|[^\w'’]|\d{{1,2}}h|\d{{1,3}}m)")
LABEL = re.compile(r"^(?:director|directed|dir\.|(?:stars?|starring)(?=\s*(?::|$))|cast|genres?|runtime|running time|length|duration|year|released?|release date|rating|rated|score|imdb|metascore|tomatometer|"
                   r"popcornmeter|audience|critics?|votes?|written|writers?|screenplay|producers?|produced|country|language|studio|distributor|network|synopsis|plot|summary|description|where to|watch|"
                   r"stream|available|box office|budget|gross|awards?|why|review|creators?|created by|seasons?|episodes?|certificate|photo|image|credit|advertisement|read more|see more|more info)\b[^:]{0,24}(?::|$)", re.I)
RELEASE = re.compile(r"^(?:year|released?|release date|first aired)\b", re.I)
BY = re.compile(r"^(?:directed|written|created|produced|reviewed|photo|words) by\b|^(?:dir\.|starring|stars) ", re.I)
FACT = re.compile(r"^(?:\W+|(?=\D*\d)[★☆⭐✩\s\d.,:/%+()|·•kmb-]+|\D{0,3}\d+\s*(?:h|hr|hrs|hours?|m|min|mins|minutes|eps?|episodes?|seasons?|votes?|reviews?|ratings?)\b.*|"
                  r"[a-z]{0,14}\s*\d{1,3}(?:[.,]\d)?\s?%.*|\d(?:\.\d)?\s*/\s*(?:5|10)\b.*|G|PG|PG-13|R|NC-17|TV-(?:Y7?|G|PG|14|MA)|not rated|unrated|approved|passed|U|12A?|15|18)$", re.I)
SPLITS = [("\t", r"\t+"), ("|", r"\s*\|\s*"), ("·", r"\s+[·•]\s+"), ("–", r"\s+[–—-]\s+|\s*—\s*"), (",", r",\s+"), ("by", r",?\s+(?:directed by|dir\.|by)\s+"), ("(", r"\s*[(\[]"), ("/", r"\s+/\s+"), (":", r":\s+")]
QUOTED = re.compile(r"[“\"«‘]([^”\"»’]{1,90})[”\"»’]")
BARE = re.compile(rf"^(\S.*?[^\W\d].*?)\s+({YEAR})$")
USUAL = {"before \t", "before |", "before ·", "before –", "before ,", "before by", "after :"}  # how most sites write it
WORDS = 14  # longer than this is a sentence, not a title


HEADING = re.compile(r"\b(?:best|top|greatest|essential|favou?rites?|must[- ](?:see|watch)|ranked|of all time|movies|films|shows|series)\b", re.I)


def heading(left, first):
    """What the page calls its list: the first line above the titles that sounds like one."""
    lines = [x["text"] for x in left if x["line"] < first and 2 <= len(x["text"].split()) <= WORDS and HEADING.search(x["text"])]
    return next((t for t in lines if re.search(r"\d", t)), lines[0] if lines else "")


class Library:
    def __init__(self, items):
        self.years = {}
        for i in items:
            for name in names(i["title"], i["original"]):
                self.years.setdefault(name, set()).update(item_years(i) or {None})

    def knows(self, title, years=()):
        """2 if a title and one of the years agree, 1 if there is no year to go by, else 0."""
        mine = self.years.get(key(title))
        if not mine:
            return 0
        if not years or None in mine:
            return 1
        return 2 if any(abs(a - b) <= 1 for a in mine for b in years) else 0


def _years(text):
    first = YEARLY.match(text)
    return ([int(first[1])] if first else []) + [int(y) for y in re.findall(rf"(?<!\d){YEAR}(?!\d)", text)]


def _sequence(numbers):
    """Do these ranks count up or down, like a list, give or take a few?"""
    steps = [b - a for a, b in zip(numbers, numbers[1:])]
    return len(numbers) >= 3 and max(steps.count(1), steps.count(-1)) >= 0.8 * len(steps)


def _count(numbers):
    """Which of these numbers count up or down one by one, by place, for when a title between them is a number too."""
    best = []
    for way in (1, -1):
        chains = {}
        for i, n in enumerate(numbers):
            chain = chains.get(n - way, []) + [i]
            if len(chain) >= len(chains.get(n, [])):
                chains[n] = chain
        best = max([best, *chains.values()], key=len)
    return best if len(best) >= max(3, len(numbers) / 2) else []


def _tidy(title):
    title = re.sub(r"\*\*|__", "", title).strip(" ,|\t-–—·•*")
    if len(title) > 2 and title[0] + title[-1] in ("“”", '""', "«»", "‘’", "''"):
        title = title[1:-1]
    return title.strip(" ,")


def _dated(body):
    """[(title, year)] ways to read a year in a line, best first."""
    out = []
    cells = re.split(r"\t+|\s*\|\s*", body)
    if len(cells) > 2 and any(re.fullmatch(YEAR, c.strip()) for c in cells[1:]):
        n = next(n for n, c in enumerate(cells) if n and re.fullmatch(YEAR, c.strip()))
        out.append(("\t".join(c for k, c in enumerate(cells) if k != n), int(cells[n])))
    for m in BRACKET.finditer(body):
        if body[:m.start()].strip():
            out.append((body[:m.start()], int(m[2])))
            break
    m = END.search(body)
    if m and body[:m.start()].strip():
        out.append((body[:m.start()], int(m[1])))
    m = START.match(body)
    if m:
        out.append((m[2], int(m[1])))
    return out


def _parts(title):
    """[(rule, title)] shorter readings, for lines that carry a director or a remark as well."""
    out = []
    m = QUOTED.search(title)
    if m:
        out.append(("quoted", m[1]))
    for name, split in SPLITS:
        bits = re.split(split, title)
        if len(bits) > 1:
            if name != ":":  # "Alien: Covenant" is not "Alien"
                out += [("before " + name, title[:re.search(split, title).start()])]
                last = list(re.finditer(split, title))[-1]
                if len(bits) > 2:
                    out.append(("up to " + name, title[:last.start()]))
            if name in "–:|\t":
                out.append(("after " + name, bits[-1] if name in "|\t" else title[re.search(split, title).end():]))
    return [(rule, _tidy(t)) for rule, t in out if _tidy(t)]


class Text:
    def __init__(self, text, items):
        self.lib = items if isinstance(items, Library) else Library(items)
        self.rows = []  # one per line that isn't empty
        self.ranks, self.alone = {}, {}  # the rank that goes with a line, and the ranks with a line of their own
        self.twice = {}  # titles that stand above their rank and below it: {the lower line: the upper one}
        gap = True
        lines = text.split("\n")
        for line in [part for line in lines for part in self._inline(line, sum(map(bool, lines)))]:
            links = " ".join(m[2] for m in MARKDOWN.finditer(line))
            line = re.sub(r"^#{1,6}\s+", "", MARKDOWN.sub(r"\1", line)).strip()
            line = re.sub(r"^\*\*(.+?)\*\*", r"\1", line)
            if not line:
                gap = True
                continue
            self.rows.append({"text": line, "gap": gap, "links": links})
            gap = False
        often = Counter(r["text"].casefold() for r in self.rows)
        for r in self.rows:
            r["often"] = often[r["text"].casefold()] >= 3
            r["body"] = BULLET.sub("", r["text"])
            r["kind"] = self._kind(r)
        for n, r in enumerate(self.rows):
            near = _years(r["body"]) or [y for x in self.rows[n + 1:n + 4] if x["kind"] in ("year", "label") for y in _years(x["text"])[:1]]
            r["hit"] = 0 if r["often"] or r["kind"] in ("rank", "fact") else max(
                [self.lib.knows(r["body"], near), *(self.lib.knows(t, [y]) for t, y in _dated(r["body"]))])
            if r["kind"] == "label" and r["hit"] < 2:
                r["hit"] = 0
            if r["hit"] and r["kind"] in ("prose", "label"):
                r["kind"] = "short"

    def _inline(self, line, lines):
        """A line can hold a whole list: "1. Heat 2. Alien 3. Fargo", "Heat (1995), Alien (1979)" or "Heat, Alien, Fargo"."""
        parts = re.split(r"\s+(?=\d{1,4}[.)]\s)", line.strip())
        ranks = [re.match(r"\d+", p) for p in parts]
        if len(parts) >= 3 and all(ranks) and _sequence([int(m[0]) for m in ranks]):
            return parts
        years = list(re.finditer(rf"[(\[]{YEAR}[)\]]", line))
        if len(years) >= 3:
            out, at = [], 0
            for m in years:
                part, at = line[at:m.start()], m.end()
                words = part.split()
                known = next((" ".join(words[n:]) for n in range(len(words)) if self.lib.knows(" ".join(words[n:]), [int(m[0][1:5])]) == 2), None)
                out.append((known or re.sub(r"^(?:[\s,;.:)–—-]|and\b|or\b)+", "", part, flags=re.I)) + " " + m[0])
            return out
        parts = [p.strip() for p in line.split(";" if line.count(";") >= 3 else ",")]
        if lines <= 2 and len(parts) >= 4 and all(0 < len(p.split()) <= 8 for p in parts):
            return [re.sub(r"^and ", "", p) for p in parts]
        return [line]

    @staticmethod
    def _kind(r):
        text = r["body"]
        if ALONE.match(r["text"]) and not re.fullmatch(YEAR, text):
            return "rank"
        if YEARLY.match(text) and not START.match(text) and not re.match(rf"^{YEAR}\s*:\s*\S", text):
            return "year"
        if FACT.match(text):
            return "fact"
        # "Watch Tower (1999)" is a title, but "Release date (1999)" isn't.
        if (LABEL.match(text) or BY.match(text)) and (RELEASE.match(text) or not (BRACKET.search(text) and not text[BRACKET.search(text).end():].strip())):
            return "label"
        words = len(text.split())
        if words > WORDS and not (BRACKET.search(text) and len(text[:BRACKET.search(text).start()].split()) <= WORDS) or words >= 6 and re.search(r"[.!?…][”\"’)]?$", text) and not _dated(text):
            return "prose"
        return "often" if r["often"] else "short"

    # --- where the titles could be ------------------------------------------

    def places(self):
        """[(weight, {line: text after the rank})] for each kind of place, the clearest kinds first."""
        rows, out = self.rows, []
        for n, pattern in enumerate(RANKED):
            found = {i: m for i, r in enumerate(rows) if (m := pattern.match(r["text"]))}
            if _sequence([int(m[1]) for m in found.values()]) or n == 0 and len(found) >= 2 and len(found) >= len(rows) / 25:
                out.append((1.1, {i: m[2] for i, m in found.items()}))
                self.ranks = self.ranks or {i: int(m[1]) for i, m in found.items()}
        alone = [i for i, r in enumerate(rows[:-1]) if r["kind"] == "rank"]
        numbers = [int(ALONE.match(rows[i]["text"])[1]) for i in alone]
        if not _sequence(numbers):
            alone = [alone[n] for n in _count(numbers)]
            numbers = list(range(len(alone)))
        if _sequence(numbers):
            after, spot = self._usual(alone), None
            if after:
                self.twice = {k: u for k, u in after.values() if u is not None}
                after = {i: k for i, (k, _) in after.items()}
                spot = True
                number = {i: int(ALONE.match(rows[i]["text"])[1]) for i in after}
                self.ranks = {**{k: number[i] for i, k in after.items()}, **{k: number[i] for k, (_, i) in self.ties.items()}}
                self.twice.update({k: u for k, (u, _) in self.ties.items()})
            for i in [] if spot else alone:  # a poster's caption or a label can stand between the rank and the title
                if i in after.values():
                    continue  # a title that is a number, such as "300"
                near = range(i + 1, min(i + 4, len(rows)))
                near = near[:next((n for n, k in enumerate(near) if n and rows[k]["kind"] == "rank"), len(near))]
                fits = [k for k in near if rows[k]["kind"] in ("short", "often")]
                if near and rows[near[0]]["kind"] in ("rank", "fact", "year") and len(near) > 1 and rows[near[1]]["kind"] == "year":
                    fits = near[:1]
                if fits:
                    after[i] = max(fits, key=lambda k: (rows[k]["hit"], -k))
            self.ranks = self.ranks or {k: int(ALONE.match(rows[i]["text"])[1]) for i, k in after.items()}
            self.alone = {i: int(ALONE.match(rows[i]["text"])[1]) for i in alone if i not in after.values()}
            out.append((1.1, {k: rows[k]["body"] for k in after.values()}))
        short = [i for i, r in enumerate(rows) if r["kind"] == "short"]
        dated = [i for i in short if _dated(rows[i]["body"])]
        dates = {i for i, r in enumerate(rows) if r["kind"] == "year" or r["kind"] == "label" and RELEASE.match(r["text"]) and _years(r["text"])}
        above, below = [i for i in short if i + 1 in dates], [i for i in short if i - 1 in dates and i + 1 not in dates]
        # A title can be a number itself: "1917" with its year in the next line, or in the one before.
        number = [i for i, r in enumerate(rows) if re.fullmatch(r"\d{1,4}", r["body"]) and i not in above + below]
        above += [i for i in number if i + 1 in dates and not (i in dates and i - 1 in above)] if len(above) >= 3 else []
        below += [i for i in number if i - 1 in dates and i + 1 not in dates and not (i in dates and i + 1 in below)] if len(below) >= 3 else []
        for group in (dated, above, below if len(below) > len(above) else []):
            if len(group) >= 2:
                out.append((1.0, {i: rows[i]["body"] for i in group}))
        # Any other place that keeps coming back: what stands above it, below it, and whether an empty line does.
        kind = lambda i: rows[i]["kind"] if 0 <= i < len(rows) else "edge"  # noqa: E731
        sights = [lambda i: ("gap", rows[i]["gap"]), lambda i: ("above", kind(i - 1)), lambda i: ("below", kind(i + 1)),
                  lambda i: ("both", kind(i - 1), kind(i + 1)), lambda i: ("gap and below", rows[i]["gap"], kind(i + 1))]
        for sight in sights:
            groups = {}
            for i in short:
                groups.setdefault(sight(i), []).append(i)
            out += [(0.9, {i: rows[i]["body"] for i in g}) for g in groups.values() if len(g) >= 3]
        out.append((0.8, {i: rows[i]["body"] for i in short}))
        return out

    def _usual(self, alone):
        """{rank: (title, the same title above the rank)} if the page says every title twice, around its rank.

        Only a title does that. The name of a director or a button between them stands there once."""
        rows, found = self.rows, {}
        text = lambda k: rows[k]["body"].casefold()  # noqa: E731
        pairs = {}
        for i, last in zip(alone, [-1, *alone]):
            above = range(i - 1, max(i - 5, last, -1), -1)
            below = range(i + 1, min(i + 5, len(rows)))
            pairs[i] = [(k, u) for k in below for u in above if text(k) == text(u) and k not in alone and rows[k]["kind"] != "fact"]
        said = Counter(t for p in pairs.values() for t in {text(k) for k, _ in p})  # a button or a caption comes back at other ranks too
        for i, p in pairs.items():
            p = [x for x in p if said[text(x[0])] == 1]
            if p:
                found[i] = min(p, key=lambda x: x[0] - x[1])  # two films in a row by one director say that name twice as well
        if len(found) < max(3, 0.6 * len(alone)):
            return {}
        # Titles that share a place, such as "3 (tie)", are said twice as well, but only the first has the number.
        self.ties, far = {}, max(3, *(k - u - 1 for k, u in found.values()))
        for i, end in zip(alone, [*alone[1:], len(rows)]):
            if i not in found:
                continue
            stop = found[end][1] if end in found else end
            k = found[i][0] + 1
            while k < stop:
                low = next((n for n in range(k + 2, min(k + far + 1, stop)) if text(n) == text(k)), None) if rows[k]["kind"] not in ("rank", "fact") and len(text(k).split()) <= WORDS else None
                if low is None or text(k) == text(found[i][0]):
                    k += 1
                else:
                    self.ties[low] = (k, i)
                    k = low + 1
        usual = Counter(k - i for i, (k, _) in found.items()).most_common(1)[0][0]
        apart = Counter(rows[i + 1]["gap"] for i in found).most_common(1)[0][0]  # is there an empty line below the number?
        other = lambda i: i + usual < len(rows) and rows[i + 1]["gap"] == apart and rows[i + usual]["kind"] in ("short", "often")  # noqa: E731
        return {i: found.get(i) or (i + usual, None) for i in alone if i in found or other(i)}

    def messy(self):
        """Is there more here than titles? A plain list keeps every line."""
        noise = sum(r["kind"] in ("fact", "label", "prose", "often", "rank") for r in self.rows)
        years = sum(r["kind"] == "year" and not r["hit"] for r in self.rows)
        return noise >= max(2, len(self.rows) * 0.08) or years >= max(2, len(self.rows) * 0.3)

    def choose(self):
        places = self.places()
        if self.twice:
            return {k: self.rows[k]["body"] for k in self.ranks}
        ranked = [p for w, p in places if w >= 1 and p and not all(i in p and p[i] == self.rows[i]["body"] for i in p)]
        if not self.messy():
            rest = lambda p: len(self.rows) - len(p)  # noqa: E731
            best = min(ranked, key=rest, default={})
            # Ranks in an otherwise plain list: the lines without one are headings and the like.
            return best if best and rest(best) <= len(best) * 3 else {i: best.get(i, r["body"]) for i, r in enumerate(self.rows)}
        value = lambda i, body: max([self.rows[i]["hit"], self.lib.knows(body), *(self.lib.knows(t, [y]) for t, y in _dated(body))]) / 2  # noqa: E731
        everywhere = sum(r["hit"] for r in self.rows) / 2

        def score(option):
            weight, place = option
            hits = sum(value(i, b) for i, b in place.items())
            return weight * 2 * hits / (len(place) + max(everywhere, hits))
        clear = [p for w, p in places if w >= 1 and len(p) >= 2]
        best = max((p for p in places if p[1]), key=score, default=(1, {}))
        if everywhere < 3 and clear:  # too little of it is in the library to learn from
            return max(clear, key=len) if len(clear) > 1 and not ranked else clear[0]
        return dict(best[1])

    # --- reading the titles -------------------------------------------------

    def read(self):
        chosen = self.choose()
        if self.messy() and not self.twice:  # a line that is surely a title counts wherever it is, unless the page marks them all
            for i, r in enumerate(self.rows):
                if r["kind"] == "short" and r["hit"] == 2 and i not in chosen and not (i - 1 in chosen or i + 1 in chosen):
                    chosen[i] = r["body"]
        spots = sorted(chosen)
        if self.alone and spots and spots[0] < min(self.alone):  # each rank stands below its title
            self.ranks = {max(s for s in spots if s < i): n for i, n in self.alone.items()}
        first = next((i for i in spots if i and self.rows[i - 1]["kind"] == "year"), None)
        over = first == spots[0] if spots else False  # the year stands above the title
        # "Heat 1995" is only read as a title and a year if most lines look like that, or if the library agrees.
        self.bare = sum(bool(BARE.match(b)) for b in chosen.values()) >= 0.6 * len(chosen)
        found, wins, full, seen, blocks = [], Counter(), Counter(), Counter(), []
        for n, i in enumerate(spots):
            end = min(spots[n + 1] if n + 1 < len(spots) else len(self.rows), i + 14)
            block = [r for r in self.rows[i + 1:end]]
            if n + 1 == len(spots) and n >= 3:  # below the last title comes the rest of the page
                block = block[:max(1, *map(len, blocks))]
            if over:
                block = [self.rows[i - 1]] + (block[:-1] if n + 1 < len(spots) else block)
            blocks.append(block)
        # A year below only a few of the titles is part of the text there, or the date of the page.
        loose = lambda r: r["kind"] not in ("label", "prose") and _years(r["text"])  # noqa: E731
        if len(spots) >= 5 and sum(any(loose(r) for r in b) for b in blocks) < len(spots) / 3:
            blocks = [[r for r in b if not loose(r)] for b in blocks]
        for i, block in zip(spots, blocks):
            found.append(self._one(chosen[i], self.rows[i], block, wins, full, seen))
        out = []
        for i, f in zip(spots, found):
            if not f["sure"]:  # read it the way that worked for the titles in the library
                parts = _parts(f["title"])
                often = lambda rule: seen[rule] >= (0.7 if rule[-1] == ":" else 0.3) * len(spots)  # noqa: E731
                learned = [p for p in parts if wins[p[0]] >= 3 and wins[p[0]] > 2 * full[p[0]] and often(p[0])]
                if learned:
                    f["title"] = max(learned, key=lambda p: wins[p[0]])[1]
                elif sum(wins.values()) < 3:  # nothing to learn from, but a mark in nearly every line divides something
                    f["title"] = next((t for rule, t in parts if rule in USUAL and len(spots) >= 5 and seen[rule] >= 0.8 * len(spots)), f["title"])
            out.append({**_entry(_tidy(f["title"]), f["year"], f["imdb"], None, f["kind"]), "line": i, "rank": self.ranks.get(i)})
        used = {*spots, *self.twice.values()}
        return out, [{"line": i, "text": r["text"][:300]} for i, r in enumerate(self.rows) if i not in used]

    def _one(self, body, row, block, wins, full, seen):
        imdb = IMDB_ID.search(body + " " + row["links"])
        if imdb:
            body = re.sub(r"\S*" + imdb[0] + r"\S*", "", body)
        kind = "show" if SHOW_WORDS.search(body) or any(SHOW_WORDS.search(r["text"]) for r in block[:4] if r["kind"] != "prose") else None
        readings = _dated(body)
        bare = BARE.match(body)
        if bare and not readings and (self.bare or self.lib.knows(bare[1], [int(bare[2])]) == 2 and not self.lib.knows(body)):
            readings = [(bare[1], int(bare[2]))]
        facts = [y for r in block if r["kind"] == "year" for y in _years(r["text"])[:1]] or [y for r in block if r["kind"] == "label" and RELEASE.match(r["text"]) for y in _years(r["text"])[:1]]
        facts = facts or [y for r in block if r["kind"] in ("short", "fact") and len(r["text"]) < 60 for y in _years(r["text"])[:1]]
        said = {y for r in block for y in _years(r["text"])}
        plain = [(t, y) for t, y in readings] or [(body, None)]
        options = [("full", t, y) for t, y in [*plain, *([(body, None)] if readings else [])]]
        options += [(rule, t, y) for full, y in plain for rule, t in _parts(_tidy(full))]
        for rule in {rule for rule, _, _ in options}:
            seen[rule] += 1
        best = None
        for rule, title, year in options:
            years = [year] if year else facts or said
            level = self.lib.knows(title, years)
            if level == 0 and rule == "full" and not year and self.lib.knows(title):
                level = 0.5  # the right title, but of another year
            if level and (level == 2 or rule == "full") and (best is None or level > best[0]):
                best = level, rule, title, year
        if best is None and not readings and not facts:  # no year anywhere, so a shorter reading is a guess to weigh later
            for rule, title, _ in options[1:]:
                if self.lib.knows(title):
                    wins[rule] += 1
        if best:
            level, rule, title, year = best
            wins[rule] += rule != "full"
            if rule == "full":
                full.update({r for r, _, _ in options} - {"full"})
            if not year and level == 2:
                mine = self.lib.years[key(title)]
                year = next((y for y in [*facts, *sorted(said)] if y in mine), None) or (facts or [None])[0]
            return {"title": title, "year": year or (facts or [None])[0], "imdb": imdb and imdb[0], "kind": kind, "sure": True}
        title, year = plain[0]
        return {"title": title, "year": year or (facts or [None])[0], "imdb": imdb and imdb[0], "kind": kind, "sure": False}
