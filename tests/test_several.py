"""Pasted text that holds several lists. All names and titles are made up."""
import random

import pytest

from shelfgap import importer, several
from tests.test_importer import FILMS, LAYOUTS, item, page

PEOPLE = {"Ada Quill": ["Three Lanterns", "Paper Harbor", "The Quiet Mill"], "Tomas Brandt": ["Amber Road", "Who Feeds the Owls?", "Over the Top", "300"],
          "Lena Otis": ["Birth of a River", "Paper Harbor", "Winter, Again", "Half a Moon", "M"]}
MENU = "The Lantern House\nHome\nShop the Films\nCurrent\nSearch\nMenu\n"
PROSE = "I saw this one in 1998 with my sister, and it is the best and top of its kind. We talked about it all night."


def shop(name, titles, others):
    """A page like those of a film shop: the title above its number, and again below the name of the director."""
    out = [f"\n\n{MENU}{name}’s Top\n{len(titles) if len(titles) > 2 else 3}\n\n{name} is a writer whose best shows are on now, and more of them will come.\n\nDec 22, 2026\n"]
    for n, t in enumerate(titles, 1):
        button = "" if n == 2 else "    Quick Shop\n"
        out.append(f"    {t}\n{button}\n    {n}\n    Mara Voss {n}\n    {t}\n\n    {PROSE}\n" + ("\n    Another thought about it.\n" if n % 2 else ""))
    more = "".join(f"{o}’s Top 10\n{o}’s Top 10\n\nA maker of films picks what they love.\n\n— Sep 11, 2017\n" for o in others)
    return "".join(out) + "\nMore: Top Tens\n" + more + "Shop the Films\n\n    All Films\n    Top 10 Lists\n    Essays\n\n" + MENU


def got(text, items=()):
    return [(p["name"], [e["title"] for e in p["entries"]]) for p in importer.read_several(text, items)]


def test_pages_after_one_another():
    names = list(PEOPLE)
    text = "".join(shop(n, t, ["Otto Reyes", *(x for x in names if x != n)]) for n, t in PEOPLE.items())
    # Words of the menu and a name are titles in the library as well, and that must not lead it astray.
    for items in ([], [item(1, "Home", 2015), item(2, "Paper Harbor", 1990), item(3, "Current", 2001), item(4, "Mara Voss 1", 1980)]):
        lists = importer.read_several(text, items)
        assert [(p["name"], [e["title"] for e in p["entries"]]) for p in lists] == list(PEOPLE.items())
        assert all(e["rank"] == n and e["year"] is None for p in lists for n, e in enumerate(p["entries"], 1))
    assert lists[0]["title"] == "Ada Quill’s Top 3"
    assert several.folder(text, several.split(text)) == "The Lantern House"
    lines = text.split("\n")
    assert all(p["entries"][-1]["title"] in "\n".join(lines[p["start"]:p["end"]]) for p in lists)


def test_one_page_alone():
    text = shop("Ada Quill", PEOPLE["Ada Quill"], ["Otto Reyes", "Lena Otis", "Tomas Brandt"])
    assert got(text) == []
    entries, left = importer.read(text)
    assert [(e["title"], e["rank"], e["year"]) for e in entries] == [(t, n, None) for n, t in enumerate(PEOPLE["Ada Quill"], 1)]
    assert "Mara Voss 1" in [x["text"] for x in left] and "Paper Harbor" not in [x["text"] for x in left]


HEADS = {"possessive": lambda n: f"{n}'s favorite films", "by": lambda n: f"Top 10 films by {n}", "before": lambda n: f"{n}: Top 10", "after": lambda n: f"Best Films – {n}", "markdown": lambda n: f"## {n}’s Top 10"}
ENTRIES = {"numbers": lambda n, t: f"{n}. {t}", "hash": lambda n, t: f"#{n} {t}", "years": lambda n, t: f"{n}. {t} (19{60 + n})", "plain": lambda n, t: t, "apart": lambda n, t: f"{n}\n{t}\n19{60 + n}\n{PROSE}"}


@pytest.mark.parametrize("head", HEADS)
@pytest.mark.parametrize("entry", ENTRIES)
def test_other_ways_to_write_them(head, entry):
    text = "\n".join(HEADS[head](n) + "\n\n" + "\n".join(ENTRIES[entry](k, x) for k, x in enumerate(t, 1)) + "\n" for n, t in PEOPLE.items())
    lists = got(text)
    assert [t for _, t in lists] == list(PEOPLE.values())
    assert [n for n, _ in lists] == list(PEOPLE)


def test_countdowns_ties_and_no_names():
    text = "The 1970s\n\n3. Amber Road\n2. Half a Moon\n1. Paper Harbor\n\nThe 1980s\n\n4. Winter, Again\n3. Red Door\n2. Blue Door\n1. M\n"
    assert got(text) == [("The 1970s", ["Amber Road", "Half a Moon", "Paper Harbor"]), ("The 1980s", ["Winter, Again", "Red Door", "Blue Door", "M"])]
    text = "1. Amber Road\n2. Half a Moon\n2. Paper Harbor\n4. Red Door\n1. Winter, Again\n2. Blue Door\n3. M"
    assert got(text) == [("List 1", ["Amber Road", "Half a Moon", "Paper Harbor", "Red Door"]), ("List 2", ["Winter, Again", "Blue Door", "M"])]


def test_one_list_stays_one():
    for name, entry in LAYOUTS.items():
        assert got(page(entry)) == [], name
    for text in ("\n".join(f"{t} ({y})" for t, y in FILMS), "\n".join(f"{n}. {t}" for n, (t, _) in enumerate(FILMS * 3, 1)), "", "Title,Year\nHeat,1995\nTop Gun,1986",
                 "Top Gun\nThe Best Years of Our Lives\nBest in Show\nTop Hat\nTop Five\nThe Best Man\nThe Best Offer\nTop Secret!",
                 "Best Picture: Paper Harbor\nBest Director: Ada Quill\nBest Actor: Otto Reyes\nBest Song: Half a Moon"):
        assert got(text) == [], text
    # Over the Top is a title with its number below it, not a heading that was cut in two.
    assert several.join(["Half a Moon", "2", "Over the Top", "3", "M", "4"])[2:4] == ["Over the Top", "3"]


def test_never_fails_or_loses_lines():
    rng = random.Random(5)
    bits = ["1", "2", "3", "1. A", "2. B C", "3. D", "Ada’s Top", "10", "Bo’s Top 10", "", "", "Heat (1995)", "#1", "#2", "Best: x", PROSE, "## Top 5", "’s best", "7", "0"]
    for _ in range(1500):
        text = "\n".join(rng.choice(bits) for _ in range(rng.randint(1, 40)))
        parts = several.split(text)
        assert len(parts) != 1 and all(p["name"] for p in parts)
        if parts:
            assert all(a["end"] <= b["start"] for a, b in zip(parts, parts[1:])) and parts[-1]["end"] <= text.count("\n") + 1
        importer.read(text)
