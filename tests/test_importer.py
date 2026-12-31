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
    assert importer.link("https://www.imdb.com/list/ls058691910/") == ("page", "https://www.imdb.com/list/ls058691910/")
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


# --- text with more in it than titles. All of it is made up. ---------------------------------

FILMS = [("Amber Harbor", 1972), ("The Silent Orchard", 1994), ("300", 2006), ("Paper Empire: The Return", 2011), ("Winter, Again", 1988),
         ("1917", 2019), ("Blue Signal 2049", 2017), ("M", 1931), ("Who Took the Garden?", 1966), ("12 Quiet Lanterns", 1957)]
PLOT = "A tired captain is forced to leave the harbor in 1936, and nobody remembers why it mattered."


def owned(part=1):
    """The library: some of the films, and others that share words with the text around them."""
    return [item(n, t, y) for n, (t, y) in enumerate(FILMS) if n % 10 < 10 * part] + [item(50, "Drama", 1999), item(51, "The Captain", 1936)]


def films(text, part=1):
    entries, left = importer.read(text, owned(part))
    return [(e["title"], e["year"]) for e in entries], [x["text"] for x in left]


def page(entry, head="The 10 Best Films\nBy Ines Marsh\nWe asked our critics to name their favorites. Here they are.\n\n", tail="\nRelated articles\nNewsletter"):
    return head + "\n".join(entry(n, t, y) for n, (t, y) in enumerate(FILMS, 1)) + tail


LAYOUTS = {
    "rank, title and year apart": lambda n, t, y: f"#{n}\n{t}\n({y})\n9{n % 10}%\nConsensus: {PLOT}\nStarring: Mara Voss, Otto Lindqvist\nDirected By: Lena Dolan\n",
    "countdown": lambda n, t, y: f"{11 - n}. “{t}” ({y})\nDir. Otto Marsh\n{PLOT}",
    "heading and labels": lambda n, t, y: f"{t}\n\nYear: {y}\nDirector: Mara Voss\n\n{PLOT}\n",
    "facts under the title": lambda n, t, y: f"{t}\n{y} ‧ Drama ‧ 1h 5{n % 10}m\n★ 7.{n % 10}\n{PLOT}\nAdd to list",
    "year above": lambda n, t, y: f"{y}\n{t}\n{PLOT}",
    "markdown": lambda n, t, y: f"## {n}. [{t}](https://example.com/{n}) ({y})\n\n**Director:** Mara Voss\n\n{PLOT}\n",
}


def test_titles_inside_a_page():
    for name, entry in LAYOUTS.items():
        for part in (1, 0.3):
            got, left = films(page(entry), part)
            assert got == FILMS, (name, part)
            assert "By Ines Marsh" in left and (PLOT in left or "Consensus: " + PLOT in left), name
    statuses = [m["status"] for m in match(importer.read(page(LAYOUTS["rank, title and year apart"]), owned())[0], owned())]
    assert statuses == ["owned"] * 10


def test_titles_with_a_director():
    for entry in (lambda n, t, y: f"{n}\t{t}\tMara Voss\t{y}", lambda n, t, y: f"{t} – Mara Voss – {y}", lambda n, t, y: f"Mara Voss: {t} ({y})", lambda n, t, y: f"{t} by Mara Voss ({y})"):
        assert films(page(entry, "", ""))[0] == FILMS


def test_a_list_in_one_line():
    three = [("Amber Harbor", 1972), ("300", 2006), ("The Silent Orchard", 1994)]
    assert films("My favorites are Amber Harbor (1972), 300 (2006) and The Silent Orchard (1994).")[0] == three
    assert [t for t, _ in films("1. Amber Harbor 2. 300 3. The Silent Orchard")[0]] == [t for t, _ in three]
    assert [t for t, _ in films("Amber Harbor, 300, Other Thing, M")[0]] == ["Amber Harbor", "300", "Other Thing", "M"]


def test_every_line_can_still_be_a_title():
    entries, left = importer.read(f"{PLOT}\n300\n\nM", owned(), plain=True)
    assert [e["title"] for e in entries] == [PLOT, "300", "M"] and not left


# Plex puts a year or a country in the title of shows that share their name with another.
SHOWS = [item(1, "Star Doctor", 1963, "show"), item(2, "Star Doctor (2005)", 2005, "show"), item(3, "Star Doctor (2023)", 2023, "show"),
         item(4, "The Bureau (US)", 2005, "show"), item(5, "Long Ride (1985)", 1986, "show"), item(6, "Ogre (2022)", None, "show"),
         item(7, "Skies: A Space Journey", 2014, "show"), item(8, "Hero's Agents of S.H.O.P.", 2013, "show"), item(9, "Gate SG-1", 1997, "show"),
         item(10, "The Empire", 2021), item(11, "The Empire (2021)", 2021, "show")]


def shows(text, kind=None):
    return [(m["status"], m["keys"]) for m in match(importer.read(text, SHOWS, kind=kind)[0], SHOWS)]


def test_a_year_or_country_in_the_title():
    assert shows("Star Doctor (2005)") == [("owned", [2])]
    assert shows("Star Doctor (1963)\nStar Doctor (2023)") == [("owned", [1]), ("owned", [3])]
    assert shows("1. Star Doctor\n2. Ogre\n3. Gate SG1") == [("check", [1, 2, 3]), ("check", [6]), ("check", [9])]
    assert shows("The Bureau (2005)") == shows("The Bureau (US) (2005)") == shows("The Bureau US (2005)") == [("owned", [4])]
    assert shows("Long Ride (1985)") == shows("Long Ride (1986)") == [("owned", [5])]
    assert shows("Ogre (2022)") == [("owned", [6])]
    assert shows("Star Doctor (1990)") == [("missing", [])]


def test_other_ways_to_write_a_show():
    assert shows("Skies (2014)") == [("check", [7])]
    assert shows("Agents of SHOP (2013)") == [("check", [8])]
    assert shows("Hero's Agents of SHOP (2013)") == shows("Hero's Agents of S.H.O.P. (2013)") == [("owned", [8])]
    assert shows("Star Doctor: Season 4 (2008)") == [("check", [2, 1])]  # the year of a season
    assert importer.read("Star Doctor: Season 4 (2008)")[0][0]["title"] == "Star Doctor"


def test_what_the_list_is_about():
    assert shows("The Empire (2021)") == [("check", [10, 11])]
    assert shows("The Empire (2021)", "show") == [("owned", [11])]
    assert shows("The Empire (2021)", "movie") == [("owned", [10])]
    assert shows("Title,Year,Title Type\nThe Empire,2021,Movie", "show") == [("owned", [10])]  # the list says it itself


def test_titles_that_start_like_a_label():
    text = "Star Doctor (1963)\nStars: Some One\nWatch Tower (1999)\nStar Wagon: Orbit (2017)\nDirector: Any One\nOgre (2022)\nCast: A, B"
    assert [e["title"] for e in importer.read(text, SHOWS)[0]] == ["Star Doctor", "Watch Tower", "Star Wagon: Orbit", "Ogre"]
    assert [e["title"] for e in importer.read("Star Doctor\n1963\n57 min\nOgre\n2022\n40 min\nStar Wagon\n1990\n12 min", SHOWS)[0]] == ["Star Doctor", "Ogre", "Star Wagon"]
