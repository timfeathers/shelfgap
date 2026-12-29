"""What to watch next: where to watch, playlists that refresh by themselves, new episodes to come, and what Plex has wrong."""
import json
import os
import random
import re
import sqlite3
from datetime import datetime, timezone

import pytest

from shelfgap import episodes, importer, mistakes, offers, surprise, titles
from shelfgap.app import create_app
from shelfgap.store import Store

H = {"X-Shelfgap": "1"}


def item(key, title, year=2000, kind="movie", **more):
    return {"key": key, "type": kind, "title": title, "sort_title": title, "year": year, "section": 1, "minutes": 100, "rating": 7.0, "added": key, "genres": "[]",
            "watched": 0, "episodes": None, "resolution": "1080", "imdb": None, "tmdb": None, "tvdb": None, "original": "", **more}


def listed(*rows):
    return [{**i, "genres": json.loads(i["genres"]) if isinstance(i["genres"], str) else i["genres"]} for i in rows]


# --- where to watch ---

PROVIDERS = {"results": {"US": {"link": "https://www.themoviedb.org/movie/5/watch?locale=US", "flatrate": [{"provider_name": "Second", "display_priority": 9}, {"provider_name": "First", "display_priority": 1}],
                                "ads": [{"provider_name": "Free One"}], "free": [{"provider_name": "Free One"}], "buy": [{"provider_name": "Shop"}]}}}


def test_offers():
    got = offers.tidy(PROVIDERS)
    assert got["US"]["stream"] == ["First", "Second"] and got["US"]["free"] == ["Free One"] and got["US"]["rent"] == [] and got["US"]["buy"] == ["Shop"]
    assert offers.tidy(None) == {} == offers.tidy({})


@pytest.fixture
def wanting(tmp_path, monkeypatch):
    store = Store(str(tmp_path))
    store.replace_library([{"id": 1, "title": "Movies", "type": "movie"}], [item(1, "Mine")])
    row = lambda t, **m: {**importer._entry(t, 2001, **m), "got": None, "skip": False, "no": []}  # noqa: E731
    store.saved_put("playlist", 7, "Top", None, [row("By Number", tmdb="5", kind="movie"), row("By Name"), row("Unknown")])
    asked = []

    def get(path, key, **params):
        asked.append(path)
        if path == "search/movie" and params["query"] == "By Name":
            return {"results": [{"id": 6, "title": "By Name", "release_date": "2001-01-01"}]}
        return PROVIDERS if path == "movie/5/watch/providers" else {"results": {}} if "providers" in path else {"results": []}
    monkeypatch.setattr(titles, "tmdb_get", get)
    monkeypatch.setattr("shelfgap.wanted.tmdb_get", get)
    monkeypatch.setattr(importer, "tmdb_get", lambda path, key, **k: {"results": [{"iso_3166_1": "US"}, {"iso_3166_1": "DE"}]})
    return store, asked


def test_looking_up_what_is_wanted(wanting, tmp_path, monkeypatch):
    store, asked = wanting
    offers.refresh(store, "k", "US", pause=0, now=10**9)
    known = store.offers("US")
    assert len(known) == 3 and known["movie:5"]["data"]["stream"] == ["First", "Second"] and "movie/6/watch/providers" in asked
    n = len(asked)
    offers.refresh(store, "k", "US", pause=0, now=10**9 + 9)
    assert len(asked) == n  # nothing is old yet
    offers.refresh(store, "k", "DE", pause=0, now=10**9 + 9)
    assert len(asked) > n and store.offers("DE")["movie:5"]["data"] == {}

    monkeypatch.setattr(offers, "refresh", lambda *a: None)  # it would go on in the background
    app = create_app(str(tmp_path), "http://localhost:1", "", "", 0)
    c = app.test_client()
    assert c.post("/api/where", json={"country": "US"}, headers=H).json["need_key"]
    store.set("tmdb_key", "k")
    r = c.post("/api/where", json={"country": "US", "services": ["First", "First"]}, headers=H).json
    assert (r["country"], r["services"]) == ("US", ["First"])
    got = c.get("/api/wanted").json
    assert next(t for t in got["titles"] if t["tmdb"] == "5")["offers"]["buy"] == ["Shop"] and got["where"]["country"] == "US"
    assert c.get("/api/where/countries").json["countries"] == ["DE", "US"]
    for bad in ({"country": "usa"}, {"services": "First"}, {"services": [1]}):
        assert c.post("/api/where", json=bad, headers=H).status_code == 400


# --- recipes ---

def test_moods_are_the_same_on_the_page():
    js = open(os.path.join(os.path.dirname(__file__), "../shelfgap/static/surprise.js")).read()
    table = js.split("const MOODS = {")[1].split("};")[0]
    found = {k: (json.loads(yes), json.loads(no)) for k, yes, no in re.findall(r'(\w+): \["[^"]+", (\[[^\]]*\]), (\[[^\]]*\])\]', table)}
    assert found == surprise.MOODS


