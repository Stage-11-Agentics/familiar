"""Wave 12, the person card's links (the conference data, Dec 2): a person's `links` and `x_bio` carried on the card,
markdown links kept in `one_line`, `lately` and the openers for the phone and shown as their names wherever text is
plain, and the dossier's opening keeping its web links."""
import json
import re
import time

import pytest

from familiar import canon as fcanon
from familiar import people as fp
from familiar import research


def entry(**extra):
    return {"slug": "pat-attendee", "name": "Pat Attendee", "one_line": "Builds tools.", **extra}


def card(tmp_path, *people):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": list(people)}))
    ppl = fp.load(path)
    return ppl, {p["slug"]: ppl.card(p) for p in ppl.people}


# --- links ------------------------------------------------------------------------------------------------------------

def test_links_keep_only_web_addresses_in_the_files_order():
    raw = [
        {"kind": " X ", "url": " https://x.com/pat ", "label": " Pat  on\nX "},
        {"kind": "schedule", "url": "https://example.org/s/1", "label": "Sat Dec 5, 5:10 PM, Stage 2: Title"},
        {"kind": "mastodon", "url": "https://m.social/@pat"},               # an unknown kind, no label
        {"kind": 7, "url": "http://pat.example", "label": "  "},                  # kind not a string, label blank
        {"url": "https://pat.example/a", "label": ["x"]},                         # no kind, label not a string
        {"kind": "site", "url": "https://x.com/pat", "label": "again"},       # the same url (trimmed) again
        {"kind": "site", "url": "ftp://pat.example"}, {"kind": "site", "url": "https://"},
        {"kind": "site", "url": "mailto:pat@pat.example"}, {"kind": "site", "url": "javascript:alert(1)"},
        {"kind": "site", "url": "https://pat .example"}, {"kind": "site", "url": "http://[::1"},
        {"kind": "site", "url": "pat.example"}, {"kind": "site", "url": 5}, {"kind": "site", "url": None},
        {"kind": "site"}, "https://pat.example/b", 3, None, ["https://pat.example/c"],
    ]
    assert fp.links(entry(links=raw)) == [
        {"kind": "x", "url": "https://x.com/pat", "label": "Pat on X"},
        {"kind": "schedule", "url": "https://example.org/s/1", "label": "Sat Dec 5, 5:10 PM, Stage 2: Title"},
        {"kind": "other", "url": "https://m.social/@pat"},
        {"kind": "other", "url": "http://pat.example"},
        {"kind": "other", "url": "https://pat.example/a"}]
    for kind in fp.LINK_KINDS:
        assert fp.links(entry(links=[{"kind": kind.upper(), "url": "https://a.b"}]))[0]["kind"] == kind


@pytest.mark.parametrize("value", [None, "https://pat.example", {"url": "https://pat.example"}, 3, True, []])
def test_links_of_the_wrong_type_are_none(value):
    assert fp.links(entry(links=value)) == []
    assert fp.links(entry()) == []


def test_at_most_forty_links():
    raw = [{"kind": "site", "url": f"https://pat.example/{i}"} for i in range(45)]
    got = fp.links(entry(links=[{"url": "bad"}] + raw))
    assert len(got) == fp.MAX_LINKS == 40 and [x["url"] for x in got] == [x["url"] for x in raw[:40]]


@pytest.mark.parametrize("links", [[{"kind": ["x"], "url": "https://a.b", "label": {"t": 1}}], [7], "x", {"a": 1},
                                   [{"url": "http://[::1"}]])
def test_bad_links_never_cost_anyone_their_card(tmp_path, links):
    _, cards = card(tmp_path, entry(links=links))
    assert cards["pat-attendee"]["person"]["name"] == "Pat Attendee"


