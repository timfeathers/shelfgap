from shelfgap import naming


def item(key, title, year, type="movie", trouble=""):
    return dict(key=key, title=title, year=year, type=type, original="", trouble=trouble, section=1)


def file(item, path, entry=None, version=0, resolution="1080"):
    return dict(item=item, path=path, entry=entry or item, version=version, resolution=resolution, size=1, section=1)


ROOTS = ["/m/Movies", "/m/TV"]


def movies(*files, title="Heat", year=1995):
    r = naming.report([item(1, title, year)], [file(1, "/m/Movies/" + p, 1, v) for v, p in enumerate(files)], [], ROOTS)
    return [(x["state"], [(y["want"].removeprefix("/m/Movies/"), y["why"]) for y in x["rows"]]) for x in r]


def test_movies():
    for fine in ("Heat (1995)/Heat (1995).mkv", "Heat (1995).mkv", "heat (1995)/heat (1995) {imdb-tt0113277}.mkv", "Heat (1995)/Heat (1995) [1080p BluRay].mkv", "Heat (1995)/Heat (1995) - 4K.mkv", "Crime/Heat (1995)/Heat (1995).mkv"):
        assert movies(fine) == [], fine
    assert movies("Heat.mkv") == [("worth", [("Heat (1995)/Heat (1995).mkv", ["no year"])])]
    assert movies("Heat/Heat.mkv") == [("worth", [("Heat (1995)/Heat (1995).mkv", ["no year"])])]
    assert movies("Heat.1995.1080p.BluRay.x264-GRP/heat.1995.1080p-grp.mkv") == [("style", [("Heat (1995)/Heat (1995).mkv", ["written another way"])])]
    assert movies("Heat 1995 {edition-Director's Cut}.mkv") == [("style", [("Heat (1995)/Heat (1995) {edition-Director's Cut}.mkv", ["written another way"])])]
    assert movies("Out.2019.mkv", title="Out: What/Now?", year=2019) == [("style", [("Out - What-Now (2019)/Out - What-Now (2019).mkv", ["written another way"])])]
    for name in ("Blade.Runner.2049", "Blade Runner 2049", "Blade.Runner.2049.1920x1080"):  # the title has a year, and it isn't the movie's
        assert movies(name + ".mkv", title="Blade Runner 2049", year=2017) == [("worth", [("Blade Runner 2049 (2017)/Blade Runner 2049 (2017).mkv", ["no year"])])], name
    assert movies("Blade.Runner.2049.2017.1080p.mkv", title="Blade Runner 2049", year=2017)[0][0] == "style"
    two = movies("Heat/a.mkv", "Heat/b.mkv")[0][1]
    assert [w for w, _ in two] == ["Heat (1995)/Heat (1995) - 1080p.mkv", "Heat (1995)/Heat (1995) - 1080p - version 2.mkv"]  # never the same name twice
    assert movies("1917 (2019)/1917 (2019).mkv", title="1917", year=2019) == []
    assert movies("1917.mkv", title="1917", year=2019)[0][0] == "worth"
    r = naming.report([item(1, "Alien", 1979)], [file(1, "/m/Movies/Vertigo (1958).mkv")], [], ROOTS)
    assert r[0]["state"] == "match" and r[0]["rows"] == []
    assert naming.report([item(1, "Alien", 1979, trouble="own")], [file(1, "/m/Movies/x.mkv")], [], ROOTS) == []


EPS = [dict(key=100 + n, show=1, season=1, number=n, title=t, aired=f"2005-01-0{n}") for n, t in enumerate(["Rose", "The End", "Episode 3"], 1)] + [dict(key=200, show=1, season=0, number=1, title="Extra", aired="")]


def shows(*files, title="Some Show (2005)", guide=None):
    r = naming.report([item(1, title, 2005, "show")], [file(1, "/m/TV/" + p, e) for e, p in files], EPS, ROOTS, guides={1: guide or {}})
    return [(x["state"], x["why"], [y["want"].removeprefix("/m/TV/") for y in x["rows"]]) for x in r]