LIB = listed(item(1, "Short Laugh", 1994, genres=["Comedy"], minutes=80, rating=8), item(2, "Long Laugh", 1999, genres=["Comedy"], minutes=150, rating=6.6), item(3, "Seen", 1994, genres=["Comedy"], watched=1),
             item(4, "Dark Laugh", 1994, genres=["Comedy", "Horror"]), item(5, "Bad", 1994, genres=["Comedy"], rating=3), item(6, "Short Laugh", 1994, genres=["Comedy"], minutes=80, rating=8),
             item(7, "A Show", 2005, "show", genres=["Comedy"], minutes=30), item(8, "Empty Show", 2005, "show", genres=["Comedy"], minutes=30))


def test_what_fits():
    fits = lambda **m: {i["key"] for i in surprise.pool("movie", {**surprise.PLAIN, **m}, LIB)}  # noqa: E731
    assert fits() == {1, 2, 4, 6} and fits(moods=["laugh"]) == {1, 2, 6} and fits(length="short") == {1, 6} and fits(length="long") == {2}
    assert fits(decade="1990", unwatched=False, floor=0) == {1, 2, 3, 4, 5, 6} and fits(avoid=["Horror"]) == {1, 2, 6} and fits(want=["Horror"]) == {4} and fits(section="2") == set()
    assert {i["key"] for i in surprise.pool("movie", surprise.PLAIN, LIB, ({1, 2}, {2}))} == {1}


def test_rolling():
    rng, ask = random.Random(1), lambda show, count, unwatched: [{"key": show * 100 + n, "minutes": 30} for n in range(count)] if show == 7 else []
    assert len(surprise.roll({"by": "count", "count": 10}, LIB, ask, rng=rng)) == 3  # one copy of each title
    for lean in ("rated", "fresh", "shelf", "old"):
        assert len(surprise.roll({"by": "count", "count": 2, "lean": lean}, LIB, ask, rng=rng)) == 2
    many = listed(*(item(n, f"M{n}", minutes=90 + n % 40) for n in range(1, 200)))
    assert abs(sum(90 + k % 40 for k in surprise.roll({"hours": 10}, many, ask, rng=rng)) - 600) <= 10
    assert surprise.roll({"what": "show", "by": "count", "count": 4, "run": 2}, LIB, ask, rng=rng) == [700, 701, 702, 703]
    assert surprise.roll({"what": "show", "by": "count", "count": 3, "run": 0}, LIB, ask, rng=rng) in ([700, 701, 702], )
    both = surprise.roll({"what": "both", "by": "count", "count": 4}, LIB, ask, rng=rng)
    assert len(both) == 4 and sum(k >= 700 for k in both) == 2
    assert surprise.roll({"want": ["Western"]}, LIB, ask, rng=rng) == []


def test_when():
    at = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp())  # noqa: E731
    plan = lambda each, day=0, hour=17, zone="UTC": surprise.check_plan({"each": each, "day": day, "hour": hour, "zone": zone})  # noqa: E731
    assert surprise.next_time(plan("day"), at(2027, 3, 1, 16)) == at(2027, 3, 1, 17) and surprise.next_time(plan("day"), at(2027, 3, 1, 17)) == at(2027, 3, 2, 17)
    assert surprise.next_time(plan("week", 4), at(2027, 3, 1, 9)) == at(2027, 3, 5, 17)  # a Friday
    assert surprise.next_time(plan("month", 31), at(2027, 2, 1)) == at(2027, 2, 28, 17)
    # Five in the afternoon stays five in the afternoon when the clocks change.
    assert surprise.next_time(plan("week", 4, 17, "Europe/Berlin"), at(2027, 3, 26, 17)) - surprise.next_time(plan("week", 4, 17, "Europe/Berlin"), at(2027, 3, 20)) == 7 * 86400 - 3600
    for bad in ({"each": "hour", "hour": 1, "zone": "UTC"}, {"each": "day", "hour": 24, "zone": "UTC"}, {"each": "week", "day": 7, "hour": 1, "zone": "UTC"}, {"each": "day", "hour": 1, "zone": "../x"}, {"each": "day"}, "x"):
        with pytest.raises(ValueError):
            surprise.check_plan(bad)
    assert surprise.check_plan(None) is None


# --- episodes to come ---

