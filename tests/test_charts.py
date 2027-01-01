import json
import re
import sqlite3
from pathlib import Path

import pytest

from shelfgap import charts, fronts, importer, listing, twins
from shelfgap.app import create_app
from shelfgap.importer import parse, read
from shelfgap.store import Store

H = {"X-Shelfgap": "1"}


def item(key, title, year, imdb=None, tmdb=None, rating=7.0, kind="movie"):
    return {"key": key, "type": kind, "title": title, "sort_title": title, "original": "", "year": year, "section": 1, "imdb": imdb, "tmdb": tmdb, "tvdb": None,
            "minutes": 90, "rating": rating, "added": 1, "genres": "[]", "watched": 0, "episodes": 0, "resolution": "1080"}


LIB = [item(1, "Amber Harbor", 1972, "tt0000001", "11"), item(2, "Silent Orchard", 1994, "tt0000002", "12", 8.5), item(3, "Paper Empire", 2011, "tt0000003", "13", 6.0)]


def chart(number, text, ranked=True, name="x"):
    return {"id": number, "name": name, "ranked": ranked, "rows": charts.clean([{**e, "got": None} for e in parse(text)])}


def table(rows):
    return {r["title"]: [p[:2] for p in sorted(r["places"])] for r in rows}


def test_the_same_movie_on_every_list():
    a = chart(1, "1. Silent Orchard (1994)\n2. Lost River (1950)\n3. Amber Harbor (1973)")
    b = chart(2, "Position,Const,Title,Year\n1,tt0000001,Amber Harbor,1972\n2,tt0000099,Lost River,1950\n3,tt0000098,Lost River,1999")
    c = chart(3, "Lost River\nThe Silent Orchard", ranked=False)
    a["rows"][2]["key"] = 1  # confirmed by hand, a year off
    got = charts.combine([a, b, c], LIB)
    # "Lost River" without a year could be either of two, so it stays apart.
    assert [(r["title"], r["year"], r["key"], [p[:2] for p in sorted(r["places"])]) for r in got if r["title"] != "Lost River"] == [
        ("Amber Harbor", 1972, 1, [[1, 3], [2, 1]]), ("Silent Orchard", 1994, 2, [[1, 1], [3, None]])]
    assert sorted((r["year"] or 0, r["imdb"] or "", len(r["places"])) for r in got if r["title"] == "Lost River") == [(0, "", 1), (1950, "tt0000099", 2), (1999, "tt0000098", 1)]
    c = chart(3, "Lost River", ranked=False)
    b["rows"].pop()
    assert table(charts.combine([a, b, c], LIB))["Lost River"] == [[1, 2], [2, 2], [3, None]]


def test_points():
    assert charts.points(1, 10) == charts.points(1, 1000) == 100
    assert charts.points(10, 10) == charts.points(10, 500) > 85
    assert 100 > charts.points(None, 10) == charts.points(None, 50) > charts.points(None, 100) > charts.points(None, 1000)
    assert charts.points(100, 100, "high") < charts.points(100, 100)
    ranked = sum(charts.points(n, 100) for n in range(1, 101))
    assert abs(ranked - 100 * charts.points(None, 100)) < 0.01  # without an order a list hands out just as much
    lists = [chart(n, "Amber Harbor (1972)\nPaper Empire (2011)") for n in (1, 2)] + [chart(3, "Silent Orchard (1994)")]
    assert [r["key"] for r in charts.combine(lists, LIB)] == [1, 3, 2]
    tie = [chart(1, "Paper Empire (2011)"), chart(2, "Silent Orchard (1994)")]
    assert [r["key"] for r in charts.combine(tie, LIB)] == [2, 3]  # the better rated one


def test_the_number_of_lists_goes_first():
    lists = [*(chart(n, f"1. Amber Harbor\n2. Filler {n} 0") for n in (1, 2)), *(chart(n, "\n".join([f"{k}. Filler {n} {k}" for k in range(1, 90)] + ["90. Paper Empire"])) for n in (3, 4, 5))]
    assert [(r["title"], len(r["places"])) for r in charts.combine(lists, LIB, "count")][:2] == [("Paper Empire", 3), ("Amber Harbor", 2)]
    assert charts.combine(lists, LIB)[0]["title"] == "Amber Harbor"


