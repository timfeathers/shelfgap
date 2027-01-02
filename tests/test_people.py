import pytest

from shelfgap import people
from shelfgap.importer import NeedKey

ITEMS = [{"key": k, "type": "movie", "title": t, "original": "", "year": y, "section": 1, "imdb": None, "tmdb": m}
         for k, t, y, m in ((1, "Owned One", 2000, "11"), (2, "No Number", 2004, None), (3, "Twin", 2010, "33"))]


def film(n, title, date="2001-05-01", votes=500, **more):
    return {"id": n, "title": title, "original_title": title, "release_date": date, "vote_count": votes, "vote_average": 7, "genre_ids": [18], **more}


@pytest.fixture
def tmdb(monkeypatch):
    calls = []

    def get(path, key, **params):
        calls.append(path)
        if not key:
            raise NeedKey
        return {"movie/11/credits": {"cast": [{"id": 7, "name": "Ana Bél"}], "crew": []},
                "search/person": {"results": [{"id": 8, "name": "Ana Bel", "popularity": 1}, {"id": 9, "name": "Ana Bel", "popularity": 5}]},
                "person/7/movie_credits": {
                    "cast": [film(11, "Owned One", character="Eve"), film(12, "Wanted", character="Kay"), film(13, "Talk", character="Self"),
                             film(14, "Later", "2031-01-01", character="X"), film(15, "Tiny", votes=2, character="Y"), film(16, "Nature", genre_ids=[99], character="Voice"),
                             film(17, "No Number", "2005-01-01", character="Z"), film(18, "Twin", "2010-02-02", character="T"), film(19, "Undated", "", character="U")],
                    "crew": [film(12, "Wanted", job="Director"), film(20, "Grip Film", job="Grip"), film(21, "Money", job="Producer")]},
                "person/9/movie_credits": {"cast": [], "crew": []}}[path]
    monkeypatch.setattr(people, "tmdb_get", get)
    return calls


def test_not_owned(tmdb):
    out = people.filmography("Ana Bel", ITEMS[:1], ITEMS, "k", "2026-12-29")
    films = {f["title"]: f for f in out["movies"]}
    assert out["sure"] and out["person"] == 7 and "search/person" not in tmdb
    assert "Owned One" not in films and "Grip Film" not in films
    assert {t for t, f in films.items() if f["main"]} == {"Wanted", "No Number", "Twin"}
    assert films["Wanted"]["roles"] == ["Actor", "Director"] and films["Wanted"]["part"] == "Kay"
    # Same name a year apart: maybe the same film, unless TMDB numbers say otherwise.
    assert films["No Number"]["maybe"] == 2 and films["Twin"]["maybe"] is None


def test_by_name_only(tmdb):
    out = people.filmography("Ana Bel", ITEMS[1:2], ITEMS, "k", "2026-12-29")
    assert out["person"] == 9 and not out["sure"]
    with pytest.raises(NeedKey):
        people.filmography("Ana Bel", ITEMS, ITEMS, None)


@pytest.mark.parametrize("text, found", [
    ("Mara Voss\nTeo de la Cruz\nÉlodie Marchand (1928-2019)\nPrince\n", ["Mara Voss", "Teo de la Cruz", "Élodie Marchand", "Prince"]),
    ("Mara Voss, Teo Lindqvist; F.W. Brandt", ["Mara Voss", "Teo Lindqvist", "F.W. Brandt"]),
    ("Voss, Mara\nLindqvist, Teo", ["Mara Voss", "Teo Lindqvist"]),
    ("Position,Const,Created,Name,Known For\n1,nm0000001,2020-01-01,Mara Voss,Amber Harbor\n2,nm0000002,2020-01-01,Teo Lindqvist,X", ["Mara Voss", "Teo Lindqvist"]),
    ("Best Directors\n50 names\n" + "".join(f"{n}. {name}\nDirector\nAmber Harbor (1972)\n{name} was born in a small town, and made films there for many years.\n"
                                           for n, name in enumerate(("Mara Voss", "Teo Lindqvist", "Ko Arai"), 1)), ["Mara Voss", "Teo Lindqvist", "Ko Arai"])])
def test_names(text, found):
    got, sure = people.names(text)
    assert [n["name"] for n in got] == found and sure
    assert ([n["imdb"] for n in got][:2] == ["nm0000001", "nm0000002"]) == ("Const" in text)


def test_names_between_other_lines():
    got, sure = people.names("Mara Voss\nDirector\nAmber Harbor\nShe was born in a small town, and made many films there.\n7.9\nTeo Lindqvist\nDirector\nHe left school early, and never went back.")
    assert not sure and [n["name"] for n in got] == ["Mara Voss", "Amber Harbor", "Teo Lindqvist"]  # TMDB knows which of them direct


