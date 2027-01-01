import os
import threading

import pytest

from shelfgap import moving, naming, renamer


def tree(root):
    out = {}
    for folder, _, files in os.walk(root):
        for f in files:
            with open(os.path.join(folder, f)) as x:
                out[os.path.join(folder, f)[len(str(root)):]] = x.read()
    folders = {os.path.join(f, d)[len(str(root)):] for f, ds, _ in os.walk(root) for d in ds}
    return out, folders


@pytest.fixture
def disk(tmp_path, monkeypatch):
    monkeypatch.setattr(renamer, "ROOT", str(tmp_path / "drives"))
    notes = renamer.Notes(str(tmp_path))

    class Disk:
        root = str(tmp_path / "drives")

        def put(self, *paths):
            for p in paths:
                os.makedirs(os.path.dirname(self.root + p), exist_ok=True)
                with open(self.root + p, "w") as f:
                    f.write(p)  # so every file can be told by what is in it

        def plan(self, item, files, episodes=(), library=(), note=""):
            rows = [{"item": 1, "entry": n if item["type"] == "movie" else e["key"], "version": 0, "path": p, "resolution": "1080"} for n, (p, e) in enumerate(zip(files, episodes or [None] * len(files)))]
            report = naming.report([{"key": 1, "original": "", "trouble": "", **item}], rows, episodes, ["/m/films", "/m/tv"])
            r = report[0]
            mine = {p: None for p in files} | {x["path"]: x["want"] for x in r["rows"]} | {p: p for p in r["fine"]}
            return moving.plan(r["rows"], mine, sorted([*files, *library]), ["/m/films", "/m/tv"], self.root, r["state"], note)

        def run(self, plan, batch=1):
            before = tree(self.root)
            assert renamer.run(notes, batch, 1, plan["steps"]) == {"ok": True}
            after = tree(self.root)
            texts = [s[2] for s in plan["steps"] if s[0] == "note"]
            assert sorted([*before[0].values(), *texts]) == sorted(after[0].values())  # nothing is lost
            for old, new in plan["files"]:
                assert after[0][new] == old
            assert renamer.undo(notes, batch, 1) == {"ok": True} and tree(self.root) == before
            return after
    d = Disk()
    d.notes = notes
    os.makedirs(d.root)
    return d


FILM = {"type": "movie", "title": "Heat", "year": 1995}
SHOW = {"type": "show", "title": "Night Harbour", "year": 2005}


def eps(*spots):
    return [{"key": 100 + n, "season": s, "number": e, "title": t, "aired": ""} for n, (s, e, t) in enumerate(spots)]


def test_a_movie_folder_goes_as_a_whole(disk):
    disk.put("/m/films/heat/heat.mkv", "/m/films/heat/heat.en.srt", "/m/films/heat/poster.jpg", "/m/films/heat/Subs/nl.srt", "/m/films/heat/heat-trailer.mp4")
    plan = disk.plan(FILM, ["/m/films/heat/heat.mkv"])
    assert plan["steps"][0] == ["move", "/m/films/heat", "/m/films/Heat (1995)"] and not plan["left"]
    files, _ = disk.run(plan)
    assert set(files) == {f"/m/films/Heat (1995)/{x}" for x in ("Heat (1995).mkv", "Heat (1995).en.srt", "poster.jpg", "Subs/nl.srt", "Heat (1995)-trailer.mp4")}


def test_a_movie_without_a_folder(disk):
    disk.put("/m/films/Heat.mkv", "/m/films/Heat.srt", "/m/films/Heat Wave.mkv", "/m/films/Heat Wave.srt", "/m/films/Heat.Wave.srt", "/m/films/Heat.Wave.mkv")
    files, _ = disk.run(disk.plan(FILM, ["/m/films/Heat.mkv"], library=["/m/films/Heat Wave.mkv"]))
    assert set(files) == {"/m/films/Heat (1995)/Heat (1995).mkv", "/m/films/Heat (1995)/Heat (1995).srt", "/m/films/Heat Wave.mkv", "/m/films/Heat Wave.srt", "/m/films/Heat.Wave.srt", "/m/films/Heat.Wave.mkv"}


