import pytest

from shelfgap.importer import match, parse
from shelfgap.saved import before, check, clean, follow, merge


def item(key, title, year, section=1, imdb=None):
    return dict(key=key, title=title, year=year, type="movie", imdb=imdb, tmdb=None, original="", section=section)


def rows(text, got={}, **extra):
    return clean([{**e, "got": got.get(e["title"]), **extra} for e in parse(text)])


LIB = [item(1, "Heat", 1995), item(2, "Alien", 1979), item(3, "Aliens", 1986, 2)]


def test_check():
    r = rows("Heat (1995)\nAlien (1979)\nAliens (1986)\nUp (2009)\nAlien (1980)", {"Heat": 1})
    have, todo = check(r, LIB)
    assert have == 1
    assert [(t["title"], t["keys"], t["sure"]) for t in todo] == [
        ("Alien", [2], True), ("Aliens", [3], True), ("Up", [], False), ("Alien", [2], False)]
    assert [t["keys"] for t in check(r, LIB, section=1)[1]] == [[2], [], [], [2]]
    r[0]["got"] = 99                                   # Plex no longer has the copy we added
    assert check(r, LIB)[1][0] == {"n": 0, "title": "Heat", "year": 1995, "imdb": None, "tmdb": None, "kind": None, "original": "",
                                       "skip": False, "keys": [1], "sure": True}
    r[1]["no"] = [2]
    assert check(r, LIB)[1][1]["keys"] == []


def test_no_loose_guesses():
    assert match(parse("The Aliense (1986)"), LIB)[0]["status"] == "check"
    assert check(rows("The Aliense (1986)"), LIB)[1][0]["keys"] == []


def test_merge():
    old = rows("Heat (1995)\nAlien (1979)", {"Heat": 1})
    new = rows("Alien (1979)\nHeat (1995)\nUp (2009)", {"Alien": 2})
    out = merge(old, new)
    assert [(r["title"], r["got"]) for r in out] == [("Heat", 1), ("Alien", 2), ("Up", None)]
    assert before(out, 2) == [2, 1]
    a, b = rows("Const,Title,Year,Title Type\ntt0000001,A,1990,Movie"), rows("tmdbID,Title,Year\n5,A,1990")
    assert len(merge(a, a)) == 1 and len(merge(a, b)) == 2


def test_clean():
    with pytest.raises(ValueError):
        clean("x")
    with pytest.raises(ValueError):
        clean([1])
    assert clean([{"title": 5, "year": "1990", "got": "1", "no": [1, "2"], "evil": 1}]) == [
        dict(title="5", year=None, imdb=None, tmdb=None, kind=None, original="", got=None, skip=False, no=[1])]


def test_following_a_list():
    e = lambda title, n: {"title": title, "year": 2000, "imdb": None, "tmdb": str(n), "kind": "movie", "original": ""}  # noqa: E731
    r = [{**x, "src": 5} for x in clean([e("A", 1), e("B", 2), e("C", 3)])] + clean([e("Mine", 9)])
    r[0]["got"] = 77
    r, added, left = follow(r, [e("New", 4), e("A", 1), e("C", 3), e("Last", 6)], 5)
    assert [x["title"] for x in added] == ["New", "Last"] and [x["title"] for x in left] == ["B"]
    # New titles sit where the source has them. What left the source is no longer missing, and other rows are left alone.
    assert [x["title"] for x in r] == ["New", "A", "B", "C", "Last", "Mine"] and r[1]["got"] == 77
    assert [t["title"] for t in check(r, [])[1]] == ["New", "A", "C", "Last", "Mine"]
    assert follow(r, [e("New", 4), e("A", 1), e("C", 3), e("Last", 6)], 5)[1:] == ([], [])
    r, added, left = follow(r, [e("B", 2)], 5)
    assert [x["title"] for x in added] == ["B"] and len(left) == 4