@pytest.fixture
def more(monkeypatch):
    who = lambda n, name, job="Directing", popular=1: {"id": n, "name": name, "known_for_department": job, "popularity": popular, "known_for": [{"title": "Amber Harbor"}]}  # noqa: E731
    answers = {"movie/11/credits": {"cast": [{"id": 5, "name": "Mara Voss"}], "crew": [{"id": 6, "name": "Mara Voss", "job": "Writer"}, {"id": 7, "name": "Mara Voss", "job": "Director"}]},
               "find/nm0000009": {"person_results": [who(9, "Someone Else")]}, "find/nm0000008": {"person_results": []},
               "person/7/movie_credits": {"cast": [film(40, "Acted", character="Eve")], "crew": [
                   film(33, "Twin", "2010-02-02", job="Director"), film(12, "Wanted", job="Director"), film(11, "Owned One", "2000-01-01", votes=3, job="Director"), film(15, "Tiny", votes=2, job="Director"),
                   film(16, "Nature", "1999-01-01", genre_ids=[99], job="Director"), film(14, "Later", "2999-01-01", job="Director"), film(22, "Written", job="Writer"), film(12, "Wanted", job="Director")]},
               "person/5/movie_credits": {"cast": [film(40, "Acted", character="Eve"), film(41, "Talk", character="Self - Guest"), film(42, "Crowd", character="Woman (uncredited)")], "crew": []}}
    found = {"Mara Voss": [who(3, "Mara Voss", "Acting", 99), who(4, "Mara Voss")], "Mara Vos": [who(4, "Mara Voss")], "Voss Mara": [who(4, "Mara Voss")], "Amber Harbor": [who(8, "Amber Harbor", "Acting")]}

    def get(path, key, **params):
        if not key:
            raise NeedKey
        return {"results": found.get(params["query"], [])} if path == "search/person" else answers[path]
    monkeypatch.setattr(people, "tmdb_get", get)


def test_who_is_meant(more):
    who = lambda *args, **more: (people.identify(*args, key="k", **more) or {}).get("person")  # noqa: E731
    assert (who("Mara Voss", "director", ITEMS[:1]), who("Mara Voss", "actor", ITEMS[:1])) == (7, 5)  # the one of the movie you own
    assert (who("Mara Voss", "director", []), who("Mara Voss", "actor", [])) == (4, 3)
    assert who("X", "director", [], imdb="nm0000009") == 9 and who("Mara Voss", "director", [], imdb="nm0000008") == 4
    assert who("Voss Mara", "director", [], strict=True) == 4 and who("Mara Vos", "director", []) == 4
    assert who("Mara Vos", "director", [], strict=True) is who("Amber Harbor", "director", [], strict=True) is who("Nobody", "director", []) is None


def test_works(more):
    titles = lambda *args: [e["title"] for e in people.works(*args, ITEMS, "k", "2026-12-29")]  # noqa: E731
    assert titles(7, "director") == ["Nature", "Owned One", "Wanted", "Twin"]  # a little-known one only if you own it
    assert titles(5, "actor") == ["Acted"]


def test_lists_of_people(tmp_path, more, monkeypatch):
    from shelfgap.app import create_app
    from shelfgap.filters import Filters
    from shelfgap.store import Store
    monkeypatch.setattr("shelfgap.app.Plex", lambda *a: object())
    monkeypatch.setattr(Filters, "credited", lambda self, role: {"Mara Voss": {1, 3}, "Teo Lindqvist": {2}})
    store = Store(str(tmp_path))
    store.replace_library([{"id": 1, "title": "Movies", "type": "movie"}], [{**i, "sort_title": i["title"], "tvdb": None, "minutes": 90, "rating": 7, "added": 1, "genres": "[]", "watched": 0, "episodes": 0, "resolution": "1080"} for i in ITEMS])
    client = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()

    def call(method, url, data=None, code=200):
        r = client.open(url, method=method, json=data, headers={"X-Shelfgap": "1"})
        assert r.status_code == code, r.get_data(as_text=True)
        return r.get_json()
    call("POST", "/api/charts", {"name": "Best", "rows": [{"title": "Twin", "year": 2010, "tmdb": "33", "kind": "movie"}]})
    assert call("POST", "/api/people/list", {"role": "director", "name": "Mara Voss"})["need_key"]
    store.set("tmdb_key", "k")
    made = call("POST", "/api/people/list", {"role": "director", "name": "Mara Voss"})
    assert (made["count"], made["have"], made["updated"]) == (4, 2, False)
    kept = {c["id"]: c for c in call("GET", "/api/charts")["charts"]}[made["id"]]
    assert (kept["name"], kept["folder"], kept["person"], kept["ranked"]) == ("Mara Voss", "Directors", "director 7", False)
    # Again: the same list, with its new name and folder, and what was settled by hand.
    call("POST", f"/api/charts/{made['id']}/settle", {"n": 2, "key": 2, "no": []})
    call("PATCH", f"/api/charts/{made['id']}", {"name": "Mara", "folder": "Mine"})
    again = call("POST", "/api/people/list", {"role": "director", "name": "Mara Voss", "person": 7})
    assert again == {"id": made["id"], "name": "Mara", "updated": True, "count": 4, "have": 3}
    assert call("POST", "/api/people/list", {"role": "actor", "name": "Mara Voss"})["id"] != made["id"]
    # Filmographies say nothing about what is good, so they don't count.
    assert call("GET", "/api/people?role=director")["people"] == [["Mara Voss", 2, 1], ["Teo Lindqvist", 1, 0]]
    assert [t["title"] for t in call("POST", "/api/ranking", {})["titles"]] == ["Twin"]
    assert call("POST", "/api/people/find", {"role": "director", "sure": False, "names": [{"name": "Mara Voss"}, {"name": "Amber Harbor"}]})["people"][1] is None
    call("POST", "/api/people/list", {"role": "director", "name": "Nobody"}, 400)
    call("GET", "/api/people?role=grip", code=400)


def test_search(more):
    found = people.search("Mara Voss", "director", "k")
    assert [p["person"] for p in found] == [4, 3] and found[0]["known"] == ["Amber Harbor"]
    assert [p["person"] for p in people.search("Mara Voss", "actor", "k")] == [3, 4] and people.search("Nobody", "actor", "k") == []
