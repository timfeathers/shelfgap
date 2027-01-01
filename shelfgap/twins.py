"""Finds playlists and kept lists that you have twice, and says which copy to keep.

Two lists are copies if they have the same name and mostly the same titles. A name may also have words in front that
the other lacks, such as the folder in "Critics: Kate", or any words if the titles are exactly the same.
"""
from .importer import fold
from .saved import _mark


def _name(x):
    """What to go by: the name as the app gives it, with the same words in front for the same folder, or the title."""
    return x.get("name") or fold(x["title"]) or x["title"].strip().casefold()


def _tails(name):
    words = name.split()
    return [" ".join(words[n:]) for n in range(1, len(words))]


def alike(a, b):
    """At least half of the shorter one is on the other too, or both are empty."""
    a, b = set(a), set(b)
    return a == b or 2 * len(a & b) >= min(len(a), len(b)) > 0


def very_alike(a, b):
    a, b = set(a), set(b)
    return 2 * len(a & b) > max(len(a), len(b))


def maybe(lists):
    """Those whose name is the name, or the end of the name, of another one. Only these have to be read from Plex."""
    named, out = {}, {}
    for x in lists:
        named.setdefault(_name(x), []).append(x)
    for name, some in named.items():
        ends = [x for t in _tails(name) for x in named.get(t, [])]
        if len(some) > 1 or ends:
            out.update((x["key"], x) for x in some + ends)
    return list(out.values())


def _groups(lists, named=False):
    """The copies among the lists, the first being the one to keep. named: their names have to be the same too."""
    out = []
    for x in lists:
        home = next((g for g in out if (not named or _name(g[0]) == _name(x)) and alike(g[0]["items"], x["items"])), None)
        home.append(x) if home else out.append([x])
    return out


def _told(group, copies=True):
    mine, out = set(group[0]["items"]), []
    for n, x in enumerate(group):
        its = set(x["items"])
        out.append({**x, "copy": copies and n > 0, "more": len(its - mine), "less": len(mine - its)})
    return out


def _sorted(groups):
    return sorted(groups, key=lambda g: _name(g[0]))


def playlists(lists, folders=()):
    """Groups of playlists with one name: [{key, title, items, fixed, copy, more, less}]. The newest is kept, or one that refreshes by itself."""
    named = {}
    for x in lists:
        named.setdefault(_name(x), []).append(x)
    folders = {fold(f) for f in folders if f}
    for name in sorted(named, key=len, reverse=True):
        for tail in _tails(name):
            if tail not in named:
                continue
            front, here = name[:-len(tail)].strip(), named[name]
            if any(set(x["items"]) == set(y["items"]) or front in folders and alike(x["items"], y["items"]) for x in here for y in named[tail]):
                named[tail] += named.pop(name)
                break
    out = []
    for some in named.values():
        groups = _groups(sorted(some, key=lambda x: (x["fixed"], x["key"]), reverse=True))
        twice = [_told(g) for g in groups if len(g) > 1]
        out += twice or ([_told([g[0] for g in groups], copies=False)] if len(groups) > 1 else [])
    return _sorted(out)


def kept(charts):
    """Groups of kept lists that are the same list: the name and most titles are the same. Others that only share a name are left alone."""
    lists = [{"key": c["id"], "title": c["name"], "folder": c["folder"], "at": c["at"], "items": [_mark(r) for r in c["rows"]], "fixed": False}
             for c in sorted(charts, key=lambda c: (c["at"], c["id"]), reverse=True)]
    return _sorted(_told(g) for g in _groups(lists, named=True) if len(g) > 1)