def test_countdowns_and_doubles():
    down = chart(1, "3. Paper Empire (2011)\n2. Amber Harbor (1972)\n1. Silent Orchard (1994)")
    assert table(charts.combine([down], LIB)) == {"Paper Empire": [[1, 3]], "Amber Harbor": [[1, 2]], "Silent Orchard": [[1, 1]]}
    twice = chart(1, "Paper Empire (2011)\nAmber Harbor (1972)\nPaper Empire (2012)")
    assert table(charts.combine([twice], LIB))["Paper Empire"] == [[1, 1]]


def test_ranks_in_messy_text():
    words = "Plot of a film that nobody quite remembers any more, sadly."
    films = ["Amber Harbor", "Silent Orchard", "Paper Empire", "Lost River", "Blue Door"]
    above = "\n".join(f"#{5 - n}\n{t}\n(19{70 + n})\n{words}" for n, t in enumerate(films))
    below = "\n".join(f"{t} (19{70 + n})\n#{5 - n}\n{words}" for n, t in enumerate(films))
    for text in (above, below):
        assert [(e["title"], e["rank"]) for e in read(text, LIB)[0]] == list(zip(films, (5, 4, 3, 2, 1)))


def test_links():
    assert charts.link("example.com/list") == "https://example.com/list" and charts.link("https://a.org/x?y=1") == "https://a.org/x?y=1"
    assert charts.link("javascript:alert(1)") == charts.link("nonsense") == charts.link(None) == ""


@pytest.fixture
def c(tmp_path):
    store = Store(str(tmp_path))
    store.replace_library([{"id": 1, "title": "Movies", "type": "movie"}], LIB)
    client = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()

    def call(method, url, data=None, code=200):
        r = client.open(url, method=method, json=data, headers=H)
        assert r.status_code == code, r.get_data(as_text=True)
        return r.get_json()
    call.store = store
    return call


def test_keeping_sources(c):
    found = c("POST", "/api/import", {"text": "The 3 Best Films Ever\nBy Someone\n1. Amber Harbor (1972)\nA long line that tells you all about the plot of this film.\n2. Silent Orchard (1994)\nAnother long line that tells you all about the plot of this one.\n3. Lost River (1950)\nDirected by: Mara Voss"})
    assert found["name"] == "The 3 Best Films Ever" and found["ranked"]
    rows = [{**e, "got": (e["keys"] or [None])[0]} for e in found["entries"]]
    first = c("POST", "/api/charts", {"name": "Best", "link": "example.com/a", "ranked": True, "rows": rows, "list": {"kind": "playlist", "key": 5}})
    assert first["count"] == 3 and not first["updated"]
    # Another page of the same list joins it, and the same page again changes nothing.
    more = [{"title": f"Film {n}", "year": 1950 + n, "rank": n} for n in (4, 5)]
    assert c("POST", "/api/charts", {"name": "best", "link": "https://example.com/a", "ranked": True, "rows": more}) == {"id": first["id"], "updated": True, "count": 5}
    second = c("POST", "/api/charts", {"name": "Best", "link": "", "ranked": False, "rows": rows[:1]})
    assert second["id"] != first["id"]
    c("POST", "/api/charts", {"name": "", "rows": rows}, 400)
    c("PATCH", f"/api/charts/{second['id']}", {"link": "javascript:alert(1)"}, 400)
    c("PATCH", f"/api/charts/{second['id']}", {"name": "Other", "link": "https://b.org/x", "ranked": True})
    kept = {x["id"]: x for x in c("GET", "/api/charts")["charts"]}
    assert (kept[second["id"]]["name"], kept[second["id"]]["link"], kept[second["id"]]["ranked"]) == ("Other", "https://b.org/x", True)
    assert kept[first["id"]]["lists"] == [{"kind": "playlist", "key": 5}] and kept[first["id"]]["count"] == 5
    got = c("POST", "/api/ranking", {})
    assert got["titles"][0]["title"] == "Amber Harbor" and len(got["titles"][0]["places"]) == 2 and len(got["charts"]) == 2
    assert len(c("POST", "/api/ranking", {"charts": [second["id"]], "lean": "count"})["titles"]) == 1
    c("POST", "/api/charts/use", {"charts": [first["id"]], "kind": "playlist", "key": 5, "on": False})
    c("DELETE", f"/api/charts/{second['id']}")
    left = c("GET", "/api/charts")["charts"]
    assert [x["id"] for x in left] == [first["id"]] and left[0]["lists"] == []


