from shelfgap import toplist
from shelfgap.toplist import Series

NAMES = {1: ["Pilot", "The Long Night", "Lamp", "Two Moons (1)", "Two Moons (2)"], 2: ["Harbour", "Blue Glass", "The Empty Room", "The Doctor Sings", "Goodbye, Mr. Finch"],
         3: ["Return", "Lamp Post", "Pilot"]}
OWNED = [dict(key=s * 100 + n, season=s, number=n, title=t) for s, names in NAMES.items() for n, t in enumerate(names, 1) if (s, n) != (3, 1)]
GUIDE = [[s, n, t.replace(" (1)", ", Part 1").replace(" (2)", ", Part 2"), "2001-01-01", ""] for s, names in NAMES.items() for n, t in enumerate(names, 1)]
SERIES = Series(OWNED, GUIDE)


def got(text):
    return [(r["rank"], r["status"], r["picks"]) for r in toplist.read(text, SERIES, ["Night Harbour (2005)"])[0]]


BEST = [(3, "owned", [[(2, 2)]]), (2, "owned", [[(1, 3)]]), (1, "owned", [[(2, 5)]])]


def test_layouts():
    assert got("3. Blue Glass (S02E02)\n2. Lamp (S01E03)\n1. Goodbye, Mr. Finch (S02E05)") == BEST
    assert got('3. "Blue Glass" (Season 2, Episode 2)\n2. "Lamp" (Season 1, Episode 3)\n1. "Goodbye, Mr. Finch" (Season 2, Episode 5)') == BEST
    assert got("#3 Blue Glass\nSeason 2 Episode 2\nA glass turns blue.\n#2 Lamp\nSeason 1 Episode 3\nThey find a lamp.\n#1 Goodbye, Mr. Finch\nSeason 2 Episode 5\nIt ends.") == BEST
    assert got("3\nBlue Glass\n2x02\n9.1\n2\nLamp\n1x03\n9.5\n1\nGoodbye, Mr. Finch\n2x05\n9.9") == BEST
    assert got("3. Blue Glass\n2. Lamp\n1. Goodbye Mr Finch") == BEST
    assert got("3. Night Harbour: Blue Glass - 2x02\n2. Night Harbour: Lamp - 1x03\n1. Night Harbour: Goodbye, Mr. Finch - 2x05") == BEST
    assert got("3. S2E2\n2. S1E3\n1. S2, Ep5") == BEST
    assert got("3. Season 2, Episode 2: Blue Glass\n2. Season 1, Episode 3: Lamp\n1. Season 2, Episode 5: Goodbye, Mr. Finch") == BEST
    assert [x[1:] for x in got("Blue Glass\nLamp\nGoodbye, Mr. Finch")] == [x[1:] for x in BEST]
    assert [x[1:] for x in got("S2.E2 ∙ Blue Glass\nThu, Mar 1, 2001\nA glass turns blue in the night, and someone has to say why.\n9.1/10 (2K)\nRate\nS1.E3 ∙ Lamp\n9/10\nRate\nS2.E5 ∙ Goodbye, Mr. Finch\n8.9/10")] == [x[1:] for x in BEST]
    assert [x[1:] for x in got("Season 2, Episode 2\nBlue Glass\nIt is good.\nSeason 1, Episode 3\nLamp\nVery good.\nSeason 2, Episode 5\nGoodbye, Mr. Finch\nBest.")] == [x[1:] for x in BEST]


def test_text_around_it():
    text = '''Night Harbour: the 3 best episodes
By Some Writer
3. Blue Glass (Season 2, Episode 2)
This one follows "The Long Night" and is better than Pilot, and it was the first to use the harbour set in the dark for a whole hour of television.
2. Lamp (Season 1, Episode 3)
Watch it after season 1, episode 2, which sets up the lamp and the man who carries it through the first half of the season for reasons nobody knows.
1. Goodbye, Mr. Finch (Season 2, Episode 5)
Share this story
Related: Lamp Post'''
    assert got(text) == BEST


