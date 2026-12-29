"""Where space could be won back. This only reports: Shelfgap never deletes a file."""
from collections import defaultdict

LOW = {"sd", "240", "360", "480", "576"}


def report(items, files):
    """Per title: its size, what extra versions take up, and what is in low quality. Plus movies that are in Plex twice."""
    paths = defaultdict(set)
    versions = defaultdict(lambda: defaultdict(lambda: [0, "", 0]))
    for f in files:
        # A version can be cut into several files, and those belong together.
        v = versions[f["item"]][(f["entry"], f["version"])]
        v[0] += f["size"]
        paths[f["item"]].add(f["path"])
        v[1] = f["resolution"] or ""
        v[2] += 1
    out, size = [], {}
    for i in items:
        found = versions.get(i["key"])
        if not found:
            continue
        entries = defaultdict(list)
        for (entry, _), (bytes_, resolution, _) in found.items():
            entries[entry].append((bytes_, resolution))
        size[i["key"]] = sum(b for copies in entries.values() for b, _ in copies)
        extra = {e: sorted(c, key=lambda v: -v[0]) for e, c in entries.items() if len(c) > 1}
        low = sum(all(r.lower() in LOW for _, r in copies) for copies in entries.values())
        out.append({"key": i["key"], "size": size[i["key"]], "entries": len(entries), "low": low, "extra": len(extra),
                    "spare": sum(b for c in extra.values() for b, _ in c[1:]),
                    "versions": next(iter(extra.values()), [])[:6] if i["type"] == "movie" else []})
    twins, seen = [], set()
    for field in ("tmdb", "imdb"):
        groups = defaultdict(list)
        for i in items:
            if i["type"] == "movie" and i[field] and i["key"] in size:
                groups[i[field]].append(i["key"])
        for keys in groups.values():
            if len(keys) > 1 and not seen & set(keys):
                seen |= set(keys)
                best, *others = sorted(keys, key=lambda k: -size[k])
                # Two libraries can show the same file. That is one copy, and removing it would lose the movie.
                others = [k for n, k in enumerate(others) if not any(paths[k] & paths[o] for o in [best, *others[:n]])]
                if others:
                    twins.append([best, *others])
    return {"titles": out, "twins": twins}