def test_lists_from_an_older_version_become_sources(tmp_path):
    store = Store(str(tmp_path))
    store.saved_put("playlist", 5, "Old one", None, [{"title": "Amber Harbor", "year": 1972, "imdb": None, "tmdb": None, "kind": None, "original": "", "got": 1, "skip": False, "no": []}, {"title": "Gone", "year": 1990, "left": True}])
    with sqlite3.connect(store.path) as db:
        db.execute("DROP TABLE charts")
        db.execute("DROP TABLE chart_use")
    for _ in range(2):
        store = Store(str(tmp_path))
        kept = store.charts(rows=True)
        assert [(x["name"], x["count"], x["ranked"], x["lists"]) for x in kept] == [("Old one", 1, False, [{"kind": "playlist", "key": 5}])]
        assert charts.combine(kept, LIB)[0]["key"] == 1
    assert json.dumps(kept)


def test_a_name_above_a_plain_list():
    text = "Best Harbor Movies\n\nAmber Harbor (1972)\nSilent Orchard (1994)\nLost River (1988)\nCopper Moon (2001)"
    entries, left = importer.read(text)
    assert [e["title"] for e in entries] == ["Amber Harbor", "Silent Orchard", "Lost River", "Copper Moon"]
    assert listing.heading(left, entries[0]["line"]) == "Best Harbor Movies"
    mine = [{"key": 1, "title": "Best Harbor Movies", "original": "", "year": 1990, "type": "movie", "imdb": None, "tmdb": None}]
    assert len(importer.read(text, mine)[0]) == 5


def test_many_lists_at_once_and_folders(c):
    text = "Ada's Top 3\n1. Amber Harbor\n2. Lost River\n3. Paper Empire\n\nBen's Top 3\n1. Silent Orchard\n2. Amber Harbor\n3. Blue Door"
    got = c("POST", "/api/import", {"text": text})
    assert [(x["name"], x["ranked"], [e["keys"] for e in x["entries"]]) for x in got["lists"]] == [("Ada", True, [[1], [], [3]]), ("Ben", True, [[2], [1], []])]
    assert len(c("POST", "/api/import", {"text": text, "one": True})["entries"]) == 5
    ids = []
    for x in got["lists"]:
        rows = [{**e, "got": (e["keys"] or [None])[0]} for e in x["entries"]]
        ids.append(c("POST", "/api/charts", {"name": x["name"], "ranked": True, "folder": " Lantern  House ", "whole": True, "rows": rows})["id"])
    # The same list again takes the place of the old one, but only in its own folder.
    again = c("POST", "/api/charts", {"name": "ben", "ranked": True, "folder": "Lantern House", "whole": True, "rows": [{"title": "Lost River"}, {"title": "Silent Orchard", "got": 2}]})
    assert again == {"id": ids[1], "updated": True, "count": 2}
    assert c("POST", "/api/charts", {"name": "Ben", "folder": "Other", "rows": [{"title": "Silent Orchard"}]})["id"] not in ids
    kept = {x["id"]: x for x in c("GET", "/api/charts")["charts"]}
    assert [(kept[i]["folder"], kept[i]["have"], kept[i]["unsure"], kept[i]["count"]) for i in ids] == [("Lantern House", 2, 0, 3), ("Lantern House", 1, 0, 2)]
    other = next(i for i in kept if i not in ids)
    assert kept[other]["unsure"] == 1 and "rows" not in kept[other]
    c("POST", f"/api/charts/{other}/settle", {"n": 0, "key": 2, "no": []})
    assert [(r["title"], r["key"], r["keys"]) for r in c("GET", f"/api/charts/{other}")["rows"]] == [("Silent Orchard", 2, [])]
    c("POST", f"/api/charts/{other}/settle", {"n": 0, "key": None, "no": [2]})
    assert c("GET", f"/api/charts/{other}")["rows"][0]["keys"] == []
    c("POST", f"/api/charts/{other}/settle", {"n": 1, "key": 2}, 400)
    c("POST", f"/api/charts/{other}/playlist", {"title": "Nothing"}, 400)  # you have none of its titles
    c("POST", "/api/charts/move", {"charts": ids, "folder": "Shop"})
    c("PATCH", f"/api/charts/{ids[0]}", {"folder": ""})
    assert {x["id"]: x["folder"] for x in c("GET", "/api/charts")["charts"]} == {ids[0]: "", ids[1]: "Shop", other: "Other"}
    c("POST", "/api/charts/drop", {"charts": ids})
    assert [x["id"] for x in c("GET", "/api/charts")["charts"]] == [other]
    c("GET", f"/api/charts/{ids[0]}", code=400)