def test_two_parts():
    assert got("Two Moons (S01E04)") == got("Two Moons") == [(None, "owned", [[(1, 4), (1, 5)]])]
    assert got("Two Moons, Part Two") == got("Two Moons Part II") == [(None, "owned", [[(1, 5)]])]
    assert got("The Empty Room / The Doctor Sings") == [(None, "owned", [[(2, 3), (2, 4)]])]


def test_doubt():
    assert got("Pilot") == [(None, "check", [[(1, 1)], [(3, 3)]])]              # two with that title
    assert got("Pilot (S03E03)") == [(None, "owned", [[(3, 3)]])]
    assert got("Lamp (S02E01)") == [(None, "check", [[(1, 3)], [(2, 1)]])]      # the title says one, the number another
    assert got("Return (S03E01)") == [(None, "missing", [[(3, 1)]])]            # known from the guide, but not here
    assert got("1. Lamp\n2. Blue Glas\n3. Nothing Like It")[1:] == [(2, "check", [[(2, 2)]]), (3, "missing", [])]
    assert got("Something Else Entirely (S01E02)") == [(None, "check", [[(1, 2)]])]


def test_which_series():
    shows = [dict(key=n, title=t) for n, t in enumerate(["Night", "Night Harbour (1990)", "Night Harbour (2005)", "It"])]
    assert [s["key"] for s in toplist.named(shows, "The 25 best Night Harbour episodes", "https://x.example/best-episodes")] == [1, 2]
    assert [s["key"] for s in toplist.named(shows, "", "https://x.example/night-harbour-best-episodes")] == [1, 2]
    assert toplist.named(shows, "The best of television") == []


def test_short_lists_and_plain_names():
    assert got("1. S1E2\n2. S1E3") == [(1, "owned", [[(1, 2)]]), (2, "owned", [[(1, 3)]])]
    plain = Series([dict(key=n, season=1, number=n, title=f"Episode {n}") for n in (1, 2)], [[1, 1, "First Light", ""], [1, 2, "Second Wind", ""]])
    rows, _ = toplist.read("Second Wind\nFirst Light", plain)
    assert [(r["status"], r["picks"]) for r in rows] == [("owned", [[(1, 2)]]), ("owned", [[(1, 1)]])] and plain.label[1, 2] == "Second Wind"


def test_import_page(tmp_path, monkeypatch):
    from shelfgap import plex
    from shelfgap.app import create_app
    from shelfgap.store import Store
    app = create_app(str(tmp_path), "http://localhost:9", "t", "", 0)
    with Store(str(tmp_path)).db() as db:
        for k, y in ((1, 1990), (2, 2005)):
            db.execute("INSERT INTO items (key,type,title,year,section,original) VALUES (?,'show',?,?,1,'')", (k, f"Night Harbour ({y})", y))
    monkeypatch.setattr(plex.Plex, "__init__", lambda self, *a: None)
    monkeypatch.setattr(plex.Plex, "seasons", lambda self, k: [{"season": 1, "episodes": [{"key": 10 * k + n, "number": n, "title": t} for n, t in enumerate(("Old", "Older") if k == 1 else ("Lamp", "Glass"), 1)]}])
    ask = lambda **k: app.test_client().post("/api/import/episodes", json=k, headers={"X-Shelfgap": "1"}).get_json()  # noqa: E731
    r = ask(text="Best Night Harbour episodes\n1. Glass\n2. Lamp")
    assert [s["key"] for s in r["shows"]] == [2] and [x["picks"][0][0]["key"] for x in r["rows"]] == [22, 21]
    assert ask(text="1. Glass\n2. Lamp")["need_show"]
    assert ask(text="1. Glass\n2. Lamp", shows=[2])["shows"][0]["key"] == 2