def test_a_folder_that_others_use_stays(disk):
    disk.put("/m/films/Heat Collection/Heat.mkv", "/m/films/Heat Collection/Other (1990).mkv", "/m/films/Heat Collection/poster.jpg")
    plan = disk.plan(FILM, ["/m/films/Heat Collection/Heat.mkv"], library=["/m/films/Heat Collection/Other (1990).mkv"])
    files, _ = disk.run(plan)
    assert "/m/films/Heat Collection/Other (1990).mkv" in files and "/m/films/Heat Collection/poster.jpg" in files and any(f.endswith("Heat (1995)/Heat (1995).mkv") for f in files)


def test_a_show(disk):
    old = ["/m/tv/Night Harbour/S1/Night Harbour S01E01.mkv", "/m/tv/Night Harbour/S1/Night Harbour S01E02.mkv", "/m/tv/Night Harbour/S2/Night Harbour S02E01.mkv"]
    disk.put(*old, "/m/tv/Night Harbour/poster.jpg", "/m/tv/Night Harbour/S1/Night Harbour S01E01.en.srt", "/m/tv/Night Harbour/S1/season.nfo")
    plan = disk.plan(SHOW, old, eps((1, 1, "Lamp"), (1, 2, "Glass"), (2, 1, "Rope")))
    assert [s for s in plan["steps"] if s[0] != "move"] == [] and plan["steps"][0][1:] == ["/m/tv/Night Harbour", "/m/tv/Night Harbour (2005)"]
    files, _ = disk.run(plan)
    top = "/m/tv/Night Harbour (2005)"
    assert set(files) == {f"{top}/poster.jpg", f"{top}/Season 01/season.nfo", f"{top}/Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv", f"{top}/Season 01/Night Harbour (2005) - S01E01 - Lamp.en.srt",
                          f"{top}/Season 01/Night Harbour (2005) - S01E02 - Glass.mkv", f"{top}/Season 02/Night Harbour (2005) - S02E01 - Rope.mkv"}


def test_one_stray_episode_leaves_the_rest(disk):
    top = "/m/tv/Night Harbour (2005)"
    old = [f"{top}/Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv", f"{top}/Season 01/Night Harbour (2005) - S02E01 - Rope.mkv"]
    disk.put(*old)
    plan = disk.plan(SHOW, old, eps((1, 1, "Lamp"), (2, 1, "Rope")))
    assert plan["steps"] == [["make", f"{top}/Season 02"], ["move", old[1], old[1].replace("Season 01", "Season 02")]]
    disk.run(plan)


def test_two_folders_become_one(disk):
    old = ["/m/tv/Night Harbour/Night Harbour S01E01.mkv", "/m/tv/Night Harbour (2005)/Season 01/Night Harbour (2005) - S01E02.mkv"]
    disk.put(*old)
    plan = disk.plan(SHOW, old, eps((1, 1, "Lamp"), (1, 2, "Glass")))
    files, folders = disk.run(plan)
    assert "/m/tv/Night Harbour" not in folders and "/m/tv/Night Harbour (2005)/Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv" in files


TOP = "/m/tv/Night Harbour (2005)"
GOOD = {f"{TOP}/Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv", f"{TOP}/Season 02/Night Harbour (2005) - S02E01 - Rope.mkv"}


def test_a_folder_around_the_season_folders(disk):
    pack = "/m/tv/Night Harbour S01-S02 (2005-)"
    old = [f"{pack}/Night Harbour S01/a.s01e01.mkv", f"{pack}/Night Harbour S02/a.s02e01.mkv"]
    disk.put(*old, f"{pack}/info.txt", f"{pack}/Night Harbour S01/season.nfo")
    files, folders = disk.run(disk.plan(SHOW, old, eps((1, 1, "Lamp"), (2, 1, "Rope"))))
    assert set(files) == GOOD | {f"{TOP}/info.txt", f"{TOP}/Season 01/season.nfo"} and pack not in folders


@pytest.mark.parametrize("seasons", [1, 2])
@pytest.mark.parametrize("season", ["Season 0", "S"])
def test_a_folder_too_many(disk, seasons, season):
    pack = "/m/tv/Night Harbour S01-S02 (2005-)"
    old = [f"{pack}/Night Harbour (2005)/{season}{n}/Night Harbour (2005) - S0{n}E01 - {t}.mkv" for n, t in ((1, "Lamp"), (2, "Rope"))][:seasons]
    disk.put(*old, f"{pack}/info.txt", f"{pack}/Night Harbour (2005)/{season}1/season.nfo")
    files, folders = disk.run(disk.plan(SHOW, old, eps((1, 1, "Lamp"), (2, 1, "Rope"))[:seasons]))
    assert set(files) == set(sorted(GOOD)[:seasons]) | {f"{TOP}/info.txt", f"{TOP}/Season 01/season.nfo"}
    assert folders == {"/m", "/m/tv", TOP, *(f"{TOP}/Season 0{n + 1}" for n in range(seasons))}


