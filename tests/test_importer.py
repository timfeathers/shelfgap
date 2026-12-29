from shelfgap import importer
from shelfgap.importer import match, parse

IMDB = '''Position,Const,Created,Modified,Description,Title,Original Title,URL,Title Type,IMDb Rating,Runtime (mins),Year,Genres,Num Votes,Release Date,Directors
1,tt0068646,2012-01-01,2012-01-01,"Best, ever",The Godfather,The Godfather,https://www.imdb.com/title/tt0068646/,Movie,9.2,175,1972,"Crime, Drama",1,1972-03-24,Francis Ford Coppola
2,tt0306414,2012-01-01,2012-01-01,,The Wire,The Wire,https://www.imdb.com/title/tt0306414/,TV Series,9.3,60,2002,Crime,1,2002-06-02,
'''
LETTERBOXD = '''Letterboxd list export v7
Date,Name,Tags,URL,Description
2020-01-01,My list,,https://boxd.it/x,

Position,Name,Year,URL,Description
1,Heat,1995,https://boxd.it/a,
2,"Good, the Bad and the Ugly, The",1966,https://boxd.it/b,
'''
PAGE = '''Sort by
List order
1. The Shawshank Redemption
1994
2h 22m
R
9.3 (3M)
Rate
A banker convicted of uxoricide forms a friendship. In 1947 things happen.
2. The Dark Knight
20082h 32mPG-13
9.1
3. Breaking Bad
2008–2013
62 eps
TV-MA
TV Series
4. 1917
2019
1h 59m
'''


def brief(text):
    return [(e["title"], e["year"], e["imdb"], e["kind"]) for e in parse(text)]


def test_csv():
    assert brief(IMDB) == [("The Godfather", 1972, "tt0068646", "movie"), ("The Wire", 2002, "tt0306414", "show")]
    assert brief("\ufeff" + IMDB.replace("\n", "\r\n")) == brief(IMDB)
    assert brief(LETTERBOXD) == [("Heat", 1995, None, None), ("Good, the Bad and the Ugly, The", 1966, None, None)]
    assert parse("tmdbID;Title\n238;The Godfather")[0]["tmdb"] == "238"


def test_copied_page():
    assert brief(PAGE) == [("The Shawshank Redemption", 1994, None, None), ("The Dark Knight", 2008, None, None),
                           ("Breaking Bad", 2008, None, "show"), ("1917", 2019, None, None)]


def test_plain_text():
    assert brief("Heat (1995)\n- Alien, 1979\n\n12 Angry Men\n2001: A Space Odyssey (1968)\n1917\n"
                 "Blade Runner 2049 (2017) - great\nhttps://www.imdb.com/title/tt0068646/\nHeat (1995)\nSe7en - 1995") == [
        ("Heat", 1995, None, None), ("Alien", 1979, None, None), ("12 Angry Men", None, None, None),
        ("2001: A Space Odyssey", 1968, None, None), ("1917", None, None, None),
        ("Blade Runner 2049", 2017, None, None), ("", None, "tt0068646", None), ("Se7en", 1995, None, None)]
    assert brief("1) Heat (1995)\n2) Alien") == [("Heat", 1995, None, None), ("Alien", None, None, None)]


def test_links():
    assert importer.link("https://www.themoviedb.org/list/28-my-list") == ("tmdb", 28)
    assert importer.link("https://www.imdb.com/list/ls058691910/") == ("other", "imdb.com")
    assert importer.link("Heat (1995)") is None and importer.link("Face/Off") is None


def item(key, title, year, type="movie", imdb=None, tmdb=None, original="", section=1):
    return dict(key=key, title=title, year=year, type=type, imdb=imdb, tmdb=tmdb, original=original, section=section)


ITEMS = [item(1, "The Godfather", 1972, imdb="tt0068646", tmdb="238"), item(2, "Fargo", 1996), item(3, "Fargo", 2014, "show"),
         item(4, "Amélie", 2001, original="Le Fabuleux Destin d'Amélie Poulain"), item(5, "Heat", 1995), item(6, "Heat", 1995, section=3),
         item(7, "Aladdin", 1992), item(8, "Aladdin", 2019), item(9, "Seven Samurai", 1954, imdb="tt0047478"),
         item(10, "Fast & Furious", 2009), item(11, "The Wire", 2002, "show", tmdb="1438"), item(12, "Some Film", 1438, tmdb="1438")]


def got(text):
    return [(m["status"], m["keys"], m["tick"]) for m in match(parse(text), ITEMS)]


def test_matching():
    assert got(IMDB) == [("owned", [1], True), ("owned", [11], True)]
    assert got("godfather (1972)") == [("owned", [1], True)]
    assert got("Fargo (1996)") == [("owned", [2], True)]
    assert got("Fargo") == [("check", [2, 3], False)]          # film or series?
    assert got("Heat (1995)") == [("owned", [5, 6], True)]     # the same film in two libraries
    assert got("Heat (1996)") == [("check", [5, 6], True)]     # sites often differ by a year
    assert got("Aladdin (2019)") == [("owned", [8], True)]
    assert got("Aladdin (2005)") == [("missing", [], False)]
    assert got("Le fabuleux destin d'Amelie Poulain (2001)") == [("owned", [4], True)]
    assert got("Fast and Furious (2009)") == [("owned", [10], True)]
    assert got("The Seven Samurais (1954)") == [("check", [9], False)]
    assert got("Nope (2022)") == [("missing", [], False)]


def test_same_title_and_year_but_another_id():
    assert got("Const,Title,Year\ntt9999999,The Godfather,1972") == [("check", [1], False)]
    assert got("Const,Title,Year,Title Type\ntt9999999,Fargo,2014,TV Episode") == [("missing", [], False)]


def test_tmdb(monkeypatch):
    pages = {1: [{"id": 238, "title": "The Godfather", "release_date": "1972-03-14", "media_type": "movie"}],
             2: [{"id": 1438, "name": "The Wire", "first_air_date": "2002-06-02", "media_type": "tv"}]}
    calls = []

    class Reply:
        ok, status_code = True, 200

        def __init__(self, page):
            self.page = page

        def json(self):
            return {"name": "Best", "items": pages[self.page], "total_pages": 2}

    def get(url, params, **kw):
        calls.append((params, kw.get("headers")))
        return Reply(params["page"])
    monkeypatch.setattr(importer.requests, "get", get)
    name, entries = importer.tmdb_list(28, "short")
    assert name == "Best" and [m["keys"] for m in match(entries, ITEMS)] == [[1], [11]]
    assert calls[0] == ({"page": 1, "api_key": "short"}, None)
    importer.tmdb_list(28, "x" * 200)
    assert calls[-1] == ({"page": 2}, {"Authorization": "Bearer " + "x" * 200})