def test_shows():
    for fine in ("Some Show (2005)/Season 01/Some Show (2005) - S01E01 - Rose.mkv", "Some Show (2005)/Season 1/Some Show - s01e01.mkv", "Some Show (2005) {tvdb-1}/Season 01/Some Show (2005) - S01E01 - Rose [1080p].mkv",
                 "Sci-Fi/Some Show (2005)/Season 01/Some Show (2005) - S01E01.mkv", "Some Show (2005)/Season 01/Some Show (2005) - 2005-01-01 - Rose.mkv"):
        assert shows((101, fine)) == [], fine
    good = "Some Show (2005)/Season 01/Some Show (2005) - S01E01 - Rose.mkv"
    assert shows((101, "Some Show/Season 01/Some Show - S01E01 - Rose.mkv")) == [("worth", ["no year in the show's folder"], ["Some Show (2005)/Season 01/Some Show - S01E01 - Rose.mkv"])]
    assert shows((101, "Some Show/S01/01.mkv"))[0][2] == [good]
    assert shows((101, "Some Show/01 Rose.mkv")) == [("worth", ["no year in the show's folder", "no season folder", "no S01E01 in the name"], [good])]
    assert shows((101, "some.show.s01e01.mkv"))[0][2] == [good]
    assert shows((101, "Some Show (2005)/Season 01/some.show.s01e01.1080p.mkv")) == [("style", ["written another way"], [good])]
    assert shows((101, "Some Show (2005)/Season 01/Some Show - S01E02.mkv")) == [("worth", ["another number than Plex shows"], [good])]
    assert shows((200, "Some Show (2005)/Specials/extra.mkv"))[0][2] == ["Some Show (2005)/Specials/Some Show (2005) - S00E01 - Extra.mkv"]
    # one file with two episodes
    assert shows((101, "Some Show (2005)/Season 01/a.s01e01e02.mkv"), (102, "Some Show (2005)/Season 01/a.s01e01e02.mkv"))[0][2] == ["Some Show (2005)/Season 01/Some Show (2005) - S01E01-E02 - Rose & The End.mkv"]
    assert shows((103, "Some Show (2005)/Season 01/x.mkv"))[0][2] == ["Some Show (2005)/Season 01/Some Show (2005) - S01E03.mkv"]
    assert shows((103, "Some Show (2005)/Season 01/x.mkv"), guide={(1, 3): "Third"})[0][2] == ["Some Show (2005)/Season 01/Some Show (2005) - S01E03 - Third.mkv"]


def test_the_outermost_folder_of_a_show_is_its_folder():
    good = "Some Show (2005)/Season 01/Some Show (2005) - S01E01 - Rose.mkv"
    for outer in ("Some Show S01-S06 (2005-)", "Some.Show.S01-S06.1080p", "Some Show", "Some Show (2005)", "Some Show Complete Series", "Some Show (2005-2011) Seasons 1-6"):
        for inner in ("Some Show Season 1", "Some.Show.S01.720p-GRP", "Some Show (2005)/Season 01", "DVD rip/Season 1", "Season 01/Some.Show.S01E01.720p"):
            state, _, want = shows((101, f"{outer}/{inner}/some.show.s01e01.mkv"))[0]
            assert want == [good.replace("Season 01", "Season 1") if "Season 1" in inner.split("/") else good], (outer, inner)
    assert shows((101, "Some Show S01-S06 (2005-)/" + good)) == [("worth", ["a folder too many"], [good])]  # as 1.8.0 first left it
    assert shows((101, "Kids/Some Show S01-S02/Some Show S01/x.mkv"))[0][2] == ["Kids/" + good]
    assert shows((101, "Kids/Some Show S01/x.mkv"))[0][2] == ["Kids/" + good]
    assert shows((101, "Another Name/Another.Name.S01/Another.Name.S01E01.mkv"))[0][2] == [good]  # Plex has another title than the files


def test_a_group_folder_with_the_name_of_a_show_stays():
    path = "Some Show (2005)/Season 01/Some Show (2005) - S01E01 - Rose.mkv"
    r = naming.report([item(1, "Some Show", 2005, "show"), item(2, "Some Show After Dark", 2009, "show")],
                      [file(1, "/m/TV/Some Show/" + path, 101), file(2, "/m/TV/Some Show/Some Show After Dark (2009)/Season 01/x.mkv", 900)], EPS, ROOTS)
    assert r == []
    r = naming.report([item(1, "Some Show", 2005, "show"), item(2, "Some Show After Dark", 2009, "show")],
                      [file(1, "/m/TV/Some Show Complete Collection/" + path, 101), file(2, "/m/TV/Some Show Complete Collection/Some Show After Dark (2009)/Season 01/x.mkv", 900)], EPS, ROOTS)
    assert r == []
    assert shows((101, "Some Showcase/" + path)) == [] and shows((101, "Some Show (1978)/" + path)) == []


def test_the_quality():
    for name, said in {"Heat.1995.1080p.BluRay.x264-GRP": "1080p BluRay", "Heat (1995) [2160p WEB-DL HDR]": "2160p WEB-DL HDR", "Heat 1995 4k uhd remux": "4K UHD REMUX", "Heat 1995 Blu-Ray": "BluRay",
                       "Charlotte's Web (2006)": "", "Heat.1995.1080p.WEB.h264": "1080p WEB", "Heat 1920x1080": "", "Dvd Shop (1999)": ""}.items():
        assert " ".join(naming.quality(name)) == said, name
    assert naming.quality("heat", "Heat.720p.HDTV") == ["720p", "HDTV"]

    def keep(kind, year, title, *files, res="1080"):
        r = naming.report([item(1, title, year, kind)], [file(1, p, 1 if kind == "movie" else 101, v, res) for v, p in enumerate(files)], EPS, ROOTS, keep_quality=True)
        want = [x["want"] for x in r[0]["rows"]]
        again = [file(1, p, 1 if kind == "movie" else 101, v, res) for v, p in enumerate(want)]
        assert naming.report([item(1, title, year, kind)], again, EPS, ROOTS) == [], want  # the new name is right by the guide
        return [w.rpartition("/")[2] for w in want]
    assert keep("movie", 1995, "Heat", "/m/Movies/Heat.1995.1080p.BluRay-GRP/heat.1995.mkv") == ["Heat (1995) [1080p BluRay].mkv"]
    assert keep("movie", 1995, "Heat", "/m/Movies/Heat.1995.1080p.BluRay.mkv", "/m/Movies/Heat.1995.mkv") == ["Heat (1995) [BluRay] - 1080p.mkv", "Heat (1995) - 1080p.mkv"]
    assert keep("show", 2005, "Some Show", "/m/TV/Some Show (2005)/Season 01/some.show.s01e01.720p.hdtv.mkv") == ["Some Show (2005) - S01E01 - Rose [720p HDTV].mkv"]


