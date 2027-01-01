"""Find out if pasted text holds several lists, such as the pages of many people pasted one after another.

The clearest sign is a count that starts over: 1 to 10, and then 1 again. Without numbers, headings that are made the
same way tell it, such as "Anna's favorites" and "Ben's favorites". Each list gets the text around it and a name.
"""
import re
from collections import Counter

from . import listing

WHOSE = re.compile(r"^(?:.*?\bby\s+)?(\S.{0,80}?)(?:['’]s|(?<=s)['’])\s+(?=\S)(.*)$", re.I)
NUMBER = re.compile(r"\d+|\b(?:five|ten|twenty|fifty|hundred)\b", re.I)
CUT = re.compile(rf"\b(?:top|best)(\s+(?:{NUMBER.pattern}))?$", re.I)
DATE = re.compile(r"^\W*(?:[a-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2}\.? [a-z]{3,9}\.? \d{4}|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})$", re.I)


def join(lines):
    """A heading can be cut in two: "Anna Bell's Top" with "10" in the next line. Keeps the number of lines."""
    out = list(lines)
    alone = [(n, int(m[1])) for n, line in enumerate(out) if (m := listing.ALONE.match(line.strip()))]
    after = {a[0]: b[1] for a, b in zip(alone, alone[1:])}
    for n, number in alone:
        # The number of the first title comes next. A title such as "Over the Top" has the next number after it instead.
        cut = n and number >= 3 and after.get(n) in (1, number) and CUT.search(out[n - 1].strip())
        if cut:
            out[n - 1], out[n] = out[n - 1].rstrip() + ("" if cut[1] else f" {number}"), ""
    return out


def _runs(marks):
    """The counts in these (line, number) pairs, each as [first line, last line, how many]."""
    runs = []
    for line, n in marks:
        for run in reversed(runs[-4:]):
            step = n - run["last"]
            if run["way"] * step in (0, 1, 2, 3) if run["way"] else abs(step) == 1:
                run["way"] = run["way"] or step
                run.update(last=n, end=line, size=run["size"] + 1)
                break
        else:
            runs.append({"first": n, "last": n, "start": line, "end": line, "way": 0, "size": 1})
    good, at = [], -1
    for r in runs:
        if r["size"] >= 3 and (r["first"] if r["way"] > 0 else r["last"]) == 1 and r["start"] > at:
            good.append(r)
            at = r["end"]
    return good


def _halves(text):
    return next((parts for mark in (r":\s+|\s[–—-]\s", r"\s+(?:by|from|of)\s+(?=[A-Z])") if len(parts := re.split(mark, text, maxsplit=1)) == 2), [text])


def _shape(text):
    """How a heading is made, with its own part left out: ("", "top 10") for "Anna Bell's Top 10"."""
    m = WHOSE.match(text)
    if m and listing.HEADING.search(m[2]):
        return "whose", NUMBER.sub("#", m[2].casefold().strip(" .:"))[:12]
    for n, part in enumerate(_halves(text)):
        if listing.HEADING.search(part) and part != text:
            return n, NUMBER.sub("#", part.casefold())
    return None


def _own(text):
    """The part of a heading that differs from list to list."""
    m = WHOSE.match(text)
    if m and listing.HEADING.search(m[2]):
        return m[1].strip()
    parts = _halves(text)
    if len(parts) == 2:
        return parts[1 if listing.HEADING.search(parts[0]) else 0].strip()
    return text


def _heads(lines):
    """{line: text} of what could be the name of a list."""
    out = {}
    for n, line in enumerate(lines):
        text = re.sub(r"^#{1,6}\s+", "", listing.MARKDOWN.sub(r"\1", line)).strip().strip("*").strip()
        if 2 <= len(text.split()) <= listing.WORDS and listing.HEADING.search(text) and not re.search(r"[a-z]{2}[.!?]$", text) and not listing._dated(text) \
                and not listing.LABEL.match(text) and not listing.BY.match(text):
            out[n] = text
    return out


def _above(lines, run, marks):
    """How many lines above a number its title starts, if the title also stands below the number."""
    ups = {}
    for n in marks:
        below = [x.strip().casefold() for x in lines[n + 1:n + 5] if x.strip() and len(x.split()) <= listing.WORDS]
        up = next((k for k in range(1, 8) if n - k >= 0 and lines[n - k].strip() and lines[n - k].strip().casefold() in below), None)
        if up:
            ups.setdefault(lines[n - up].strip().casefold(), []).append(up)
    ups = [up[0] for up in ups.values() if len(up) == 1]  # a button comes back at other numbers too
    return max(ups) if len(ups) >= run["size"] / 2 else 0