def test_an_attendee_with_no_photo_openers_or_talks_is_carded(tmp_path):
    attendee = {"name": "Pat Attendee", "kind": "attendee", "one_line": "Builds [tools](https://pat.example) for labs.",
                "lately": "Wrote [a post](https://pat.example/post).",
                "links": [{"kind": "site", "url": "https://pat.example", "label": "pat.example"}]}
    ppl, cards = card(tmp_path, attendee)
    assert [(p["slug"], heard) for p, heard, _ in ppl.named_as("I'm Pat Attendee.")] == [("pat-attendee", "introduced")]
    got = cards["pat-attendee"]
    person = got["person"]
    assert got["text"] == "Pat Attendee. Builds tools for labs." and got["photo_url"] is None
    assert (person["openers"], person["photo"], person["talks"], person["speaking"]) == ([], None, [], None)
    assert person["links"] == [{"kind": "site", "url": "https://pat.example", "label": "pat.example"}]
    assert (person["x_bio"], person["site_profile"], person["look_for"]) == ("", None, "")


# --- plain where text is plain, markdown where the phone shows it ----------------------------------------------------

def test_the_cards_text_is_plain_and_the_fields_keep_their_links(tmp_path):
    one_line = "Runs [Shared Memory Lab](https://sml.org/a_(b)) with [Ines](https://ines.dev)."
    opener = "Ask about [the March paper](https://arxiv.org/abs/1)."
    _, cards = card(tmp_path, entry(one_line=one_line, lately="Shipped [v2](https://sml.org/v2).",
                                    openers=[opener]))
    got = cards["pat-attendee"]
    assert got["text"] == "Pat Attendee. Runs Shared Memory Lab with Ines."
    assert (got["person"]["one_line"], got["person"]["lately"], got["person"]["openers"]) == (
        one_line, "Shipped [v2](https://sml.org/v2).", [opener])
    _, cards = card(tmp_path, entry(one_line="[word](https://a.b) " * 60))
    assert len(cards["pat-attendee"]["text"].split()) < 40 and "](" not in cards["pat-attendee"]["text"]


def test_link_text():
    assert research.link_text("A [lab](https://x.y) and [b](c) [](d) [x] (y) [z](") == "A lab and b  [x] (y) [z]("
    assert research.link_text("See [[PDF] A paper](https://x.y/a).") == "See PDF A paper."


def test_the_roster_shows_one_line_as_plain_text(tmp_path):
    ppl, _ = card(tmp_path, entry(one_line="Builds [tools](https://pat.example) for labs."))
    room = fcanon.room(ppl)
    assert "- Pat Attendee: Builds tools for labs." in room and "pat.example" not in room


def test_x_bio():
    bio = {"handle": "@pat", "bio": "  First  line.\n\nSecond\tline.\nThird. \n", "read": "2026-12-02"}
    assert fp.x_bio(entry(x_bio=bio)) == "First line.\n\nSecond line.\n\nThird."
    for bad in (None, "a bio", ["a"], {"bio": 3}, {"handle": "@pat"}, {"bio": "  \n "}):
        assert fp.x_bio(entry(x_bio=bad)) == "", bad
    assert fp.x_bio(entry()) == ""


def test_the_card_carries_x_bio(tmp_path):
    _, cards = card(tmp_path, entry(x_bio={"handle": "@pat", "bio": "Builds.\nShips.", "read": "x"}),
                    entry(slug="ines", name="Ines Okonkwo", x_bio=[1]))
    assert cards["pat-attendee"]["person"]["x_bio"] == "Builds.\n\nShips."
    assert cards["ines"]["person"]["x_bio"] == ""


# --- the dossier's opening keeps its web links ----------------------------------------------------------------------

def opening(tmp_path, body):
    (tmp_path / "x.md").write_text("---\nname: X\n---\n## Who\n" + body)
    return research.dossier_opening(tmp_path, "x")["paragraphs"]


WRITTEN = re.compile(r"\[[^\[\]]{1,300}\]\([^()\s]{1,1000}\)")   # a kept link as the opening writes it


def shown(paragraphs):
    return sum(len(research.link_text(p)) for p in paragraphs)


