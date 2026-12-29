import pytest

from shelfgap import titles
from shelfgap.app import create_app
from shelfgap.importer import NeedKey, _entry

HEAT = {"id": 949, "title": "Heat", "original_title": "Heat", "release_date": "1995-12-15", "runtime": 170, "imdb_id": "tt0113277", "overview": "A thief.",
        "genres": [{"id": 80, "name": "Crime"}], "vote_average": 7.9, "vote_count": 6000, "poster_path": "/p.jpg", "production_companies": [{"name": "Forward Pass"}],
        "credits": {"cast": [{"name": "Al Pacino", "character": "Hanna"}], "crew": [{"name": "Michael Mann", "job": "Director"}, {"name": "Michael Mann", "job": "Writer"}]},
        "release_dates": {"results": [{"iso_3166_1": "US", "release_dates": [{"certification": ""}, {"certification": "R"}]}]}}
SHOW = {"id": 949, "name": "Other Show", "original_name": "Other Show", "first_air_date": "2008-01-20", "number_of_seasons": 5, "number_of_episodes": 62,
        "created_by": [{"name": "Vince"}], "networks": [{"name": "AMC"}], "external_ids": {"imdb_id": "tt0903747"},
        "aggregate_credits": {"cast": [{"name": "Bryan", "roles": [{"character": "Walter"}]}], "crew": []}, "content_ratings": {"results": [{"iso_3166_1": "US", "rating": "TV-MA"}]}}


@pytest.fixture
def tmdb(monkeypatch):
    calls = []

    def get(path, key, **params):
        calls.append(path)
        if key != "k":
            raise NeedKey
        answers = {"movie/949": HEAT, "tv/949": SHOW, "find/tt0113277": {"movie_results": [{"id": 949}]}, "find/tt0903747": {"movie_results": [], "tv_results": [{"id": 949}]},
                   "find/tt0959621": {"tv_episode_results": [{"show_id": 949, "name": "Pilot"}]}, "find/tt9999999": {},
                   "search/movie": {"results": [{"id": 1, "title": "Heat Wave", "release_date": "1995-01-01", "popularity": 99}, {"id": 949, "title": "Heat", "release_date": "1995-12-15"}]
                                    if "primary_release_year" not in params or params["primary_release_year"] == 1995 else []},
                   "search/tv": {"results": []}}
        if path not in answers:
            raise ValueError("nothing there")
        return answers[path]
    monkeypatch.setattr(titles, "tmdb_get", get)
    return calls


def test_by_number(tmdb):
    d = titles.look_up(_entry("Heat", 1995, None, "949", "movie"), [], "k")
    assert d["sure"] and d["title"] == "Heat" and d["certificate"] == "R" and d["makers"] == ["Michael Mann"] and d["cast"][0]["role"] == "Hanna"
    assert tmdb == ["movie/949"] and d["owned"] is None
    # The same number is a movie and a show. Without a kind, the title decides.
    assert titles.look_up(_entry("Other Show", None, None, "949"), [], "k")["type"] == "show"


def test_by_imdb_only(tmdb):
    assert titles.look_up(_entry(imdb="tt0113277"), [], "k")["title"] == "Heat"
    show = titles.look_up(_entry(imdb="tt0903747"), [], "k")
    assert (show["type"], show["seasons"], show["makers"], show["certificate"], show["cast"]) == ("show", 5, ["Vince"], "TV-MA", [{"name": "Bryan", "role": "Walter"}])
    assert titles.look_up(_entry(imdb="tt0959621", kind="episode"), [], "k")["episode"] == "Pilot"
    assert titles.look_up(_entry(imdb="tt9999999"), [], "k") == {"found": False}


def test_by_name(tmdb):
    for year in (1995, 1996, None):
        d = titles.look_up(_entry("Heat", year), [], "k")
        assert d["title"] == "Heat" and not d["sure"]
    assert not titles.look_up(_entry("Nothing Like It", 1950), [], "k")["found"]


def test_owned_after_all(tmdb):
    mine = [{"key": 5, "type": "movie", "title": "Heat (Director's)", "original": "", "year": 1995, "section": 1, "imdb": "tt0113277", "tmdb": None}]
    assert titles.look_up(_entry("Heat", 1995), mine, "k")["owned"] == 5


def test_endpoint(tmdb, tmp_path):
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    ask = lambda **d: c.post("/api/title", json=d, headers={"X-Shelfgap": "1"}).json
    assert ask(title="Heat", imdb="tt0113277") == {"need_key": True, "refused": False}
    assert ask(title="Heat", imdb="tt0113277", tmdb_key="bad")["refused"]
    assert ask(title="Heat", imdb="tt0113277", tmdb_key="k")["title"] == "Heat"
    assert ask(tmdb=949, kind="movie", year="x")["found"]
    assert ask(title="Heat", tmdb="../949", imdb="tt1/../x")["sure"] is False


def test_covers(tmdb, tmp_path, monkeypatch):
    app = create_app(str(tmp_path), "http://localhost:1", "", "", 0)
    c = app.test_client()
    ask = lambda refs: c.post("/api/covers", json={"titles": refs}, headers={"X-Shelfgap": "1"}).json
    refs = [{"title": "Heat", "year": 1995, "tmdb": "949", "kind": "movie"}, {"title": "Nothing Like It", "year": 1950}, {"imdb": "tt0959621", "title": "Pilot"}]
    assert ask(refs) == {"covers": [None] * 3, "stopped": True}
    c.post("/api/title", json={"tmdb": 949, "kind": "movie", "tmdb_key": "k"}, headers={"X-Shelfgap": "1"})
    assert ask(refs) == {"covers": ["/p.jpg", "", ""], "stopped": False}
    # Kept, so nothing is asked twice, even if there was no cover.
    tmdb.clear()
    assert ask(refs)["covers"] == ["/p.jpg", "", ""] and tmdb == []
    # What was found before TMDB stopped answering still counts.
    def down(*_, **__):
        raise titles.PlexError("TMDB answered with an error (429).")
    monkeypatch.setattr(titles, "tmdb_get", down)
    assert ask([*refs, {"title": "New", "year": 2000}]) == {"covers": ["/p.jpg", "", "", None], "stopped": True}
    assert c.post("/api/covers", json={"titles": [{}] * 13}, headers={"X-Shelfgap": "1"}).status_code == 400