def split(text):
    """[{name, title, start, end, text}] for each list, or nothing if it is all one list."""
    lines = join(text.split("\n"))
    ways = [[(n, int(m[1])) for n, line in enumerate(lines) if (m := listing.ALONE.match(line.strip())) and not re.fullmatch(listing.YEAR, line.strip())]]
    plain = [re.sub(r"^#{1,6}\s+", "", listing.BULLET.sub("", line.strip())) for line in lines]
    ways += [[(n, int(m[1])) for n, line in enumerate(plain) if (m := p.match(line))] for p in listing.RANKED]
    found = [(_runs(marks), marks) for marks in ways]
    runs, marks = max(found, key=lambda f: (sum(r["size"] for r in f[0]), len(f[0])))
    heads = _heads(lines)
    if len(runs) == 1:
        return []
    parts = _by_count(lines, runs, marks, heads) if runs else _by_heading(lines, heads)
    if len(parts) < 2:
        return []
    names = [_own(p["title"]) for p in parts]
    names = names if len(set(names)) > len(set(p["title"] for p in parts)) * 0.8 else [p["title"] for p in parts]
    for n, (p, name) in enumerate(zip(parts, names), 1):
        p["name"], p["title"] = name[:200] or f"List {n}", p["title"][:200] or f"List {n}"
        p["text"] = "\n".join("" if k == p["head"] else lines[k] for k in range(p["start"], p["end"]))
        del p["head"]
    return parts


def _by_count(lines, runs, marks, heads):
    # What stands around every list, such as the menu of the site, isn't the name of one.
    edges = [-1] + [r["end"] for r in runs]
    spaces = [{t.casefold() for n, t in heads.items() if a < n < r["start"]} for a, r in zip(edges, runs)]
    common = Counter(t for s in spaces for t in s)
    shapes = Counter(x for s in spaces for x in {_shape(t) for t in s} - {None})
    cuts, tops, titles = [], [], []
    for a, r in zip(edges, runs):
        up = _above(lines, r, [n for n, _ in marks if r["start"] <= n <= r["end"]])
        top = r["start"] - up
        mine = [n for n in heads if a < n < top and not (len(runs) > 1 and common[heads[n].casefold()] > max(1, len(runs) / 2))]
        same = [n for n in mine if shapes[_shape(heads[n])] >= max(2, len(runs) / 2)]
        head = (same or mine or [None])[-1]
        if head is None and up == 0:  # any short line right above the first title
            near = next((n for n in range(top - 1, max(a, top - 4), -1) if lines[n].strip()), None)
            if near is not None and a < near and len(lines[near].split()) <= 8 and not DATE.match(lines[near].strip()) and (near > a + 1 or a < 0) and (near == 0 or not lines[near - 1].strip()):
                head = near
        cuts.append(top if head is None else head)
        tops.append(head)
        titles.append("" if head is None else heads.get(head) or lines[head].strip(" #*:\t"))
    return [{"title": t, "head": tops[n], "start": 0 if n == 0 else cuts[n], "end": cuts[n + 1] if n + 1 < len(cuts) else len(lines)} for n, t in enumerate(titles)]


def _by_heading(lines, heads):
    """Lists without numbers, below headings that are made the same way."""
    shapes = Counter(_shape(t) for t in {t.casefold(): t for t in heads.values()}.values())
    shapes.pop(None, None)
    if not shapes or shapes.most_common(1)[0][1] < 2:
        return []
    shape = shapes.most_common(1)[0][0]
    spots = [n for n, t in heads.items() if _shape(t) == shape]
    out = []
    for n, end in zip(spots, [*spots[1:], len(lines)]):
        titles = [x for x in lines[n + 1:end] if x.strip() and len(x.split()) <= listing.WORDS and not DATE.match(x.strip())]
        if len(titles) >= 3:
            out.append({"title": heads[n], "head": n, "start": n, "end": end})
    return out if len(out) >= 2 and len(out) >= 0.6 * len(set(heads[n].casefold() for n in spots)) else []


def folder(text, parts):
    """A name for the folder: what stands at the top of every page, such as the name of the site."""
    lines = [x.strip() for x in text.split("\n")]
    often = Counter(lines)
    top = next((x for x in lines[:parts[0]["end"]] if x), "")
    return top[:60] if often[top] >= max(2, len(parts)) and len(top.split()) <= 6 and not re.fullmatch(r"[\W\d]+", top) else ""