def test_marks_that_do_not_join_two_titles():
    for line in ("Paramount+", "Q&A", "Rock&Roll", "band and", "& More", "AC+DC and", "and"):
        assert got(f"1. Lamp\n{line}\n2. Blue Glass") == [(1, "owned", [[(1, 3)]]), (2, "owned", [[(2, 2)]])]
        assert SERIES.find(line) == []
    odd = Series([dict(key=1, season=0, number=None, title="Extra (1)"), dict(key=2, season=0, number=2, title="Extra (2)"), dict(key=3, season=1, number=1, title="Q&A")])
    assert odd.find("Extra") == [[(0, 2)]] and odd.find("Q & A") == odd.find("Q&A") == [[(1, 1)]]


HARBOUR = dict(key=1, title="Night Harbour (2005)", original="", year=2005)
OLD = dict(key=2, title="Night Harbour", original="", year=1970)
LOSTED = dict(key=3, title="Adrift", original="", year=2004)
WIRE = dict(key=4, title="The Cable", original="", year=2002)
ALL = {1: SERIES, 2: Series([dict(key=900 + n, season=2, number=n, title=t) for n, t in enumerate(["Old One", "Old Two"], 1)]),
       3: Series([dict(key=700 + n, season=4, number=n, title=t) for n, t in enumerate(["The Steady", "Sails & Oars", "Pilot"], 1)]),
       4: Series([dict(key=800 + n, season=3, number=n, title=t) for n, t in enumerate(["Middle Ground", "Final Grades"], 1)])}


def mix(text):
    return [(r["rank"], r["status"], r["picks"]) for r in toplist.mixed(text, [HARBOUR, OLD, LOSTED, WIRE], lambda s: ALL[s["key"]])[0]]


MIXED = [(3, "owned", [[(1, 2, 2)]]), (2, "owned", [[(3, 4, 1)]]), (1, "owned", [[(4, 3, 1)]])]


def test_different_shows():
    for text in ('3. Night Harbour: Blue Glass (S02E02)\n2. Adrift: The Steady (S04E01)\n1. The Cable: Middle Ground (S03E01)',
                 '3. "Blue Glass" - Night Harbour\n2. "The Steady" - Adrift\n1. "Middle Ground" - The Cable',
                 '3. Night Harbour, "Blue Glass"\n2. Adrift, "The Steady"\n1. The Cable, "Middle Ground"',
                 "3. Night Harbour's “Blue Glass”\n2. Adrift’s “The Steady”\n1. The Cable’s “Middle Ground”",
                 '3. "Blue Glass" from Night Harbour\n2. "The Steady" from Adrift\n1. "Middle Ground" from The Cable',
                 '3. Blue Glass (Night Harbour, Season 2, Episode 2)\n2. The Steady (Adrift, Season 4, Episode 1)\n1. Middle Ground (The Cable, Season 3, Episode 1)',
                 '3. Night Harbour (2005) S02E02\n2. Adrift S04E01\n1. The Cable S03E01',
                 '3. Night Harbour (2005) - Blue Glass\n2. Adrift (2004) - The Steady\n1. The Cable (2002) - Middle Ground',
                 '3\nNight Harbour\nBlue Glass\nSeason 2, Episode 2\n2\nAdrift\nThe Steady\nSeason 4, Episode 1\n1\nThe Cable\nMiddle Ground\nSeason 3, Episode 1',
                 '3. Blue Glass\nNight Harbour, Season 2, Episode 2\nA glass turns blue and nobody in the whole harbour can say why it did that at night.\n2. The Steady\nAdrift, Season 4, Episode 1\n1. Middle Ground\nThe Cable, Season 3, Episode 1'):
        assert mix(text) == MIXED, text
    plain = [(None, *x[1:]) for x in MIXED]
    for text in ("Night Harbour: Blue Glass\nAdrift: The Steady\nThe Cable: Middle Ground", "Blue Glass\nNight Harbour\nThe Steady\nAdrift\nMiddle Ground\nThe Cable",
                 "Night Harbour\nBlue Glass\nAdrift\nThe Steady\nThe Cable\nMiddle Ground", "Night Harbour\nBlue Glass\nS2E2\nAdrift\nThe Steady\nS4E1\nThe Cable\nMiddle Ground\nS3E1"):
        assert mix(text) == plain, text