def test_a_folder_around_it_that_holds_another_show_stays(disk):
    pack = "/m/tv/Night Harbour S01-S02 (2005-)"
    old, other = [f"{pack}/Night Harbour (2005)/Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv"], f"{pack}/Other (1990)/Season 01/Other (1990) - S01E01.mkv"
    disk.put(*old, other, f"{pack}/Night Harbour (2005)/poster.jpg")
    plan = disk.plan(SHOW, old, eps((1, 1, "Lamp")), library=[other])
    files, _ = disk.run(plan)
    assert set(files) == {sorted(GOOD)[0], other, f"{pack}/Night Harbour (2005)/poster.jpg"} and plan["left"] == [f"{pack}/Night Harbour (2005)"]


def test_only_style_with_a_note_of_the_old_names(disk):
    top = "/m/tv/Night Harbour (2005)"
    old = [f"{top}/Season 01/night.harbour.s01e01.720p.mkv", f"{top}/Season 02/night.harbour.s02e01.720p.mkv"]
    disk.put(*old, f"{top}/Old names.txt")
    plan = disk.plan(SHOW, old, eps((1, 1, "Lamp"), (2, 1, "Rope")), note="2027-01-01")
    files, _ = disk.run(plan)
    assert GOOD <= set(files) and files[f"{top}/Old names.txt"] == f"{top}/Old names.txt"  # the one that was there is left alone
    assert files[f"{top}/Old names 2.txt"] == ("Shelfgap gave these files other names on 2027-01-01.\n"
                                               "\nNow: Season 01/Night Harbour (2005) - S01E01 - Lamp.mkv\nWas: Night Harbour (2005)/Season 01/night.harbour.s01e01.720p.mkv\n"
                                               "\nNow: Season 02/Night Harbour (2005) - S02E01 - Rope.mkv\nWas: Night Harbour (2005)/Season 02/night.harbour.s02e01.720p.mkv\n")


def test_the_note_of_a_movie(disk):
    disk.put("/m/films/Heat.1995.1080p.mkv")
    files, _ = disk.run(disk.plan(FILM, ["/m/films/Heat.1995.1080p.mkv"], note="2027-01-01"))
    assert set(files) == {"/m/films/Heat (1995)/Heat (1995).mkv", "/m/films/Heat (1995)/Old names.txt"}
    # A note that someone changed is theirs, and stays
    plan = disk.plan(FILM, ["/m/films/Heat.1995.1080p.mkv"], note="2027-01-01")
    assert renamer.run(disk.notes, 7, 1, plan["steps"])["ok"]
    with open(disk.root + "/m/films/Heat (1995)/Old names.txt", "a") as f:
        f.write("mine")
    assert renamer.undo(disk.notes, 7, 1)["ok"] and set(tree(disk.root)[0]) == {"/m/films/Heat.1995.1080p.mkv", "/m/films/Heat (1995)/Old names.txt"}


def test_the_add_on_only_writes_and_removes_its_own_note(disk):
    disk.put("/m/films/a/heat.mkv", "/m/films/a/Old names.txt")
    before = tree(disk.root)
    for n, step in enumerate((["note", "/m/films/a/b.txt", "x"], ["note", "/m/films/a/heat.mkv", "x"], ["note", "/m/films/a/Old names.txt", "x"], ["note", "/m/films/../Old names.txt", "x"], ["note", "/m/films/a/Old names 2.txt", 5])):
        r = renamer.run(disk.notes, 20 + n, 1, [["make", "/m/films/b"], step])
        assert not r["ok"] and "stuck" not in r and tree(disk.root) == before, step


def test_nothing_is_overwritten(disk):
    disk.put("/m/films/heat.mkv", "/m/films/Heat (1995)/Heat (1995).mkv")
    with pytest.raises(moving.Problem, match="already"):
        disk.plan(FILM, ["/m/films/heat.mkv"])
    steps = [["make", "/m/films/New"], ["move", "/m/films/heat.mkv", "/m/films/New/a.mkv"], ["move", "/m/films/New/a.mkv", "/m/films/Heat (1995)/Heat (1995).mkv"]]
    before = tree(disk.root)
    r = renamer.run(disk.notes, 5, 1, steps)
    assert not r["ok"] and "already" in r["error"] and "stuck" not in r and tree(disk.root) == before
    assert disk.notes.read(5) == {}


