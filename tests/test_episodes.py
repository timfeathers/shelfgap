import json
from datetime import datetime, timezone

import pytest

from shelfgap import episodes
from shelfgap.episodes import TVmaze, compare, refresh, report
from shelfgap.store import Store

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


def ep(s, n, title, day, stamp=None):
    return [s, n, title, day, stamp if stamp is not None else (day + "T20:00:00+00:00" if day else "")]


GUIDE = [ep(1, 1, "Pilot", "2025-01-01"), ep(1, 2, "Two", "2025-01-08"), ep(1, 3, "Three", "2025-01-15"),
         ep(2, 1, "Back", "2026-12-01"), ep(2, 2, "Tonight", "2026-12-29"), ep(2, 3, "Later", "2027-01-05"), ep(2, 4, "TBA", "")]


def codes(rows):
    return [(r["season"], r["number"]) for r in rows]


def test_new_and_gaps():
    r = compare([(1, 1, "Pilot", ""), (1, 3, "Three", "")], GUIDE, NOW)
    assert codes(r["new"]) == [(2, 1)] and codes(r["gaps"]) == [(1, 2)]
    assert codes([r["next"]]) == [(2, 2)] and not r["odd"]          # airs tonight, so not missing yet
    r = compare([(1, 1, "x", ""), (1, 2, "x", ""), (1, 3, "x", ""), (2, 1, "x", "")], GUIDE, NOW)
    assert r["new"] == r["gaps"] == []
    assert codes(compare([], GUIDE, NOW)["new"]) == [(1, 1), (1, 2), (1, 3), (2, 1)]
    assert compare([(0, 1, "Special", "")], [], NOW) == {"new": [], "gaps": [], "next": None, "odd": False}


def test_other_numbering():
    # Same titles in another order.
    assert compare([(1, 11, "Pilot", ""), (1, 12, "Two", ""), (1, 13, "Three", ""), (1, 14, "Back", "")], GUIDE, NOW)["gaps"] == []
    # Same air dates with other numbers and titles.
    r = compare([(9, n, f"Folge {n}", d) for n, d in enumerate(("2025-01-01", "2025-01-08", "2025-01-15", "2026-12-01"), 1)], GUIDE, NOW)
    assert r["new"] == r["gaps"] == [] and r["odd"]
    # A season released in one day: owning one episode must not hide the rest.
    drop = [ep(1, n, f"Episode {n}", "2026-01-01") for n in range(1, 5)]
    assert codes(compare([(1, 1, "Episode 1", "2026-01-01")], drop, NOW)["new"]) == [(1, 2), (1, 3), (1, 4)]


class Fake:
    """Stands in for TVmaze's web server."""

    def __init__(self):
        self.calls, self.changed, self.busy = [], {}, 0
        self.shows = {10: "Fargo", 20: "Firefly"}
        self.guides = {10: GUIDE, 20: [ep(1, 1, "Serenity", "2002-09-20")]}

    def get(self, url, params, timeout, allow_redirects):
        path = url.replace(episodes.API, "")
        self.calls.append(path)

        class R:
            status_code, headers, data = 200, {}, None

            def json(self):
                return json.loads(json.dumps(self.data))
        r = R()
        if self.busy:
            self.busy -= 1
            r.status_code = 429
        elif path == "/lookup/shows":
            if params.get("thetvdb") == "t10":
                r.status_code, r.headers = 301, {"Location": "https://api.tvmaze.com/shows/10"}
            else:
                r.status_code = 404
        elif path == "/search/shows":
            r.data = [{"show": {"id": 99, "name": "Firefly", "premiered": "2010-01-01"}},
                      {"show": {"id": 20, "name": "Firefly", "premiered": "2002-09-20"}}] if params["q"] == "Firefly" else []
        elif path == "/updates/shows":
            r.data = {str(k): v for k, v in self.changed.items()}
        else:
            n = int(path.split("/")[-1])
            r.data = {"id": n, "status": "Running", "url": "https://www.tvmaze.com/shows/1", "updated": 100, "_embedded": {"episodes": [
                dict(season=e[0], number=e[1], name=e[2], airdate=e[3], airstamp=e[4]) for e in self.guides[n]]}}
        return r


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = Store(str(tmp_path))
    base = dict(type="show", section=1, minutes=1, rating=None, added=0, genres="[]", watched=0, episodes=1, resolution=None,
                imdb=None, tmdb=None, original="")
    rows = [(1, "Fargo", 2014, "t10"), (2, "Firefly", 2002, "gone"), (3, "Home videos", 2020, None), (4, "Fargo", 2014, "t10")]
    store.replace_library([], [dict(base, key=k, title=t, sort_title=t, year=y, tvdb=i) for k, t, y, i in rows])
    store.replace_owned([(1, 1, 1, "Pilot", ""), (4, 1, 2, "Two", ""), (2, 1, 1, "Serenity", "")])
    api, web = TVmaze(pause=0), Fake()
    monkeypatch.setattr(api.http, "get", web.get)
    return store, api, web


def test_refresh_and_report(setup):
    store, api, web = setup
    web.busy = 2                                        # "slow down" twice, then fine
    refresh(store, api)
    r = report(store)
    assert [s["title"] for s in r["shows"]] == ["Fargo"]  # two copies of Fargo count together
    assert codes(r["shows"][0]["new"])[:2] == [(1, 3), (2, 1)] and r["compared"] == 2
    assert [u["title"] for u in r["unmatched"]] == ["Home videos"]
    web.calls.clear()
    refresh(store, api)
    assert web.calls == ["/updates/shows"]              # nothing changed, nothing fetched
    web.calls.clear()
    web.changed = {10: 101, 555: 101}
    refresh(store, api)
    assert web.calls == ["/updates/shows", "/shows/10", "/shows/10"]
    store.set_ignored(1, True)
    store.set_ignored(1, True)
    assert report(store)["shows"][0]["ignored"]
    store.set_ignored(1, False)
    assert not report(store)["shows"][0]["ignored"]


def test_progress_survives_an_outage(setup, monkeypatch):
    store, api, web = setup
    real = api.guide
    monkeypatch.setattr(api, "guide", lambda n: (_ for _ in ()).throw(episodes.GuideError("down")) if n == 20 else real(n))
    with pytest.raises(episodes.GuideError):
        refresh(store, api)
    done = set(store.guides())
    assert done and 2 not in done and store.get("guide_checked") is None