def test_folders_come_to_an_older_database(tmp_path):
    store = Store(str(tmp_path))
    with sqlite3.connect(store.path) as db:
        db.execute("DROP TABLE charts")
        db.execute("CREATE TABLE charts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, link TEXT, at INTEGER, ranked INTEGER, tmdb INTEGER, data TEXT)")
        db.execute("INSERT INTO charts (name,link,at,ranked,data) VALUES ('Old','',1,1,'[]')")
    for _ in range(2):
        assert [(x["name"], x["folder"]) for x in Store(str(tmp_path)).charts()] == [("Old", "")]


def test_the_same_list_in_another_folder(c):
    rows = [{"title": t} for t in ("Amber Harbor", "Lost River", "Blue Door")]
    first = c("POST", "/api/charts", {"name": "Ada", "folder": "", "link": "a.org/x", "rows": rows})["id"]
    assert c("POST", "/api/charts", {"name": "ada", "folder": "Critics", "rows": rows[:2] + [{"title": "Paper Empire"}]})["id"] == first
    assert [(x["folder"], x["link"]) for x in c("GET", "/api/charts")["charts"]] == [("Critics", "https://a.org/x")]
    c("POST", "/api/charts", {"name": "Ada", "folder": "Other", "rows": [{"title": "Silent Orchard"}, {"title": "Lost River"}]})
    c("POST", "/api/charts", {"name": "Ada", "link": "b.org/x", "rows": rows})
    assert len(c("GET", "/api/charts")["charts"]) == 3


def test_which_playlists_are_copies():
    def p(key, title, *items, fixed=False):
        return {"key": key, "title": title, "items": items, "fixed": fixed}
    lists = [p(1, "Critics: Ada", 1, 2, 3), p(2, "critics ada", 1, 2, 3, 4), p(3, "Ada", 1, 2, 3, 4), p(4, "Ben", 1), p(5, "Ben", 9), p(6, "Cleo", 5, 6, fixed=True), p(7, "Cleo", 5, 6),
             p(8, "My Dora", 7, 8), p(9, "Dora", 7, 8), p(10, "Not Ben", 3, 4), p(11, "Ada", fixed=False), p(12, "Eve", 1)]
    assert {x["key"] for x in twins.maybe(lists)} == set(range(1, 12))
    got = [[(x["key"], x["copy"], x["more"], x["less"]) for x in g] for g in twins.playlists(lists, ["Critics"])]
    assert got == [[(3, False, 0, 0), (2, True, 0, 0), (1, True, 0, 1)], [(5, False, 0, 0), (4, False, 1, 1)], [(6, False, 0, 0), (7, True, 0, 0)], [(9, False, 0, 0), (8, True, 0, 0)]]