def test_different_shows_in_doubt():
    assert mix("1. Night Harbour S02E02\n2. Adrift S04E01")[0] == (1, "check", [[(1, 2, 2)], [(2, 2, 2)]])  # two shows with that name
    assert mix("1. Night Harbour (1970) S02E02\n2. Adrift S04E01")[0] == (1, "owned", [[(2, 2, 2)]])
    assert mix("1. Other Show: Some Title (S01E02)\n2. Adrift: The Steady") == [(1, "missing", []), (2, "owned", [[(3, 4, 1)]])]
    assert mix("1. Set Adrift in Space (Other Show, S04E01)\n2. Adrift: Sails and Oars")[0] == (1, "missing", [])  # a word in a title isn't a show
    assert mix("1. Adrift: Something New (S04E02)\n2. Adrift: Pilot")[0] == (1, "check", [[(3, 4, 2)]])
    assert mix("1. Paramount+\n2. Q&A") == [(1, "missing", []), (2, "missing", [])]


def among(text, *keys):
    shows = [s for s in (HARBOUR, OLD, LOSTED, WIRE) if s["key"] in (keys or (1, 3, 4))]
    rest = [s for s in (HARBOUR, OLD, LOSTED, WIRE) if s not in shows]
    rows = toplist.read(text, toplist.Several({s["key"]: ALL[s["key"]] for s in shows}), [s["title"] for s in shows], toplist.Shows(shows), toplist.Shows(rest))[0]
    return [(r["rank"], r["status"], r["picks"]) for r in rows]


def test_several_chosen_shows():
    for text in ("3. Blue Glass\n2. The Steady\n1. Middle Ground", '3. "Blue Glass" (2005)\nA text about it.\n2. "The Steady" (2004)\n1. "Middle Ground" (2002)',
                 "3. Night Harbour, Season 2, Episode 2\n2. Adrift, S4E1\n1. The Cable 3x01", "3\nBlue Glass\nSeason 2, Episode 2\n2\nThe Steady\nSeason 4, Episode 1\n1\nMiddle Ground\nSeason 3, Episode 1"):
        assert among(text) == MIXED, text
    plain = [(None, *x[1:]) for x in MIXED]
    for text in ("Blue Glass\nThe Steady\nMiddle Ground", "Night Harbour\nBlue Glass\nAdrift\nThe Steady\nThe Cable\nMiddle Ground", "“Blue Glass”, S2E2\n“The Steady”, S4E1\n“Middle Ground”, S3E1"):
        assert among(text) == plain, text
    assert among(mixed_up := "1. Nothing Known\n2. The Steady", 3, 4) == [(1, "missing", []), (2, "owned", [[(3, 4, 1)]])], mixed_up


def test_a_title_that_fits_two_chosen_shows(monkeypatch):
    twin = Series([dict(key=600 + n, season=4, number=n + 1, title=t) for n, t in enumerate(["Pilot", "Lone Star"])])
    monkeypatch.setitem(ALL, 4, twin)
    both = [[(3, 4, 3)], [(4, 4, 1)]]
    one, two = [[(3, 4, 3)]], [[(4, 4, 1)]]
    assert among("1. Pilot\n2. The Steady", 3, 4)[0] == (1, "check", both)
    assert among("1. Adrift: Pilot\n2. The Cable: Pilot", 3, 4) == [(1, "owned", one), (2, "owned", two)]
    assert among("1. Pilot\nAdrift\n2. Pilot (The Cable)", 3, 4) == [(1, "owned", one), (2, "owned", two)]
    assert among("1. Pilot (S4E1)\n2. The Steady", 3, 4)[0] == (1, "owned", two)
    assert among("Adrift\nPilot\nThe Steady\nThe Cable\nPilot\nLone Star", 3, 4) == [(None, "owned", p) for p in (one, [[(3, 4, 1)]], two, [[(4, 4, 2)]])]
    assert among("Pilot\nAdrift\nPilot\nThe Cable", 3, 4) == [(None, "owned", one), (None, "owned", two)]


