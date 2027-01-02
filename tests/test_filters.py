"""Filters and people, against the disposable Plex server of test_app.py. It adds a cast to a few titles."""
import os
import time

import pytest
from plexapi.utils import joinArgs

from shelfgap.app import create_app
from shelfgap.filters import Filters
from shelfgap.plex import Plex

URL = os.environ.get("PLEX_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="PLEX_TEST_URL is not set")
H = {"X-Shelfgap": "1"}
KIND = {"movie": 1, "show": 2, "episode": 4}


@pytest.fixture(scope="module")
def cast(tmp_path_factory):
    """Movies 0-7 each have 12 actors; Actor 7 is in all of them but is billed first in only one."""
    app = create_app(str(tmp_path_factory.mktemp("f")), URL, "", "", 0)
    app.sync()
    plex = Plex(URL, "", "test")
    _, items, _ = plex.read_library()
    movies = [i for i in items if i["type"] == "movie"]
    shows = [i for i in items if i["type"] == "show" and i["episodes"] > 1]

    def tag(key, kind, section, **fields):
        args = {"type": KIND[kind], "id": key}
        for field, names in fields.items():
            args.update({f"{field}[{n}].tag.tag": name for n, name in enumerate(names)}, **{f"{field}.locked": 1})
        plex.call(f"/library/sections/{section}/all" + joinArgs(args), "put")
    for n, m in enumerate(movies[:8]):
        tag(m["key"], "movie", m["section"], actor=[f"Actor {k}" for k in range(n, n + 12)], director=["Zed Both" if n % 2 else "Bo Reyes"],
            studio=[], country=["France" if n % 3 else "Japan"])
    tag(movies[2]["key"], "movie", movies[2]["section"], actor=[f"Actor {k}" for k in range(2, 14)] + ["Zed Both"])
    first, guest = shows[0], shows[1]
    tag(first["key"], "show", first["section"], actor=["Zed Both"])
    episode = plex.season(plex.details(guest["key"])["seasons"][0]["key"])[0]
    tag(episode["key"], "episode", guest["section"], director=["Zed Both"])
    plex.call(f"/library/sections/{movies[0]['section']}/all" + joinArgs({"type": 1, "id": movies[0]["key"], "studio.value": "Smith, Jones & Co", "studio.locked": 1}), "put")
    time.sleep(1)
    return {"app": app, "movies": [m["key"] for m in movies], "first": first["key"], "guest": guest["key"], "plex": plex}


def ask(cast, method, url, data=None, code=200):
    r = cast["app"].test_client().open(url, method=method, json=data, headers=H)
    assert r.status_code == code, r.get_data(as_text=True)
    return r.get_json()


def find(cast, *conditions):
    out = []
    for field, titles, no in conditions:
        ids = []
        for t in titles:
            ids += next(v["ids"] for v in ask(cast, "GET", f"/api/filters/{field}?q={t.replace('&', '%26')}")["values"] if v["title"] == t)
        out.append({"field": field, "ids": ids, "not": no})
    r = ask(cast, "POST", "/api/filter", {"conditions": out})
    return (None if r["keys"] is None else set(r["keys"])), set(r["without"])


def test_fields(cast):
    fields = {f["field"]: f for f in ask(cast, "GET", "/api/filters")["fields"]}
    assert {"actor", "director", "writer", "studio", "country", "contentRating", "resolution", "audioLanguage", "network"} <= set(fields)
    assert fields["resolution"]["types"] == ["movie", "show"] and "unwatched" not in fields
    ask(cast, "GET", "/api/filters/nonsense", code=400)


def test_combining(cast):
    m = cast["movies"]
    # Actor 7 is far down most casts, so Plex's own list of actors leaves them out.
    assert find(cast, ("actor", ["Actor 11"], False))[0] == set(m[:8])
    assert find(cast, ("actor", ["Actor 0", "Actor 18"], False))[0] == {m[0], m[7]}
    assert find(cast, ("actor", ["Actor 11"], False), ("director", ["Bo Reyes"], False))[0] == {m[0], m[2], m[4], m[6]}
    keys, without = find(cast, ("actor", ["Actor 11"], False), ("country", ["Japan"], True))
    assert keys - without == {m[1], m[2], m[4], m[5], m[7]}
    assert find(cast, ("country", ["Japan"], True))[0] is None
    assert find(cast, ("studio", ["Smith, Jones & Co"], False))[0] == {m[0]}
    ask(cast, "POST", "/api/filter", {"conditions": [{"field": "actor", "ids": []}]}, 400)


def test_person_has_every_role(cast):
    """Movies, a show they act in, and a show with one episode they directed."""
    m = cast["movies"]
    d = ask(cast, "GET", f"/api/details/{m[1]}")
    who = d["directors"][0]
    roles = ask(cast, "POST", "/api/person", {"name": who["name"], "known": [["director", who["id"]]]})["roles"]
    assert set(roles["actor"]) == {m[2], cast["first"]}
    assert set(roles["director"]) == {m[1], m[3], m[5], m[7], cast["guest"]}
    # Every credit in the details leads back to that title.
    for role in ask(cast, "GET", f"/api/details/{m[4]}")["cast"]:
        assert m[4] in ask(cast, "POST", "/api/person", {"name": role["name"], "known": [["actor", role["id"]]]})["roles"]["actor"]
    assert "anything" in ask(cast, "POST", "/api/person", {"name": "Nobody Atall"}, 502)["error"]


def test_paging(cast, monkeypatch):
    monkeypatch.setattr("shelfgap.plex.PAGE", 3)
    f = Filters(cast["plex"])
    everyone = f.matching("contentRating", "None")
    assert set(cast["movies"]) <= everyone


def test_a_change_to_a_list_keeps_what_is_known_about_people(cast):
    asked, plex = [], Plex(URL, "", "test")
    call = plex.call
    plex.call = lambda path, *a, **k: (asked.append(path), call(path, *a, **k))[1]
    f = Filters(plex)
    f.warm()
    first = f.person("Zed Both")
    f.values("collection")
    asked.clear()
    f.forget("collection")
    assert f.person("Zed Both") == first and all("search" in a for a in asked)
    asked.clear()
    f.values("collection")
    assert asked


def test_directors_and_actors_of_your_movies(cast):
    m = cast["movies"]
    found = cast["plex"].credited(next(i["section"] for i in cast["plex"].read_library()[1] if i["key"] == m[0]), "director")
    assert {m[0], m[2], m[4], m[6]} <= found["Bo Reyes"] and not found["Bo Reyes"] & found["Zed Both"]
    rows = {name: owned for name, owned, _ in ask(cast, "GET", "/api/people?role=actor")["people"]}
    assert rows["Actor 2"] >= 1