def test_upcoming(tmp_path):
    store, now = Store(str(tmp_path)), datetime(2027, 1, 10, 12, tzinfo=timezone.utc)
    store.replace_library([], [item(1, "A Show", kind="show"), item(2, "Copy", kind="show"), item(3, "Ignored", kind="show"), item(4, "Unknown", kind="show")])
    ep = lambda s, n, day, stamp="": [s, n, f"E{n}", day, stamp]  # noqa: E731
    eps = [ep(1, 1, "2027-01-01"), ep(1, 2, "2027-01-10", "2027-01-10T20:00:00+00:00"), ep(1, 3, "2027-01-10", "2027-01-10T08:00:00+00:00"), ep(1, 4, "2027-01-17"), ep(1, 5, "2027-01-12"), ep(1, 6, "")]
    for key, number in ((1, 50), (2, 50), (3, 60)):
        store.save_guide(key, {"id": number, "status": "Running", "url": "", "updated": 1, "episodes": eps}, 1)
    store.save_guide(4, None, 1)
    store.replace_owned([(2, 1, 5, "E5", "")])
    store.set_ignored(3, True)
    assert [(e["key"], e["number"]) for e in episodes.upcoming(store, now)] == [(1, 2), (1, 4)]


# --- what Plex has wrong ---

@pytest.mark.parametrize("name,want", [("Heat (1995)", ("Heat", 1995)), ("2001 A Space Odyssey (1968) [1080p]", ("2001 A Space Odyssey", 1968)), ("Blade.Runner.2049.2017.1080p.x264-GRP", ("Blade Runner 2049", 2017)),
                                       ("1917 (2019) {tmdb-530915}", ("1917", 2019)), ("Heat", None), ("Some.Movie.1080p", None), ("2012", None), ("Alien [1979]", ("Alien", 1979)), ("Heat (1995) 2017 remaster", ("Heat", 1995))])
def test_reading_names(name, want):
    assert mistakes.reads(name) == want


@pytest.mark.parametrize("title,year,path,wrong", [
    ("Heat", 1995, "/m/Heat (1995)/Heat (1995).mkv", False), ("Heat", 1986, "/m/Heat (1995)/heat.mkv", True), ("Alien Nation", 1988, "/m/Heat (1995)/Heat (1995).mkv", True),
    ("Amélie", 2001, "/m/Amelie (2001).mkv", False), ("The Thing", 1982, "/m/Thing, The (1982).mkv", False), ("Wonder Woman 1984", 2020, "/m/Wonder Woman 1984.mkv", False), ("Heat", 1995, "/m/movie.mkv", False),
    ("Heat", 1995, "/m/Rubbish.2003/Heat.1995.mkv", False), ("Se7en", 1995, "/m/Seven (1995).mkv", False), ("WALL·E", 2008, "/m/WALL-E (2008).mkv", False), ("Mission: Impossible", 1996, "D:\\Movies\\Mission Impossible (1996)\\a.mkv", False),
    ("Heat", None, "/m/Heat (1995).mkv", False)])
def test_doubts(title, year, path, wrong):
    assert bool(mistakes.doubt(item(1, title, year), [path])) == wrong


def test_shows_and_versions():
    show = item(1, "Fargo", 2014, "show")
    assert not mistakes.doubt(show, ["/tv/Fargo (2014)/Season 01/x"]) and mistakes.doubt(show, ["/tv/Lost (2004)/Season 01/x"])["said"] == "Lost" and not mistakes.doubt(show, ["/tv/Lost/x"])
    # Two different movies that Plex took for versions of one.
    assert mistakes.doubt(item(1, "Heat", 1995), ["/m/Heat (1995).mkv", "/m/Jaws (1975).mkv"])["said"] == "Jaws"


def test_report_and_marking_as_right(tmp_path):
    store = Store(str(tmp_path))
    store.replace_library([], [item(1, "heat.dvdrip", None, trouble="unmatched poster"), item(2, "Jaws", 1975, trouble=""), item(3, "Alien", 1979, trouble="poster"), item(4, "Holiday 2004", 2004, trouble="own"), item(5, "Fine", 1990)])
    store.replace_files("movie", [{"item": k, "section": 1, "path": p, "size": 1, "added": 1, "entry": k, "version": 0, "resolution": ""} for k, p in ((1, "/m/heat.dvdrip.mkv"), (2, "/m/Vertigo (1958).mkv"), (5, "/m/Fine (1990).mkv"))])
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    assert c.post("/api/mistakes/fine", json={"key": 2, "on": True}, headers=H).json["ok"]
    got = {t["key"]: t for t in c.get("/api/mistakes").json["titles"]}
    assert set(got) == {1, 2, 3} and got[1]["unmatched"] and got[1]["poster"] and not got[1]["doubt"] and got[2]["doubt"]["year"] == 1958 and got[2]["fine"] and got[3]["poster"]


def test_an_older_database_reads_the_library_again(tmp_path):
    store = Store(str(tmp_path))
    store.set("synced", 5)
    with sqlite3.connect(store.path) as db:
        db.execute("ALTER TABLE items DROP COLUMN trouble")
    store = Store(str(tmp_path))
    assert store.get("synced") is None
    store.replace_library([], [item(1, "Heat")])
    assert store.for_matching()[0]["trouble"] is None