def test_a_movie_in_a_folder_of_several():
    r = naming.report([item(1, "Alien", 1979), item(2, "Aliens", 1986)], [file(1, "/m/Movies/Alien Collection/Alien.1979.mkv"), file(2, "/m/Movies/Alien Collection/Aliens.1986.mkv")], [], ROOTS)
    assert [x["rows"][0]["want"] for x in r] == ["/m/Movies/Alien Collection/Alien (1979)/Alien (1979).mkv", "/m/Movies/Alien Collection/Aliens (1986)/Aliens (1986).mkv"]


def test_nameless():
    one = lambda guide: [(e["key"], e["new"], e["sure"]) for s in naming.nameless([{"key": 1}], EPS, {1: guide}) for e in s["episodes"]]  # noqa: E731
    assert one([[1, 1, "Rose", ""], [1, 2, "The End", ""], [1, 3, "Third", ""]]) == [(103, "Third", True)]
    assert one([[1, 3, "Third", "2005-01-03"]]) == [(103, "Third", True)]
    assert one([[1, 3, "Third", "2005-02-03"]]) == [(103, "Third", False)]
    assert one([[1, 1, "The End", ""], [1, 2, "Third", ""], [1, 3, "Fourth", "2005-01-03"]]) == [(103, "Fourth", False)]  # counts differently
    assert one([[1, 3, "Episode 3", ""]]) == []


def test_a_country_in_the_title():
    assert shows((101, "Some Show (US) (2005)/Season 01/Some Show (US) (2005) - S01E01 - Rose.mkv"), title="Some Show (US)") == []
    assert shows((101, "Some Show/Season 01/x.mkv"), title="Some Show (US)")[0][2] == ["Some Show (US) (2005)/Season 01/Some Show (US) (2005) - S01E01 - Rose.mkv"]


def test_filling_in_names_and_putting_them_back(tmp_path, monkeypatch):
    from shelfgap import plex
    from shelfgap.app import create_app
    from shelfgap.store import Store
    app, store, now, calls = create_app(str(tmp_path), "http://localhost:9", "t", "", 0), Store(str(tmp_path)), {1: "Episode 1", 2: "Episode 2", 3: "Third"}, []
    with store.db() as db:
        db.execute("INSERT INTO items (key,type,title,year,section,original,trouble) VALUES (9,'show','Some Show',2005,1,'','')")
    store.replace_episodes([{"entry": k, "item": 9, "section": 1, "season": 1, "number": k, "title": t, "aired": f"2005-01-0{k}"} for k, t in ((1, "Episode 1"), (2, "Episode 2"), (3, "Episode 3"))])
    store.save_guide(9, {"id": 5, "status": "", "url": "", "updated": 0, "episodes": [[1, k, t, f"2005-01-0{k}", ""] for k, t in ((1, "One"), (2, "Two"), (3, "Three"))]}, 1)
    store.set("files_read", 1)
    monkeypatch.setattr(plex.Plex, "__init__", lambda self, *a: None)
    monkeypatch.setattr(plex.Plex, "folders", lambda self: [("TV", ["/m/TV"])])
    monkeypatch.setattr(plex.Plex, "seasons", lambda self, k: [{"season": 1, "episodes": [{"key": k, "number": k, "title": t} for k, t in now.items()]}])
    monkeypatch.setattr(plex.Plex, "name_episode", lambda self, section, key, title, lock=True: (now.update({key: title}), calls.append((key, title, lock))))
    web = app.test_client()
    post = lambda path, **k: web.post(path, json=k, headers={"X-Shelfgap": "1"}).get_json()  # noqa: E731
    assert web.get("/api/naming").get_json()["reading"]
    store.set("episode_names_read", 1)
    assert [e["new"] for e in web.get("/api/naming").get_json()["episodes"][0]["episodes"]] == ["One", "Two", "Three"] and not calls
    assert post("/api/naming/episodes", keys=[1, 2, 3])["done"] == 2 and calls == [(1, "One", True), (2, "Two", True)]  # the third has a name by now
    now[2] = "My own name"
    assert post("/api/naming/undo")["done"] == 1 and now == {1: "Episode 1", 2: "My own name", 3: "Third"} and not store.named()
