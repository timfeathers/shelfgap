import pytest

from shelfgap import people, wanted
from shelfgap.app import create_app
from shelfgap.importer import NeedKey
from shelfgap.plex import PlexError
from shelfgap.store import Store


def item(key, title, year, tmdb=None, imdb=None, kind="movie"):
    return {"key": key, "type": kind, "title": title, "sort_title": title, "original": "", "year": year, "section": 1, "imdb": imdb, "tmdb": tmdb, "tvdb": None,
            "minutes": 90, "rating": 7, "added": 1, "genres": "[]", "watched": 0, "episodes": 0, "resolution": "1080"}


def part(n, title, date):
    return {"id": n, "title": title, "release_date": date, "poster_path": f"/{n}.jpg", "vote_count": 500, "vote_average": 7}


LIBRARY = [item(1, "Quest", 1996, "10"), item(2, "Quest 3", 2006, None, "tt0000012"), item(3, "Alone", 2000, "20"), item(4, "Solo Show", 2001, "10", kind="show")]


@pytest.fixture
def tmdb(monkeypatch):
    calls = []

    def get(path, key, **params):
        calls.append(path)
        if key != "k":
            raise NeedKey
        saga = {"belongs_to_collection": {"id": 5, "name": "Quest Collection"}}
        answers = {"configuration": {}, "movie/10": saga, "find/tt0000012": {"movie_results": [{"id": 12}]}, "movie/12": saga, "movie/20": {"belongs_to_collection": None},
                   "collection/5": {"name": "Quest Collection", "poster_path": "/s.jpg", "parts": [
                       part(12, "Quest III", "2006-05-05"), part(10, "Quest", "1996-05-22"), part(11, "Quest 2", "2000-05-24"), part(13, "Quest 4", "2999-01-01"), part(14, "Quest 5", "")]},
                   "person/7/movie_credits": {"cast": [{**part(11, "Quest 2", "2000-05-24"), "character": "Kay"}, {**part(30, "Other", "2010-01-01"), "character": "Jo"}], "crew": []}}
        if path not in answers:
            raise ValueError("nothing there")
        return answers[path]
    for module in (wanted, people):
        monkeypatch.setattr(module, "tmdb_get", get)
    monkeypatch.setattr("shelfgap.importer.tmdb_get", get)
    return calls


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path))
    s.replace_library([{"id": 1, "title": "Movies", "type": "movie"}], LIBRARY)
    return s


def test_series(tmdb, store):
    wanted.refresh(store, "k", pause=0)
    [s] = wanted.series(store, "2026-12-29")
    # In order of release, with what isn't out yet marked. Quest III is known by its IMDb ID only and has another title here.
    assert [(p["title"], p["key"], p["out"]) for p in s["parts"]] == [("Quest", 1, True), ("Quest 2", None, True), ("Quest III", 2, True), ("Quest 4", None, False), ("Quest 5", None, False)]
    # Nothing is asked twice, and a new movie is only one more question.
    tmdb.clear()
    wanted.refresh(store, "k", pause=0)
    assert tmdb == []
    store.replace_library([], [*LIBRARY, item(9, "Quest 2", 2000, "11")])
    wanted.refresh(store, "k", pause=0)
    assert tmdb == ["movie/11"]
    assert wanted.series(store)[0]["parts"][1]["key"] == 9
    # Without any of its movies, a series is no longer yours.
    store.replace_library([], LIBRARY[2:])
    assert wanted.series(store) == []


def test_patience(monkeypatch, store):
    answers = iter([PlexError("busy"), PlexError("busy"), {"id": 1}])

    def get(*_, **__):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(wanted, "tmdb_get", get)
    assert wanted.ask("movie/1", "k", pause=0) == {"id": 1}


def row(title, year, imdb=None, tmdb=None, kind="movie", **more):
    return {"title": title, "year": year, "imdb": imdb, "tmdb": tmdb, "kind": kind, "original": "", "got": None, "skip": False, "no": [], **more}


def test_everything(tmdb, store):
    wanted.refresh(store, "k", pause=0)
    store.follow(7, "Ana", [f for f in people.credits(7, "k") if f["main"]], 1)
    store.saved_put("playlist", 100, "One", None, [row("Quest 2", 2000, "tt0000011"), row("Alone", 2000), row("Skipped", 1990, skip=True), row("Only Name", 1980, kind=None)])
    store.saved_put("collection", 101, "Two", 1, [row("Quest 2", 2000, None, "11"), row("Only Name", 1980), row("Quest 2", 1950, "tt0000099"), row("Solo", 2001, None, "10", "show")])
    found = {(t["title"], t["year"]): t for t in wanted.everything(store)}
    quest = found["Quest 2", 2000]
    assert [f["name"] for f in quest["from"]] == ["One", "Two", "Quest Collection", "Ana"]
    assert (quest["imdb"], quest["tmdb"], quest["poster"], quest["skip"]) == ("tt0000011", "11", "/11.jpg", False)
    assert len(found["Only Name", 1980]["from"]) == 2 and len(found["Quest 2", 1950]["from"]) == 1
    # Owned, skipped and unreleased titles aren't wanted, and nor is a show that shares a movie's number.
    assert set(found) == {("Quest 2", 2000), ("Only Name", 1980), ("Quest 2", 1950), ("Other", 2010)}
    store.set_unwanted(quest["marks"], True)
    assert {t["title"] for t in wanted.everything(store) if t["skip"]} == {"Quest 2"}
    assert wanted.series(store)[0]["parts"][1]["skip"]
    store.set_unwanted(["series:5"], True)
    assert "Quest Collection" not in [f["name"] for t in wanted.everything(store) for f in t["from"]]


def test_endpoints(tmdb, store, tmp_path, monkeypatch):
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    post = lambda path, **d: c.post(path, json=d, headers={"X-Shelfgap": "1"})
    assert c.get("/api/series").json["need_key"] and post("/api/series/check").json == {"need_key": True, "refused": False}
    assert post("/api/series/check", tmdb_key="bad").json["refused"] and c.get("/api/series").json["need_key"]
    assert post("/api/person/follow", id=7, name="Ana", on=True).json["need_key"]
    assert post("/api/series/check", tmdb_key="k").json == {"ok": True}
    for _ in range(100):
        state = c.get("/api/series").json
        if not state["running"]:
            break
        __import__("time").sleep(.05)
    assert state["checked"] and state["error"] is None and len(state["series"]) == 1
    assert post("/api/person/follow", id=7, name="Ana", on=True).json == {"ok": True}
    assert {t["title"] for t in c.get("/api/wanted").json["titles"]} == {"Quest 2", "Other"}
    assert post("/api/person/follow", id=7, on=False).json == {"ok": True}
    assert [t["title"] for t in c.get("/api/wanted").json["titles"]] == ["Quest 2"]
    assert post("/api/unwanted", marks=[]).status_code == 400
