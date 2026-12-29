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