def test_a_number_that_plex_does_not_share_is_left_alone(disk):
    old = ["/m/tv/Night Harbour (2005)/Season 01/Night Harbour (2005) - S01E07.mkv"]
    disk.put(*old)
    with pytest.raises(moving.Problem, match="Nothing"):
        disk.plan(SHOW, old, eps((1, 8, "Lamp")))


def test_the_add_on_refuses(disk, tmp_path):
    disk.put("/m/a.mkv", "/m/b.mkv", "/m/d/c.mkv")
    os.symlink(str(tmp_path), disk.root + "/m/out")
    for a, b in (("/m/a.mkv", "/m/b.mkv"), ("/m/a.mkv", "/m/../x.mkv"), ("/m/a.mkv", "/m/out/x.mkv"), ("/m/a.mkv", "/m/a.exe"), ("a.mkv", "/m/x.mkv"), ("/m/no.mkv", "/m/x.mkv"),
                 ("/m/a.mkv", "/m/" + "x" * 252 + ".mkv"), ("/m/a.mkv", "/m/x\ny.mkv"), ("/m/a.mkv", None), ("/m/a.mkv", "/m/none/x.mkv")):
        assert not renamer.run(disk.notes, 7, 1, [["move", a, b]])["ok"], (a, b)
    assert renamer.run(disk.notes, 8, 1, [["drop", "/m/d"]])["ok"] and os.path.exists(disk.root + "/m/d/c.mkv")  # not empty, so it stays
    assert not renamer.run(disk.notes, 9, 1, [["delete", "/m/a.mkv"]])["ok"] and set(tree(disk.root)[0]) >= {"/m/a.mkv", "/m/b.mkv"}


def test_undo_after_a_power_cut(disk):
    old = ["/m/tv/Night Harbour/S1/Night Harbour S01E01.mkv", "/m/tv/Night Harbour/S1/Night Harbour S01E02.mkv"]
    disk.put(*old)
    steps, before = disk.plan(SHOW, old, eps((1, 1, "Lamp"), (1, 2, "Glass")))["steps"], tree(disk.root)
    for stop in range(len(steps)):
        for taken in (stop, stop + 1):  # the last step was written down, and taken or not
            for n, s in enumerate(steps[:stop + 1]):
                disk.notes.write(20 + stop * 2 + taken - stop, key=1, step=s)
                if n < taken:
                    renamer.move(*s[1:])
            with open(disk.notes.path(20 + stop * 2 + taken - stop), "a") as f:
                f.write('{"key": 1, "st')
            assert renamer.undo(disk.notes, 20 + stop * 2 + taken - stop, 1) == {"ok": True} and tree(disk.root) == before


def test_over_the_socket(disk, tmp_path):
    disk.put("/m/a.mkv")
    server = renamer.serve(str(tmp_path))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = str(tmp_path / "socket")
    assert moving.ready(["/m", "/none"], path) == ("on", {"/m": True, "/none": False})
    assert moving.ask({"op": "run", "batch": 1, "key": 1, "steps": [["move", "/m/a.mkv", "/m/b.mkv"]]}, path) == {"ok": True}
    assert not moving.ask({"op": "run", "batch": "../x", "key": 1, "steps": []}, path)["ok"] and not moving.ask({"op": "delete", "batch": 1, "key": 1}, path)["ok"]
    assert moving.ask({"op": "undo", "batch": 1, "key": 1}, path) == {"ok": True} and os.path.exists(disk.root + "/m/a.mkv")
    server.shutdown()
    server.server_close()
    assert moving.ready(["/m"], str(tmp_path / "none"))[0] == "off"