def test_kept_lists_that_are_there_twice(c):
    def put(name, folder, at, *titles):
        return c.store.chart_put(None, name, "", at, True, None, charts.clean([{"title": t} for t in titles]), folder)
    old, new = put("Ada", "A", 5, "Lost River", "Blue Door"), put("ada", "B", 9, "Lost River", "Blue Door", "Amber Harbor")
    put("Ada", "C", 7, "Paper Empire")
    c.store.chart_use(old, "playlist", 5)
    groups = twins.kept(c.store.charts(rows=True))
    assert [[(x["key"], x["copy"]) for x in g] for g in groups] == [[(new, False), (old, True)]]
    c("POST", "/api/twins/drop", {"what": "kept", "keep": old, "drop": [old, new]}, 400)
    undo = c("POST", "/api/twins/drop", {"what": "kept", "keep": new, "drop": [old]})["undo"]
    left = {x["id"]: x for x in c("GET", "/api/charts")["charts"]}
    assert len(left) == 2 and left[new]["lists"] == [{"kind": "playlist", "key": 5}]
    assert [(t["kind"], t["title"], t["count"]) for t in c("GET", "/api/trash")["trash"]] == [("kept", "Ada", 2)]
    back = c("POST", f"/api/trash/{undo[0]}/restore", {})
    assert back["kind"] == "kept" and c("GET", f"/api/charts/{back['key']}")["folder"] == "A" and not c("GET", "/api/trash")["trash"]


def test_short_names_in_front():
    def chart(n, name, *keys, folder="Corner Cinema"):
        return {"id": n, "name": name, "folder": folder, "lists": [{"kind": "playlist", "key": k} for k in keys]}
    lists = [chart(1, "Ada Quill", 11), chart(2, "Ben Marsh", 12), chart(3, "Cleo", 13), chart(4, "Dora", 14), chart(5, "Eve"), chart(6, "Finn", 16), chart(7, "Gus", 16), chart(8, "Ada Quill", 18, folder="Other"), chart(9, "Hal")]
    titles = {11: "The Corner Cinema Collection: Ada Quill", 12: "The Corner Cinema Collection: Ben Marsh", 13: "The Corner Cinema Collection: Cleopatra", 14: "For rainy days", 15: "Corner Cinema - Eve",
              16: "Both", 18: "Other: Ada Quill", 19: "My Hal"}
    plex = [{"key": k, "title": t, "smart": False} for k, t in titles.items()]
    known = fronts.known({"Corner Cinema": {"code": None, "old": []}}, ["Corner Cinema", "Other"])
    rows, left, seen = fronts.plan(lists, "Corner Cinema", plex, "CC", known)
    assert [(r["key"], r["want"], r["chart"]) for r in rows] == [(11, "CC Ada Quill", 1), (12, "CC Ben Marsh", 2), (13, "CC Cleopatra", 3), (15, "CC Eve", 5)]
    assert left == ["For rainy days"] and seen == ["The Corner Cinema Collection"]
    known = fronts.known({"Corner Cinema": {"code": "CC", "old": seen}}, ["Corner Cinema"])
    assert {fronts.plain(t, known) for t in ("CC Ada", "the corner cinema collection: Ada", "Corner Cinema: Ada")} == {"corner cinema ada"}
    assert fronts.plain("CCs Ada", known) == "ccs ada"


def test_short_names_of_folders(c):
    for folder in ("Corner Cinema", "Other"):
        c("POST", "/api/charts", {"name": folder + " list", "folder": folder, "rows": [{"title": "Lost River"}]})
    c("POST", "/api/folders/code", {"folder": "Corner Cinema", "code": " CC "})
    c("POST", "/api/folders/code", {"folder": "Other", "code": "cc"}, 400)
    c("POST", "/api/folders/code", {"folder": "Nowhere", "code": "N"}, 400)
    c("POST", "/api/folders/code", {"folder": "Other", "code": "far too long to read"}, 400)
    got = c("GET", "/api/charts")
    assert got["folders"] == {"Corner Cinema": {"code": "CC", "old": [], "undo": 0}, "Other": {"code": None, "old": [], "undo": 0}}
    c("POST", "/api/folders/name", {"folder": "Corner Cinema", "to": "other"}, 400)
    c("POST", "/api/folders/name", {"folder": "Corner Cinema", "to": "Corner"})
    assert c("GET", "/api/charts")["folders"]["Corner"] == {"code": "CC", "old": ["Corner Cinema"], "undo": 0}