def test_shows_that_were_not_chosen():
    assert among("1. Adrift: Blue Glass\n2. The Steady", 1, 3)[0] == (1, "check", [[(1, 2, 2)]])  # Adrift has no episode like that
    assert among("1. The Cable: Blue Glass\n2. The Steady", 1, 3)[0] == (1, "check", [[(1, 2, 2)]])  # in the library, but not chosen
    assert among("1. Other Show: Some Title (S02E02)\n2. The Steady", 1, 3)[0] == (1, "missing", [])
    assert among("1. S4E1\n2. The Steady", 1, 3)[0] == (1, "check", [[(3, 4, 1)]])


def test_short_names_of_shows_in_a_family():
    shows = [dict(key=n, title=t, original="", year=2000) for n, t in enumerate(["Far Trek", "Far Trek: Deep Moon Nine", "Far Trek: The Last Generation", "Far Trek: Rover", "Lamp: Rover"], 1)]
    each = {k: Series([dict(key=100 * k + n, season=s, number=n, title=t) for s, n, t in e]) for k, e in {
        1: [(1, 4, "The Foe Inside"), (1, 5, "Bare Time"), (1, 1, "The Trap")], 2: [(4, 1, "The Guest"), (4, 2, "The Guest House")], 3: [(3, 26, "Both Worlds, Part I"), (4, 1, "Both Worlds, Part II"), (1, 1, "Lamp")], 4: [(6, 12, "Blink"), (1, 1, "Caretaker")], 5: []}.items()}
    names = toplist.called(shows, shows)
    assert names[1] == ["Far Trek", "Far Trek: The Original Series", "The Original Series", "TOS"] and "DM9" in names[2] and names[5] == ["Lamp: Rover"]
    want = [[[(1, 1, 4)]], [[(4, 6, 12)]], [[(3, 3, 26), (3, 4, 1)]], [], [[(2, 4, 1)]]]
    for text in ('5. The Foe Inside\n"The Original Series" — Season 1, Episode 5\nSome text.\n4. Blink\n"Rover" — Season 6, Episode 12\n3. Both Worlds\n"The Last Generation" — Season 3, Episode 26 & Season 4, Episode 1\n2. Stormy Air\n"Finding" — Season 4, Episode 6\n1. The Guest\n"Deep Moon Nine" — Season 4, Episode 2',
                 '5. "The Foe Inside," 1966 ("Far Trek: The Original Series")\n4. "Blink," 1998 ("Far Trek: Rover")\n3. "Both Worlds," 1990 ("Far Trek: The Last Generation")\n2. "Stormy Air," 2020 ("Far Trek: Finding")\n1. "The Guest," 1996 ("Far Trek: Deep Moon Nine")',
                 '5. The Foe Inside (TOS)\n4. Blink (Rover)\n3. Both Worlds (TLG)\n2. Stormy Air (FIN)\n1. The Guest (DM9)'):
        chosen = shows[:4]
        rows = toplist.read(text, toplist.Several({s["key"]: each[s["key"]] for s in chosen}), [n for s in chosen for n in names[s["key"]]], toplist.Shows(chosen, shows), toplist.Shows(shows[4:], shows))[0]
        assert [r["picks"] for r in rows] == want and [r["status"] for r in rows] == ["owned"] * 3 + ["missing", "owned"], text
        rows = toplist.mixed(text, shows, lambda s: each[s["key"]])[0]
        assert [r["picks"] for r in rows] == want, text