class FakePlex:
    """Finds files on the disk, and gives a title a new number when its folder changed."""
    def __init__(self, root):
        self.root, self.keys, self.back, self.lost = root, {}, [], False

    def playing(self):
        return set()

    def lists(self):
        return [{"kind": "playlist", "smart": False, "key": 50}]

    def rows(self, kind, key):
        return [{"key": 1, "entry": 1}, {"key": 99, "entry": 2}]

    def refill(self, key, keys):
        self.back.append(("list", keys))

    def folders(self):
        return [("Films", ["/m/films"])]

    def files_of(self, kind, key):
        return {p for p in tree(self.root)[0]}

    def keep(self, key):
        return {"guid": "", "title": "", "was": key}

    def bring_back(self, key, kept):
        self.back.append((key, kept["was"]))

    def guid(self, key):
        return "", ""

    def scan(self, section, folder):
        assert os.path.isdir(self.root + folder)

    def busy(self):
        return False

    def at(self, section, kind, path):
        if self.lost or not os.path.exists(self.root + path):
            return None
        key = self.keys.setdefault(os.path.dirname(path), 1 + 10 * len(self.keys))
        return {"entry": key, "item": key}


@pytest.fixture
def batch(disk, tmp_path, monkeypatch):
    from shelfgap.store import Store
    monkeypatch.setattr(moving.time, "sleep", lambda s: None)
    store, plex = Store(str(tmp_path / "data")), FakePlex(disk.root)
    old = "/m/films/heat/heat.mkv"
    disk.put(old)
    store.replace_library([], [{**dict.fromkeys(("sort_title", "minutes", "rating", "added", "genres", "watched", "episodes", "resolution", "imdb", "tmdb", "tvdb", "original")), "key": 1, "type": "movie", "title": "Heat", "year": 1995, "section": 1}])
    store.replace_files("movie", [{"item": 1, "section": 1, "path": old, "size": 1, "added": 1, "entry": 1, "version": 0, "resolution": "1080"}])
    store.set_fine(1, True)
    plex.at(1, "movie", old)

    def ask(what):
        if ask.off:
            raise moving.Off
        return renamer.answer(disk.notes, what)
    ask.off = False
    m = moving.Mover(store, lambda: plex, lambda *a: None, ask)
    title = {"key": 1, "type": "movie", "title": "Heat (1995)", "section": 1, **disk.plan(FILM, [old])}
    return m, store, plex, ask, title, old


def test_a_batch_and_back(batch, disk):
    m, store, plex, ask, title, old = batch
    m.rename([title])
    b, = store.renames()
    assert b["state"] == "done" and b["data"]["titles"][0]["now"] == 11 and store.files()[0]["path"] == "/m/films/Heat (1995)/Heat (1995).mkv" and store.fine() == {11}
    assert (11, 1) in plex.back and ("list", [11, 99]) in plex.back  # Plex had dropped it from the playlist
    m.undo(b["id"])
    assert store.renames()[0]["state"] == "undone" and store.files()[0]["path"] == old and store.fine() == {1} and set(tree(disk.root)[0]) == {old}
    with pytest.raises(ValueError):
        m.undo(b["id"])


def test_what_was_interrupted_can_be_finished(batch, disk):
    m, store, plex, ask, title, old = batch
    ask.off = True
    with pytest.raises(moving.Off):
        m.rename([title])
    assert store.renames()[0]["state"] == "stopped"
    ask.off = False
    m.finish(store.renames()[0]["id"])
    assert store.renames()[0]["state"] == "failed" and set(tree(disk.root)[0]) == {old}
    # Plex doesn't find it in time
    monkey, moving.WAIT = moving.WAIT, 0.2
    try:
        plex.lost = True
        m.rename([title])
        b = store.renames()[0]
        assert b["state"] == "stopped" and b["data"]["titles"][0]["state"] == "moved" and "hasn't found" in b["data"]["titles"][0]["error"]
        plex.lost = False
        m.finish(b["id"])
        assert store.renames()[0]["state"] == "done" and (11, 1) in plex.back
    finally:
        moving.WAIT = monkey


def test_a_busy_or_changed_title_is_skipped(batch, disk, monkeypatch):
    m, store, plex, ask, title, old = batch
    monkeypatch.setattr(plex, "playing", lambda: {1})
    m.rename([title])
    assert store.renames()[0]["state"] == "failed" and "watching" in store.renames()[0]["data"]["titles"][0]["error"]
    monkeypatch.setattr(plex, "playing", lambda: set())
    monkeypatch.setattr(plex, "files_of", lambda *a: {"/m/films/other.mkv"})
    m.rename([title])
    assert "changed" in store.renames()[0]["data"]["titles"][0]["error"] and set(tree(disk.root)[0]) == {old}
