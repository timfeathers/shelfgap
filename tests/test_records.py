import csv
import io
import json
import zipfile

from shelfgap import cleanup, records
from shelfgap.app import create_app
from shelfgap.store import Store
from test_wanted import item


def file(key, path, size, entry=None, version=0, resolution="1080"):
    return {"item": key, "section": 1, "path": path, "size": size, "added": 1, "entry": entry or key, "version": version, "resolution": resolution}


def library(tmp_path):
    s = Store(str(tmp_path))
    s.replace_library([{"id": 1, "title": "Movies", "type": "movie"}], [item(1, "=Sum", 1996, "10"), item(2, "Alone", 2000, "20"), item(3, "Show", 2001, kind="show")])
    s.replace_owned([(3, 1, 1, "One", ""), (3, 1, 2, "Two", "")])
    s.replace_files("movie", [file(1, "/m/sum.mkv", 5), file(2, "/m/alone.mkv", 7)])
    s.replace_files("show", [file(3, "/t/1.mkv", 3, 31), file(3, "/t/2.mkv", 3, 32)])
    return s


def test_record(tmp_path):
    s, folder = library(tmp_path), str(tmp_path / "records")
    name = records.make(s, [{"title": "Mine", "kind": "playlist", "items": [{"title": "Alone", "year": 2000}]}], folder, now=1000)
    [r] = records.listing(folder)
    assert (r["name"], r["movies"], r["shows"], r["episodes"], r["lists"], r["size"]) == (name, 2, 1, 2, 1, 18)
    with zipfile.ZipFile(records.path_of(folder, name)) as z:
        rows = list(csv.reader(io.StringIO(z.read("movies.csv").decode("utf-8-sig"))))
        assert rows[1][:3] == ["Alone", "2000", "Movies"] and rows[2][0] == "'=Sum"
        assert b"/m/alone.mkv" in z.read("files.csv") and b"Mine" in z.read("lists.csv")
    assert records.gone(s, records.path_of(folder, name)) == {"titles": [], "episodes": []}
    # A movie and an episode are lost. The other movie was added again under a new key.
    s.replace_library([], [item(9, "Sum", 1996, "10"), item(3, "Show", 2001, kind="show")])
    s.replace_owned([(3, 1, 1, "One", "")])
    lost = records.gone(s, records.path_of(folder, name))
    assert [(t["title"], t["size"]) for t in lost["titles"]] == [("Alone", 7)]
    assert [(e["title"], [x["number"] for x in e["episodes"]]) for e in lost["episodes"]] == [("Show", [2])]
    assert records.path_of(folder, "../shelfgap") is None


def test_pruning_keeps_the_fullest(tmp_path):
    for n in range(40):
        with zipfile.ZipFile(tmp_path / f"2026-{n // 4 + 1:02}-{n % 4 * 7 + 1:02}-1200.zip", "w") as z:
            z.comment = json.dumps({"made": n, "movies": 900 if n == 5 else 10, "shows": 0, "episodes": 0}).encode()
    (tmp_path / "2026-01-01-0000.zip").write_text("broken")
    records.prune(str(tmp_path))
    names = [r["name"] for r in records.listing(str(tmp_path))]
    assert len(names) == 8 + 8 + 1 and "2026-02-08-1200" in names


def test_cleanup():
    items = [item(1, "Two Versions", 2000, "1"), item(2, "Split", 2001, "2"), item(3, "Old", 2002, "3"), item(4, "Old", 2002, "3"), item(5, "Show", 2003, kind="show")]
    files = [file(1, "a", 10), file(1, "b", 4, version=1, resolution="480"), file(2, "cd1", 5, resolution="sd"), file(2, "cd2", 5, resolution="sd"), file(3, "c", 8), file(4, "d", 9),
             file(5, "e1", 3, 51, resolution="sd"), file(5, "e1b", 2, 51, 1, "sd"), file(5, "e2", 3, 52)]
    out = cleanup.report(items, files)
    t = {x["key"]: x for x in out["titles"]}
    assert (t[1]["spare"], t[1]["low"], t[1]["versions"]) == (4, 0, [(10, "1080"), (4, "480")])
    assert (t[2]["spare"], t[2]["extra"], t[2]["low"]) == (0, 0, 1)
    assert (t[5]["spare"], t[5]["extra"], t[5]["low"], t[5]["entries"]) == (2, 1, 1, 2)
    assert out["twins"] == [[4, 3]]
    # One file shown by two libraries is not a second copy.
    assert cleanup.report(items, [file(3, "/m/old.mkv", 8), file(4, "/m/old.mkv", 8)])["twins"] == []


def test_old_files_table_is_read_again(tmp_path):
    s = library(tmp_path)
    s.set("files_read", 5)
    with s.db() as db:
        db.execute("DROP TABLE files")
        db.execute("CREATE TABLE files (type TEXT, item INTEGER, section INTEGER, path TEXT, size INTEGER, added INTEGER)")
    s = Store(str(tmp_path))
    assert s.get("files_read") is None and s.files() == [] and Store(str(tmp_path)).files() == []


def test_endpoints(tmp_path):
    library(tmp_path)
    records.make(Store(str(tmp_path)), [], str(tmp_path / "records"), now=1000)
    c = create_app(str(tmp_path), "http://localhost:1", "", "", 0).test_client()
    [r] = c.get("/api/records").json["records"]
    got = c.get(f"/api/records/{r['name']}/download")
    assert got.data[:2] == b"PK" and "attachment" in got.headers["Content-Disposition"]
    assert c.get(f"/api/records/{r['name']}/gone").json["titles"] == []
    assert c.get("/api/records/nope/download").status_code == 400
    assert c.post("/api/records", json={}, headers={"X-Shelfgap": "1"}).status_code == 400
    assert len(c.get("/api/cleanup").json["titles"]) == 3