def test_the_reasons_are_the_same_in_the_readme():
    here = Path(__file__).parent.parent
    words = lambda text: " ".join(text.split())  # noqa: E731
    readme, found = words((here / "README.md").read_text()), re.findall(r'^  \w+: \["(.*?)", "(.*?)"\],$', (here / "shelfgap/static/why.js").read_text(), re.M)
    assert len(found) >= 5 and all(f"### {title} {text}" in readme for title, text in found)


def test_your_own_folders(c):
    c("POST", "/api/folders", {"folder": " Rainy  days "}, 201)
    c("POST", "/api/folders", {"folder": "rainy days"}, 400)
    c("POST", "/api/folders", {"folder": ""}, 400)
    chart = c("POST", "/api/charts", {"name": "Ada", "folder": "Critics", "rows": [{"title": "Lost River"}], "list": {"kind": "playlist", "key": 5}})["id"]
    lists = [{"kind": "playlist", "key": 5}, {"kind": "collection", "key": 6}]
    assert c("POST", "/api/folders/place", {"lists": lists, "folder": "rainy days"})["folder"] == "Rainy days"
    c("POST", "/api/folders/place", {"lists": [{"kind": "movie", "key": 6}], "folder": "x"}, 400)
    now = lambda: (lambda d: (set(d["folders"]), d["placed"]))(c("GET", "/api/charts"))  # noqa: E731
    assert now() == ({"Critics", "Rainy days"}, {"playlist/5": "Rainy days", "collection/6": "Rainy days"})
    c("POST", "/api/folders/name", {"folder": "Rainy days", "to": "rainy Days"})  # only the capitals
    c("POST", "/api/folders/place", {"lists": lists[:1], "folder": "Critics"})  # follows its kept list again
    assert now() == ({"Critics", "rainy Days"}, {"collection/6": "rainy Days"})
    c("POST", "/api/folders/place", {"lists": lists[:1], "folder": ""})
    assert now()[1]["playlist/5"] == ""
    c("POST", "/api/folders/place", {"lists": lists[:1], "folder": "Critics"})
    c("POST", "/api/folders/drop", {"folder": "rainy Days"})
    assert now() == ({"Critics"}, {})
    c("POST", "/api/folders/drop", {"folder": "rainy Days"}, 400)
    c("POST", "/api/folders/restore", {})
    assert now() == ({"Critics", "rainy Days"}, {"collection/6": "rainy Days"})
    c("POST", "/api/folders/restore", {}, 400)
    c("POST", "/api/folders/drop", {"folder": "Critics"})
    assert c("GET", "/api/charts")["charts"][0]["folder"] == ""
    c("POST", "/api/folders/restore", {})
    c("POST", "/api/charts/drop", {"charts": [chart]})  # the playlist stays where it was
    assert now() == ({"Critics", "rainy Days"}, {"collection/6": "rainy Days", "playlist/5": "Critics"})


def test_a_list_made_from_many_is_in_no_folder(c):
    ids = [c("POST", "/api/charts", {"name": f"P{n}", "folder": "Critics", "rows": [{"title": f"Lost River {n}"}]})["id"] for n in range(3)]
    use = {"kind": "playlist", "key": 9, "on": True}
    c("POST", "/api/charts/use", {**use, "charts": ids[:2]})
    c("POST", "/api/folders/place", {"lists": [use], "folder": ""})
    assert c("GET", "/api/charts")["placed"] == {"playlist/9": ""}  # it would be in Critics otherwise
    c("POST", "/api/charts/use", {**use, "charts": ids})
    c("POST", "/api/folders/place", {"lists": [use], "folder": ""})
    assert c("GET", "/api/charts")["placed"] == {}
