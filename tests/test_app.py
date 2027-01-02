"""These run against a real, disposable Plex server. Never point them at your own library.

    PLEX_TEST_URL=http://localhost:32400 pytest
It needs a movie library with 10+ titles and a TV library with at least one multi-episode show.
"""
import os
import time

import pytest

from shelfgap.app import create_app
from shelfgap.plex import Plex, moves

URL = os.environ.get("PLEX_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="PLEX_TEST_URL is not set")
H = {"X-Shelfgap": "1"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    app = create_app(str(tmp_path_factory.mktemp("d")), URL, "", "", 0)
    app.sync()
    return app


@pytest.fixture
def c(app):
    client = app.test_client()
    made = []

    class C:
        def call(self, method, url, data=None, code=200):
            r = client.open(url, method=method, json=data, headers=H)
            assert r.status_code == code, r.get_data(as_text=True)
            return r.get_json()

        def make(self, **data):
            r = self.call("POST", "/api/lists", data, 201)
            made.append((data["kind"], r["key"]))
            return r

        def keys(self, kind, key):
            return [i["key"] for i in self.call("GET", f"/api/lists/{kind}/{key}")["items"]]
    yield C()
    for kind, key in made:
        client.delete(f"/api/lists/{kind}/{key}", headers=H)


@pytest.fixture(scope="module")
def lib(app):
    import gzip
    import json
    data = json.loads(gzip.decompress(app.test_client().get("/api/library").data))
    data["movies"] = [i for i in data["items"] if i["type"] == "movie"]
    data["shows"] = [i for i in data["items"] if i["type"] == "show"]
    data["movie_section"] = data["movies"][0]["section"]
    return data


def test_library(lib):
    assert len(lib["movies"]) >= 10 and lib["shows"][0]["episodes"] > 1
    assert any(len(m["genres"]) >= 4 for m in lib["movies"])


def test_playlist_lifecycle(c, lib):
    a, b, d = [m["key"] for m in lib["movies"][:3]]
    key = c.make(kind="playlist", title="Tëst & 100% #1", items=[a, b])["key"]
    url = f"/api/lists/playlist/{key}"
    assert c.call("GET", url)["title"] == "Tëst & 100% #1"
    assert c.call("POST", url + "/items", {"items": [b, d]}) == {"added": 1, "already": 1, "skipped": 0}
    rows = c.call("GET", url)["items"]
    assert [r["key"] for r in rows] == [a, b, d]
    c.call("POST", url + "/move", {"entry": rows[2]["entry"], "after": None})
    assert c.keys("playlist", key) == [d, a, b]
    c.call("POST", url + "/move", {"entry": rows[2]["entry"], "after": rows[0]["entry"]})
    assert c.keys("playlist", key) == [a, d, b]
    c.call("DELETE", url + "/items", {"entries": [rows[0]["entry"]]})
    assert c.keys("playlist", key) == [d, b]
    c.call("PATCH", url, {"title": "New name", "summary": "Why & how"})
    got = c.call("GET", url)
    assert (got["title"], got["summary"]) == ("New name", "Why & how")
    c.call("PATCH", url, {"summary": ""})
    assert c.call("GET", url)["summary"] == ""


def test_show_becomes_episodes(c, lib):
    show = lib["shows"][0]
    r = c.make(kind="playlist", title="t-show", items=[show["key"], lib["movies"][0]["key"]])
    assert r["added"] == show["episodes"] + 1
    again = c.call("POST", f"/api/lists/playlist/{r['key']}/items", {"items": [show["key"]]})
    assert again == {"added": 0, "already": show["episodes"], "skipped": 0}
    seasons = c.call("GET", f"/api/shows/{show['key']}/episodes")["seasons"]
    one = seasons[-1]["episodes"][0]["key"]
    r = c.make(kind="playlist", title="t-one", items=[one])
    assert c.keys("playlist", r["key"]) == [one]


def test_collection_lifecycle(c, lib):
    keys = [m["key"] for m in lib["movies"][:5]]
    sec, renamed = lib["movie_section"], f"Renamed {time.time()}"  # a used name can't be renamed to
    r = c.make(kind="collection", title="t-coll & co", section=sec, items=keys[:3] + [lib["shows"][0]["key"]])
    assert (r["added"], r["skipped"]) == (3, 1)
    url = f"/api/lists/collection/{r['key']}"
    assert c.call("POST", url + "/items", {"items": keys}) == {"added": 2, "already": 3, "skipped": 0}
    shown = c.keys("collection", r["key"])
    assert set(shown) == set(keys)
    c.call("POST", url + "/move", {"entry": shown[-1], "after": shown[0]})
    want = [shown[0], shown[-1], *shown[1:-1]]
    assert c.keys("collection", r["key"]) == want
    c.call("PATCH", url, {"title": renamed, "summary": "Words"})
    got = c.call("GET", url)
    assert (got["title"], got["summary"], got["sort"]) == (renamed, "Words", 2)
    c.call("DELETE", url + "/items", {"entries": [want[0]]})
    assert c.keys("collection", r["key"]) == want[1:]
    undo = c.call("DELETE", url)["undo"]
    back = c.call("POST", f"/api/trash/{undo}/restore", {})
    assert c.keys("collection", back["key"]) == want[1:]
    got = c.call("GET", f"/api/lists/collection/{back['key']}")
    assert (got["title"], got["summary"], got["section"]) == (renamed, "Words", sec)
    c.call("DELETE", f"/api/lists/collection/{back['key']}")


def test_emptying_a_collection(c, lib):
    r = c.make(kind="collection", title="t-empty", section=lib["movie_section"], items=[lib["movies"][0]["key"]])
    url = f"/api/lists/collection/{r['key']}"
    c.call("DELETE", url + "/items", {"entries": [lib["movies"][0]["key"]]})
    assert c.keys("collection", r["key"]) == []


def test_empty_lists_and_undo(c, lib):
    p = c.make(kind="playlist", title="t-none", items=[])
    assert c.keys("playlist", p["key"]) == []
    col = c.make(kind="collection", title="t-none-c", section=lib["movie_section"], items=[])
    assert c.keys("collection", col["key"]) == []
    m = lib["movies"][4]["key"]
    c.call("POST", f"/api/lists/playlist/{p['key']}/items", {"items": [m]})
    undo = c.call("DELETE", f"/api/lists/playlist/{p['key']}")["undo"]
    c.call("GET", f"/api/lists/playlist/{p['key']}", code=502)
    back = c.call("POST", f"/api/trash/{undo}/restore", {})
    assert c.keys("playlist", back["key"]) == [m] and back["missing"] == 0
    c.call("POST", f"/api/trash/{undo}/restore", {}, 400)
    c.call("DELETE", f"/api/lists/playlist/{back['key']}")


def test_smart_playlist_is_protected(c, lib):
    server = Plex(URL, "", "test").server
    pl = server.createPlaylist("t-smart", section=lib["sections"][0]["title"], smart=True, limit=3)
    url = f"/api/lists/playlist/{pl.ratingKey}"
    try:
        assert c.call("GET", url)["smart"]
        assert "smart" in c.call("POST", url + "/items", {"items": [lib["movies"][0]["key"]]}, 502)["error"]
        assert c.call("DELETE", url)["undo"] is None
    finally:
        if any(p.title == "t-smart" for p in server.playlists()):
            pl.delete()


def test_lists_and_thumb(app, c, lib):
    c.make(kind="playlist", title="t-listed", items=[lib["movies"][0]["key"]])
    found = [x for x in c.call("GET", "/api/lists")["lists"] if x["title"] == "t-listed"]
    assert found[0]["count"] == 1
    r = app.test_client().get(f"/thumb/{lib['movies'][0]['key']}")
    assert r.status_code in (200, 404)


def test_guards(app, tmp_path):
    plain = app.test_client()
    assert plain.post("/api/sync").status_code == 403
    assert plain.post("/api/signin", headers=H).status_code == 400
    locked = create_app(str(tmp_path / "x"), URL, "", "sécret", 0).test_client()
    assert locked.get("/api/status").status_code == 401
    assert locked.post("/api/login", json={"password": "wrong"}, headers=H).status_code == 400
    assert locked.post("/api/login", json={"password": "sécret"}, headers=H).status_code == 200
    assert locked.get("/api/status").status_code == 200
    assert locked.get("/healthz").status_code == 200
    assert oct((tmp_path / "x" / "shelfgap.db").stat().st_mode)[-3:] == "600"


def test_unreachable_plex(tmp_path):
    dead = create_app(str(tmp_path), "http://localhost:1", "", "", 0)
    started = time.time()
    s = dead.test_client().get("/api/status").get_json()
    assert s["server"] is None and "reach Plex" in s["error"] and time.time() - started < 10


def test_long_playlist_keeps_its_order(c, lib):
    """More than one write request's worth of titles."""
    show = max(lib["shows"], key=lambda s: s["episodes"])
    if show["episodes"] <= 200:
        pytest.skip("needs a show with 200+ episodes")
    r = c.make(kind="playlist", title="t-long", items=[show["key"]])
    assert r["added"] == show["episodes"]
    seasons = c.call("GET", f"/api/shows/{show['key']}/episodes")["seasons"]
    assert c.keys("playlist", r["key"]) == [e["key"] for s in seasons for e in s["episodes"]]


def test_sign_in(tmp_path, monkeypatch):
    """plex.tv is faked here; the token check still goes to the real test server."""
    import shelfgap.plex as mod

    class Reply:
        ok, status_code = True, 200

        def __init__(self, **data):
            self.data = data

        def json(self):
            return self.data

        def raise_for_status(self):
            pass
    answers = [None, "tok"]
    monkeypatch.setattr(mod.requests, "post", lambda *a, **k: Reply(id=7, code="ABCD"))
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: Reply(authToken=answers.pop(0)))
    app = create_app(str(tmp_path), "http://localhost:1", "", "", 0)
    client = app.test_client()
    assert client.post("/api/signin", headers=H).get_json() == {"code": "ABCD"}
    real = mod.Plex.__init__
    seen = []

    def init(self, url, token, cid):
        seen.append(token)
        real(self, URL if token == "tok" else url, "" if token == "tok" else token, cid)
    monkeypatch.setattr(mod.Plex, "__init__", init)
    assert client.get("/api/signin").get_json() == {"done": False}
    assert client.get("/api/signin").get_json() == {"done": True}
    assert "tok" in seen and client.get("/api/status").get_json()["server"]


def test_import_to_playlist_and_ranked_collection(c, lib):
    text = "\n".join(f"{n}. {m['title']} ({m['year']})" for n, m in enumerate(reversed(lib["movies"][:6]), 1)) + "\n7. Not A Real Film (1901)"
    got = c.call("POST", "/api/import", {"text": text})["entries"]
    assert [g["status"] for g in got] == ["owned"] * 6 + ["missing"]
    keys = [g["keys"][0] for g in got[:6]]
    assert keys == [m["key"] for m in reversed(lib["movies"][:6])]
    for extra in ({"kind": "playlist"}, {"kind": "collection", "section": lib["movie_section"], "keep_order": True}):
        r = c.make(title="t-import", items=keys, **extra)
        assert c.keys(extra["kind"], r["key"]) == keys
    assert "private network" in c.call("POST", "/api/import", {"text": "http://192.168.1.1/list"}, 400)["error"]
    assert c.call("POST", "/api/import", {"text": "https://www.themoviedb.org/list/28"})["need_key"]
    c.call("POST", "/api/import", {"text": " \n"}, 400)


def test_drives(app, c):
    found = c.call("GET", "/api/drives")["drives"]
    assert found[0]["path"] == "/" and 0 < found[0]["free"] < found[0]["total"]


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    from shelfgap.store import SCHEMA, Store
    db = sqlite3.connect(tmp_path / "shelfgap.db")
    db.executescript(SCHEMA.replace(", original TEXT", ""))
    db.execute("INSERT INTO settings VALUES ('synced','5'),('token','keep')")
    db.commit()
    store = Store(str(tmp_path))
    assert store.get("synced") is None and store.get("token") == "keep" and store.for_matching() == []
    assert Store(str(tmp_path)).get("token") == "keep"


def test_collection_names_stay_unique(c, lib):
    """Plex adds titles to the older collection when two share a name."""
    a, b = [m["key"] for m in lib["movies"][:2]]
    new = {"kind": "collection", "section": lib["movie_section"]}
    one = c.make(**new, title="t-same", items=[a])["key"]
    assert "already has" in c.call("POST", "/api/lists", {**new, "title": "T-Same", "items": [b]}, 400)["error"]
    two = c.make(**new, title="t-other", items=[b])["key"]
    c.call("PATCH", f"/api/lists/collection/{two}", {"title": "t-same"}, 400)
    c.call("PATCH", f"/api/lists/collection/{two}", {"title": f"T-Other {time.time()}"})
    assert c.keys("collection", one) == [a] and c.keys("collection", two) == [b]
    undo = c.call("DELETE", f"/api/lists/collection/{one}")["undo"]
    assert "still holding" in c.call("PATCH", f"/api/lists/collection/{two}", {"title": "t-same"}, 502)["error"]
    three = c.make(**new, title="t-same", items=[b])["key"]
    back = c.call("POST", f"/api/trash/{undo}/restore", {})["key"]
    assert c.call("GET", f"/api/lists/collection/{back}")["title"] == "t-same (restored)"
    assert c.keys("collection", back) == [a] and c.keys("collection", three) == [b]
    c.call("DELETE", f"/api/lists/collection/{back}")


def test_missing_episodes(app, c, lib):
    """Real episodes from Plex against a made-up guide."""
    show = max(lib["shows"], key=lambda s: s["episodes"])

    class Guide:
        def find(self, s):
            return 5 if s["title"] == show["title"] else None

        def guide(self, n):
            return {"id": 5, "status": "Running", "url": "https://www.tvmaze.com/shows/5", "updated": 1, "episodes": [
                [e["season"], e["number"], f"Name {n}", f"2001-01-{n % 28 + 1:02d}", ""] for n, e in enumerate(all_eps)] + [
                [99, 1, "Finale", "2002-01-01", ""]]}

        def changes(self, days):
            return {}
    all_eps = [{"season": s["season"], "number": e["number"]} for s in
               c.call("GET", f"/api/shows/{show['key']}/episodes")["seasons"] for e in s["episodes"]]
    app.tvmaze = Guide()
    app.check_episodes()
    r = c.call("GET", "/api/missing")
    assert r["error"] is None and r["compared"] == 1 and len(r["unmatched"]) == len(lib["shows"]) - 1
    assert [(e["season"], e["number"]) for e in r["shows"][0]["new"]] == [(99, 1)] and r["shows"][0]["gaps"] == []
    c.call("POST", "/api/missing/ignore", {"key": show["key"], "ignored": True})
    assert c.call("GET", "/api/missing")["shows"][0]["ignored"]
    c.call("POST", "/api/missing/ignore", {}, 400)


@pytest.mark.parametrize("kind", ["playlist", "collection"])
def test_saved_import(app, c, lib, kind):
    a, b, d, e, f = lib["movies"][:5]
    text = "\n".join(f"{n}. {t}" for n, t in enumerate(
        [f"{m['title']} ({m['year']})" for m in (a, b, d, e, f)] + ["Not Owned (1901)"], 1))
    rows = c.call("POST", "/api/import", {"text": text})["entries"]
    where = {"kind": kind, **({"section": lib["movie_section"], "keep_order": True} if kind == "collection" else {})}
    key = c.make(title=f"t-saved {time.time()}", items=[b["key"], e["key"]], **where)["key"]
    url = f"/api/saved/{kind}/{key}"
    for r in rows:
        r["got"] = r["keys"][0] if r["keys"] and r["keys"][0] in (b["key"], e["key"]) else None
    c.call("POST", url, {"rows": rows})
    mine = lambda: next(s for s in c.call("GET", "/api/saved")["saved"] if s["key"] == key)  # noqa: E731
    assert (mine()["have"], mine()["total"], mine()["ready"]) == (2, 6, 3)
    # Titles land at their place in the original order.
    r = c.call("POST", url + "/add", {"picks": [{"n": 2, "key": d["key"]}, {"n": 0, "key": a["key"]}]})
    assert r == {"added": 2, "already": 0, "skipped": 0}
    assert c.keys(kind, key) == [m["key"] for m in (a, b, d, e)]
    # Adding one the ordinary way ticks it off too.
    c.call("POST", f"/api/lists/{kind}/{key}/items", {"items": [f["key"]]})
    assert (mine()["have"], mine()["total"], mine()["ready"]) == (5, 6, 0)
    todo = c.call("GET", url)["todo"]
    assert [(t["title"], t["keys"]) for t in todo] == [("Not Owned", [])]
    c.call("POST", url + "/skip", {"n": todo[0]["n"], "skip": True})
    assert mine()["total"] == 5
    # The saved part survives deleting the list and bringing it back.
    undo = c.call("DELETE", f"/api/lists/{kind}/{key}")["undo"]
    c.call("GET", url, code=400)
    back = c.call("POST", f"/api/trash/{undo}/restore", {})["key"]
    key = back
    assert mine()["have"] == 5
    c.call("DELETE", f"/api/saved/{kind}/{back}")
    c.call("GET", f"/api/saved/{kind}/{back}", code=400)
    c.call("DELETE", f"/api/lists/{kind}/{back}")


def test_pins(c, lib):
    key = c.make(kind="playlist", title=f"t-pin {time.time()}", items=[lib["movies"][0]["key"]])["key"]
    url = f"/api/lists/playlist/{key}"
    pinned = lambda: [x["key"] for x in c.call("GET", "/api/lists")["lists"] if x["pinned"]]  # noqa: E731
    assert pinned() == []
    c.call("POST", url + "/pin", {"pinned": True})
    c.call("POST", url + "/pin", {"pinned": True})
    assert pinned() == [key]
    undo = c.call("DELETE", url)["undo"]
    assert pinned() == []
    back = c.call("POST", f"/api/trash/{undo}/restore", {})["key"]
    assert pinned() == [back]
    c.call("POST", f"/api/lists/playlist/{back}/pin", {"pinned": False})
    assert pinned() == []
    c.call("DELETE", f"/api/lists/playlist/{back}")


def test_files_and_drive_page(c, app, lib):
    """Plex's bulk lists carry the size and path of every file."""
    from shelfgap.plex import Plex
    _, _, movies = Plex(URL, "", "test").read_library()
    owned, episodes = Plex(URL, "", "test").read_episodes()
    assert {f["item"] for f in movies} == {m["key"] for m in lib["movies"]}
    assert len(episodes) >= len(owned) > 0 and all(f["path"].startswith("/") and f["size"] >= 0 and f["added"] for f in movies + episodes)
    page = c.call("GET", "/api/drive?path=/")
    assert page["total"] > page["used"] > 0 and page["titles"] and page["health"]["state"]
    c.call("GET", "/api/drive?path=/nowhere", code=404)


def test_details(c, lib):
    movie = c.call("GET", f"/api/details/{lib['movies'][0]['key']}")
    assert movie["title"] == lib["movies"][0]["title"] and movie["section"] == lib["movie_section"] and movie["server"]
    assert movie["files"][0]["path"].startswith("/") and movie["files"][0]["size"] > 0
    show = next(s for s in lib["shows"] if s["episodes"] > 1)
    d = c.call("GET", f"/api/details/{show['key']}")
    assert sum(s["episodes"] for s in d["seasons"]) == d["episodes"] == show["episodes"]
    first = c.call("GET", f"/api/seasons/{d['seasons'][0]['key']}")["episodes"][0]
    e = c.call("GET", f"/api/details/{first['key']}")
    assert (e["type"], e["show"], e["show_title"], e["number"]) == ("episode", show["key"], show["title"], first["number"])
    assert "can't find" in c.call("GET", "/api/details/999999999", code=502)["error"]


def test_following_tmdb(c, lib, monkeypatch):
    from shelfgap import importer
    a, b = lib["movies"][:2]
    e = lambda m, n: importer._entry(m["title"], m["year"], None, str(n), "movie")  # noqa: E731
    now = [e(a, 900001), e({"title": "Gone Soon", "year": 1901}, 900002)]
    monkeypatch.setattr(importer, "tmdb_list", lambda n, key: ("Test", now))
    r = c.call("POST", "/api/import", {"text": "https://www.themoviedb.org/list/44"})
    assert r["source"] == 44
    key = c.make(title=f"t-follow {time.time()}", items=[a["key"]], kind="playlist")["key"]
    url = f"/api/saved/playlist/{key}"
    c.call("POST", url, {"source": 44, "rows": [{**x, "got": a["key"] if x["title"] == a["title"] else None} for x in r["entries"]]})
    assert c.call("GET", url)["source"]["news"] == []
    now[:] = [e(b, 900003), e(a, 900001)]
    c.call("POST", url + "/recheck", {})
    got = c.call("GET", url)
    assert [t["title"] for t in got["todo"]] == [b["title"]] and got["have"] == 1
    assert [(n["added"], n["left"]) for n in got["source"]["news"]] == [([f"{b['title']} ({b['year']})"], ["Gone Soon (1901)"])]
    assert c.keys("playlist", key) == [a["key"]]  # nothing in Plex changes by itself
    now.clear()  # an empty answer doesn't empty the list
    c.call("POST", url + "/recheck", {})
    assert len(c.call("GET", url)["todo"]) == 1
    back = c.call("POST", f"/api/trash/{c.call('DELETE', f'/api/lists/playlist/{key}')['undo']}/restore", {})["key"]
    assert c.call("GET", f"/api/saved/playlist/{back}")["source"]["tmdb"] == 44
    c.call("POST", f"/api/saved/playlist/{back}/unfollow", {})
    assert c.call("GET", f"/api/saved/playlist/{back}")["source"] is None
    c.call("DELETE", f"/api/saved/playlist/{back}")
    c.call("DELETE", f"/api/lists/playlist/{back}")


def test_surprise(c, lib):
    show = max(lib["shows"], key=lambda s: s["episodes"] or 0)
    ask = lambda **d: c.call("POST", "/api/surprise/episodes", {"shows": [show["key"]], **d})["episodes"][str(show["key"])]  # noqa: E731
    first = ask(count=2, unwatched=True)
    assert len(first) == 2 and (first[0]["season"], first[0]["number"]) < (first[1]["season"], first[1]["number"]) and first[0]["season"] > 0
    assert len(ask(count=2, unwatched=False)) == 2
    c.call("POST", "/api/surprise/episodes", {"shows": [show["key"]], "count": 0}, 400)
    a, b, d = [m["key"] for m in lib["movies"][:3]]
    key = c.make(kind="playlist", title=f"t-refill {time.time()}", items=[a, b])["key"]
    want = [first[1]["key"], d, b]
    c.call("POST", f"/api/lists/playlist/{key}/refill", {"items": want})
    assert c.keys("playlist", key) == want
    old = c.call("GET", "/api/trash")["trash"][0]
    assert old["title"].endswith("(before refill)") and old["count"] == 2
    back = c.call("POST", f"/api/trash/{old['id']}/restore", {})["key"]
    assert c.keys("playlist", back) == [a, b]
    for k in (key, back):
        c.call("DELETE", f"/api/lists/playlist/{k}")


def test_recipes(c):
    [r] = c.call("POST", "/api/recipes", {"name": "Friday", "mix": {"moods": ["laugh"]}})["recipes"]
    assert (r["name"], r["mix"], r["list"]) == ("Friday", {"moods": ["laugh"]}, None)
    [r] = c.call("POST", "/api/recipes", {**r, "list": 5})["recipes"]
    assert r["list"] == 5 and c.call("GET", "/api/recipes")["recipes"] == [r]
    c.call("POST", "/api/recipes", {"name": "", "mix": {}}, 400)
    assert c.call("DELETE", f"/api/recipes/{r['id']}")["recipes"] == []


def test_pressing_create_twice_makes_one_list(c, lib):
    data = {"kind": "playlist", "title": "t-twice", "items": [lib["movies"][0]["key"]]}
    first = c.make(**data)
    assert c.call("POST", "/api/lists", data, 201) == first
    assert sum(x["title"] == "t-twice" for x in c.call("GET", "/api/lists")["lists"]) == 1
    assert c.make(**{**data, "items": [lib["movies"][1]["key"]]})["key"] != first["key"]
    c.call("DELETE", f"/api/lists/playlist/{first['key']}")
    assert c.make(**data)["key"] != first["key"]


def test_fewest_moves():
    assert moves([1, 2, 3, 4, 5], [1, 2, 5, 3, 4]) == [(5, 2)]
    assert moves([3, 1, 2], [1, 2, 3]) == [(3, 2)] and moves([1, 2], [1, 2]) == [] and moves([], []) == []
    now, want = [4, 2, 9, 7, 1], [1, 9, 2, 4, 7]
    for entry, before in moves(now, want):
        now.remove(entry)
        now.insert(now.index(before) + 1 if before else 0, entry)
    assert now == want


def test_a_playlist_that_refreshes_by_itself(app, c, lib):
    first = c.make(kind="playlist", title="t-every-week", items=[lib["movies"][0]["key"]], keep_order=True)["key"]
    mix = {"what": "show", "floor": 0, "unwatched": False, "by": "count", "count": 4, "run": 2}
    r = c.call("POST", "/api/recipes", {"name": "Weekly", "mix": mix})["recipes"][-1]
    plan = {"each": "week", "day": 4, "hour": 17, "zone": "Europe/Berlin"}
    c.call("POST", f"/api/recipes/{r['id']}/plan", {"plan": plan}, 400)  # it has no playlist yet
    c.call("POST", "/api/recipes", {**r, "list": first})
    r = c.call("POST", f"/api/recipes/{r['id']}/plan", {"plan": plan})["recipes"][-1]
    app.run_recipes(r["next"] - 1)
    assert len(c.keys("playlist", first)) == 1  # not yet
    for turn in range(2):
        app.run_recipes(r["next"])
        assert len(c.keys("playlist", first)) == 4
        r = next(x for x in c.call("GET", "/api/recipes")["recipes"] if x["id"] == r["id"])
        assert r["last"]["ok"] and r["next"] > r["last"]["at"]
    assert len([t for t in c.call("GET", "/api/trash")["trash"] if t["title"] == "t-every-week (before refill)"]) == 1
    # Saving the recipe again keeps the schedule, and an empty result leaves the playlist alone.
    c.call("POST", "/api/recipes", {"id": r["id"], "name": "Weekly", "mix": {**mix, "want": ["Nothing"]}, "list": first})
    app.run_recipes(r["next"])
    r = next(x for x in c.call("GET", "/api/recipes")["recipes"] if x["id"] == r["id"])
    assert not r["last"]["ok"] and r["plan"] == plan and len(c.keys("playlist", first)) == 4
    c.call("DELETE", f"/api/lists/playlist/{first}")
    app.run_recipes(r["next"])
    r = next(x for x in c.call("GET", "/api/recipes")["recipes"] if x["id"] == r["id"])
    assert r["plan"] is None and "deleted" in r["last"]["said"]
    c.call("DELETE", f"/api/recipes/{r['id']}")


def test_a_kept_list_becomes_a_playlist(c, lib):
    movies = lib["movies"][:3][::-1]
    rows = [{"title": m["title"], "year": m["year"], "rank": n, "got": m["key"]} for n, m in enumerate(movies, 1)] + [{"title": "Nobody Has This One", "year": 1950, "rank": 9}]
    number = c.call("POST", "/api/charts", {"name": "Ada Quill", "folder": "Critics", "ranked": True, "rows": rows})["id"]
    kept = lambda: next(x for x in c.call("GET", "/api/charts")["charts"] if x["id"] == number)  # noqa: E731
    key = c.call("POST", f"/api/charts/{number}/playlist", {"title": "Critics: Ada Quill"}, 201)["key"]
    try:
        assert c.keys("playlist", key) == [m["key"] for m in movies]
        saved = c.call("GET", f"/api/saved/playlist/{key}")
        assert saved["have"] == 3 and [t["title"] for t in saved["todo"]] == ["Nobody Has This One"]
        assert kept()["lists"] == [{"kind": "playlist", "key": key}] and kept()["have"] == 3
    finally:
        c.call("DELETE", f"/api/lists/playlist/{key}")
    assert kept()["lists"] == []  # the list itself stays in Shelfgap


def test_playlists_are_not_made_twice(c, lib):
    movies = lib["movies"][:4]
    keys = [m["key"] for m in movies]
    rows = [{"title": m["title"], "year": m["year"], "got": m["key"]} for m in movies]
    chart = c.call("POST", "/api/charts", {"name": "Twin test", "folder": "Critics", "rows": rows})["id"]
    url, name = f"/api/charts/{chart}/playlist", "Critics: Twin test"
    old = c.make(kind="playlist", title=name, items=keys[:3])["key"]
    assert c.call("POST", "/api/lists", {"kind": "playlist", "title": name, "items": keys[:3]}, 201)["key"] == old
    assert c.call("POST", url, {"title": name}) == {"key": old, "titles": 4, "already": True}
    assert c.keys("playlist", old) == keys
    assert c.call("POST", url, {"title": "Another name"})["key"] == old  # it is linked now
    # Copies from before: the link and the pin go to the one that stays.
    c.call("POST", f"/api/lists/playlist/{old}/pin", {"pinned": True})
    new = c.make(kind="playlist", title=name, items=keys[:2] + keys[3:])["key"]
    group = next(g for g in c.call("GET", "/api/twins")["playlists"] if g[0]["key"] == new)
    assert [(x["key"], x["copy"], x["count"], x["more"]) for x in group] == [(new, False, 3, 0), (old, True, 4, 1)]
    c.call("POST", "/api/twins/drop", {"what": "playlist", "keep": old, "drop": [old]}, 400)
    undo = c.call("POST", "/api/twins/drop", {"what": "playlist", "keep": new, "drop": [old]})["undo"]
    lists = {x["key"]: x for x in c.call("GET", "/api/lists")["lists"]}
    assert old not in lists and lists[new]["pinned"]
    assert next(x for x in c.call("GET", "/api/charts")["charts"] if x["id"] == chart)["lists"] == [{"kind": "playlist", "key": new}]
    back = c.call("POST", f"/api/trash/{undo[0]}/restore", {})["key"]
    assert c.keys("playlist", back) == keys
    c.call("DELETE", f"/api/lists/playlist/{back}")
    c.call("DELETE", f"/api/charts/{chart}")


def test_a_new_short_name_renames_the_playlists(c, lib):
    movies, ids, lists = lib["movies"][:4], [], []
    for n, m in enumerate(movies[:2]):
        ids.append(c.call("POST", "/api/charts", {"name": f"Code test {n}", "folder": "Corner Cinema", "rows": [{"title": x["title"], "year": x["year"], "got": x["key"]} for x in (m, movies[2])]})["id"])
        lists.append(c.make(kind="playlist", title=f"The Corner Cinema Collection: Code test {n}", items=[m["key"], movies[2]["key"]])["key"])
        c.call("POST", "/api/charts/use", {"charts": ids[-1:], "kind": "playlist", "key": lists[-1], "on": True})
    title = lambda key: c.call("GET", f"/api/lists/playlist/{key}")["title"]  # noqa: E731
    ask = {"folder": "Corner Cinema", "code": "CC"}
    assert [r["want"] for r in c.call("POST", "/api/folders/plan", ask)["names"]] == ["CC Code test 0", "CC Code test 1"]
    assert title(lists[0]).startswith("The")
    assert c.call("POST", "/api/folders/rename", ask) == {"done": 2, "left": 0}
    assert title(lists[0]) == "CC Code test 0" and c.call("POST", "/api/folders/plan", ask)["names"] == []
    # A copy with the old name is still seen as one, and isn't made again.
    copy = c.make(kind="playlist", title="The Corner Cinema Collection: Code test 0", items=[movies[0]["key"], movies[2]["key"]])["key"]
    assert [x["key"] for g in c.call("GET", "/api/twins")["playlists"] for x in g if x["key"] in (copy, lists[0])] == [copy, lists[0]]
    c.call("POST", "/api/charts/use", {"charts": ids[:1], "kind": "playlist", "key": lists[0], "on": False})
    c.call("DELETE", f"/api/lists/playlist/{copy}")
    c.call("PATCH", f"/api/lists/playlist/{lists[1]}", {"title": "Mine now"})
    assert c.call("POST", f"/api/charts/{ids[0]}/playlist", {"title": "Corner Cinema Code test 0"})["key"] == lists[0]
    assert c.call("GET", "/api/charts")["folders"]["Corner Cinema"]["undo"] == 2
    assert c.call("POST", "/api/folders/undo", ask) == {"done": 2, "left": 0}
    assert (title(lists[0]), title(lists[1])) == ("The Corner Cinema Collection: Code test 0", "Mine now")
    got = c.call("GET", "/api/charts")["folders"]["Corner Cinema"]
    assert got["undo"] == 0 and got["code"] is None
    c.call("POST", "/api/folders/undo", ask, 400)
    c.call("POST", "/api/charts/drop", {"charts": ids})


def test_out_of_plex_and_back(c, lib):
    section, keys = lib["movie_section"], [m["key"] for m in lib["movies"][:4]]
    want = [keys[2], keys[0], keys[3], keys[1]]
    col = {"kind": "collection", "key": c.make(kind="collection", title="t-rest", section=section, items=want, keep_order=True, summary="Good ones")["key"]}
    chart = c.call("POST", "/api/charts", {"name": "t-src", "folder": "t-src folder", "rows": [{"title": "Lost River"}], "list": {"kind": "playlist", "key": 1}})["id"]
    c.call("POST", "/api/charts/use", {**col, "charts": [chart], "on": True})
    c.call("POST", "/api/saved/collection/%d" % col["key"], {"rows": [{"title": "Lost River", "year": 2014}]})
    c.call("POST", "/api/folders/place", {"lists": [col], "folder": "t-mine"})
    c.call("POST", f"/api/lists/collection/{col['key']}/pin", {"pinned": True})
    now = c.call("POST", f"/api/lists/collection/{col['key']}/rest", {})["list"]
    lists = c.call("GET", "/api/lists")
    assert now["key"] < 0 and now["count"] == 4 and not [x for x in lists["lists"] if x["title"] == "t-rest"]
    assert [x["title"] for x in lists["resting"]] == ["t-rest"]
    charts = c.call("GET", "/api/charts")
    assert charts["placed"][f"collection/{now['key']}"] == "t-mine" and f"collection/{col['key']}" not in charts["placed"]
    assert {"kind": "collection", "key": now["key"]} in next(x for x in charts["charts"] if x["id"] == chart)["lists"]
    url = f"/api/resting/{-now['key']}"
    assert [i["key"] for i in c.call("GET", url)["items"]] == want
    # Another one took its name meanwhile, so it needs a new one.
    c.make(kind="collection", title="t-rest", section=section, items=[])
    c.call("POST", url + "/back", {}, 400)
    c.call("PATCH", url, {"title": "t-rest 2", "summary": "Good ones"})
    # Deleting it and bringing it back keeps it out of Plex.
    undo = c.call("DELETE", url)["undo"]
    assert c.call("GET", "/api/lists")["resting"] == []
    now = c.call("POST", f"/api/trash/{undo}/restore", {})
    assert now["key"] < 0
    back = c.call("POST", f"/api/resting/{-now['key']}/back", {})
    new = back["list"]["key"]
    assert back["whole"] and back["missing"] == 0 and back["list"]["pinned"] and back["list"]["summary"] == "Good ones"
    assert c.keys("collection", new) == want
    charts = c.call("GET", "/api/charts")
    assert charts["placed"][f"collection/{new}"] == "t-mine" and c.call("GET", f"/api/saved/collection/{new}")["todo"]
    assert c.call("GET", "/api/lists")["resting"] == []
    c.call("POST", url + "/back", {}, 400)
    c.call("DELETE", f"/api/lists/collection/{new}")
    c.call("POST", "/api/charts/drop", {"charts": [chart]})


def test_a_resting_playlist_keeps_its_recipe_and_poster(app, c, lib):
    import base64
    import struct
    import zlib
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 60, 90, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + b"\xd0\x20\x40" * 60) * 90)) + chunk(b"IEND", b"")
    from shelfgap.plex import Plex
    plex = Plex(URL, "", "test")
    for kind, more in (("playlist", {}), ("collection", {"section": lib["movie_section"]})):
        keys = [m["key"] for m in lib["movies"][:3]]
        key = c.make(kind=kind, title="t-poster", items=keys, **more)["key"]
        plex.picture(f"/library/metadata/{key}/posters", base64.b64encode(png).decode())
        assert plex.looks(kind, key)["pictures"]["thumb"]
        if kind == "playlist":
            number = c.call("POST", "/api/recipes", {"name": "t-r", "mix": {"movies": 1}, "list": key})["recipes"][-1]["id"]
        now = c.call("POST", f"/api/lists/{kind}/{key}/rest", {})["list"]
        recipe = lambda: next(r for r in c.call("GET", "/api/recipes")["recipes"] if r["id"] == number)  # noqa: E731
        assert recipe()["list"] == (now["key"] if kind == "playlist" else new)
        back = c.call("POST", f"/api/resting/{-now['key']}/back", {})
        assert back["whole"] and c.keys(kind, back["list"]["key"]) == keys or kind == "collection"
        assert plex.looks(kind, back["list"]["key"])["pictures"]["thumb"]
        new = back["list"]["key"] if kind == "playlist" else new
        assert recipe()["list"] == new
        c.call("DELETE", f"/api/lists/{kind}/{back['list']['key']}")
    c.call("DELETE", f"/api/recipes/{number}")