@pytest.mark.parametrize("body, kept", [
    ("She runs a [lab](https://x.y) [3] and [17](https://x.y/c) here.",                   # a citation's link goes
     "She runs a [lab](https://x.y) and here."),
    ("A [**big** lab](<https://x.y/a> \"Title\") and [b](https://x.y/b 'T').",             # title and brackets go
     "A [big lab](https://x.y/a) and [b](https://x.y/b)."),
    ("See https://x.y/a/. Or (www.x.y/b), and https://x.y/c_(d); then <mailto:a@b.c> or [mail](mailto:a@b.c).",
     "See [x.y/a](https://x.y/a/). Or ([www.x.y/b](https://www.x.y/b)), and [x.y/c_(d)](https://x.y/c_%28d%29); "
     "then or mail."),
    ("[rel](/people/x), [anchor](#who), [ftp](ftp://x.y), [js](javascript:alert(1)) and [](https://x.y).",
     "rel, anchor, ftp, js and."),
    ("Kept as written: [a](https://x.y/**b**/c), [c](https://x.y/a_[1]_b) and <https://x.y/q?a=1&b=*2*>.",
     "Kept as written: [a](https://x.y/**b**/c), [c](https://x.y/a_[1]_b) and [x.y/q](https://x.y/q?a=1&b=*2*)."),
    ("*She runs a [lab](https://x.y/a*b) here.* ![cat](https://x.y/c.png)",              # emphasis around a link
     "She runs a [lab](https://x.y/a*b) here."),
    ("[See https://x.y/a](mailto:a@b.c) now.", "See [x.y/a](https://x.y/a) now."),       # a non-web link's text
    ("Nested [[PDF] a [b] c](https://ex.com) and `https://ex.com/d`.",                   # brackets in a link's text
     "Nested [PDF a b c](https://ex.com) and `[ex.com/d](https://ex.com/d)`."),
])
def test_the_opening_keeps_web_links(tmp_path, body, kept):
    assert opening(tmp_path, body + "\n") == [kept]


def test_a_cut_never_falls_inside_a_link(tmp_path):
    link = "[" + "a" * 100 + "](https://x.y/long)"
    got = opening(tmp_path, "word " * 470 + link + " tail.\n")
    assert got == ["word " * 469 + "word…"]
    got = opening(tmp_path, "[lab](https://x.y) " + "word " * 600 + "\n")     # cut in the plain text after a link
    assert got[0].startswith("[lab](https://x.y) word ") and got[0].endswith(" word…")
    assert shown(got) <= research.OPENING_CAP


def test_the_cap_counts_what_shows(tmp_path):
    text = " ".join(f"[{chr(97 + i) * 300}](https://x.y/{'p' * 900})" for i in range(10))
    got = opening(tmp_path, text + "\n")
    assert len(got) == 1 and got[0].count("](https://x.y/") == 7 and got[0].endswith(")…")
    assert shown(got) <= research.OPENING_CAP < len(got[0])
    few = " ".join(f"[n{i}](https://x.y/{'p' * 900})" for i in range(15))            # long addresses, little shown
    assert opening(tmp_path, few + "\n") == [few]


def test_nothing_follows_a_cut_paragraph(tmp_path):
    link = "[" + "a" * 300 + "](https://x.y)"
    got = opening(tmp_path, "word " * 340 + "\n\n" + "word " * 120 + link + " more.\n\nThird.\n")
    assert len(got) == 2 and got[1] == "word " * 119 + "word…" and shown(got) <= research.OPENING_CAP


def test_no_dossier_with_links_takes_long_to_open(tmp_path):
    for bad in (("[a](https://x.y/" + "b" * 900 + ") ") * 20, ("[a](https://x.y/" + "b" * 990 + ") ") * 19,
                "https://" + "a" * 19_000, "www." * 4_700,
                "<https://" + "a" * 18_000, "https://x.y/" + ")" * 18_000, "https://x.y/" + "(" * 18_000,
                ("[" + "a" * 299 + "](https://x.y) ") * 60, "[a](" + "https://x.y/" * 1_500,
                "[a](https://x.y/(" * 1_000, "[1](https://x.y) " * 1_100, "\ue000[a](https://x.y)" * 900):
        (tmp_path / "x.md").write_text("## Who\n" + bad + "\n")
        start = time.monotonic()
        got = research.dossier_opening(tmp_path, "x")
        assert time.monotonic() - start < 1.0, bad[:12]
        assert shown(got["paragraphs"]) <= research.OPENING_CAP and "\ue000" not in "".join(got["paragraphs"])
        for paragraph in got["paragraphs"]:     # every kept link reads back as one; no address is left outside one
            assert not re.search(r"https?://|www\.", WRITTEN.sub("", paragraph)), bad[:12]
