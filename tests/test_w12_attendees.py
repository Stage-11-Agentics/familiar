"""(w12) Attendees: carded only on their exact full name, never on the roster, never in anyone else's way."""
import asyncio
import gc
import json
import statistics
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w14_talks import FakeDay, at

from familiar import canon, listener, server, stt
from familiar import people as fp
from familiar import speakers as fspeakers
from familiar import talks as ft
from familiar.store import CARDS, Session

SPEAKERS = [
    {"slug": "marlow-prentice", "name": "Marlow Prentice", "one_line": "Builds tide gauges.",
     "photos": [{"src": "photos/s.jpg"}], "openers": ["Hi?"], "sounds_like": ["Marlow Prentiss"]},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies shared memory."},
    {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
    {"slug": "petra-j-brandt", "name": "Petra J. Brandt"},
    {"slug": "saoirse-brennan", "name": "Saoirse Brennan", "speakable": False},
    {"slug": "other-benedikt", "name": "Benedikt", "kind": "other"},
]


def attendee(n, name, **extra):
    return {"slug": f"attendee-{n}", "name": name, "kind": "attendee", "site_profile": {"line": "Researcher",
            "links": ["https://example.org"], "url": f"https://tickets.example.org/people/{n}"},
            "lately": "Posts about agents.", **extra}


ATTENDEES = [
    attendee(1, "Theo Brandvold"),
    attendee(2, "Mara Lindqvist"),                    # shares a speaker's first name
    attendee(3, "Marlow Prentice"),                     # a speaker's full name
    attendee(4, "Petra Brandt"),                         # a speaker's first and last words
    attendee(5, "Halvard Ystad (Hal)"),
    attendee(6, 'Juniper "June" Solberg'),
    attendee(7, "Rafferty Roux, @irisflowers on X"),
    attendee(8, "Wendell"),                             # one word: a first name alone
    attendee(9, "Zoë Ångström"),
    attendee(10, "Dorian Ames Calderwood"),
    attendee(11, "Benedikt Shore"),                      # goes on from someone else's one-word name
    attendee(12, "Ines Sandoval", sounds_like=["Inez"]),
    attendee(13, "Pia Novak"), attendee(14, "Pia Novak"),  # two share a name: it names no one
    attendee(15, "Theodora Fenwick", openers=["What are you building?"]),
    {**attendee(16, "Mira"), "slug": "mira"},        # a slug and a name that are a speaker's
    {**attendee(17, "Orla Pembrook"), "slug": "mara-quillfeather"},  # another name with a speaker's slug
    attendee(18, "Daniel Marlow"),                    # runs on into a speaker's name: `Daniel Marlow Prentice`
    attendee(19, "Ian Mira"),                        # holds a speaker's one-word name
]


@pytest.fixture
def files(tmp_path):
    (tmp_path / "photos").mkdir()
    (tmp_path / "photos" / "s.jpg").write_bytes(b"\xff\xd8jpeg")
    both, alone = tmp_path / "people.json", tmp_path / "speakers.json"
    both.write_text(json.dumps({"people": SPEAKERS + ATTENDEES}))
    alone.write_text(json.dumps({"people": SPEAKERS}))
    return both, alone


def named(ppl, text):
    """Who a line cards: the person-card paths' read (T5: `cards=True`)."""
    return [(p["slug"], heard, heard_as) for p, heard, heard_as in ppl.named_as(text, cards=True)]


def test_an_attendees_exact_name_cards_them(files):
    ppl = fp.load(files[0])
    for text, slug in [("I talked with Theo Brandvold yesterday.", "attendee-1"),
                       ("i talked with theo brandvold", "attendee-1"), ("THEO BRANDVOLD!", "attendee-1"),
                       ("Theo Brandvold's talk ran long.", "attendee-1"), ("so, theo-brandvold, right", "attendee-1"),
                       ("Have you met Mara Lindqvist?", "attendee-2"), ("we saw zoe angstrom there", "attendee-9"),
                       ("Halvard Ystad was here.", "attendee-5"), ("Juniper Solberg said so.", "attendee-6"),
                       ("Ask Rafferty Roux.", "attendee-7"), ("Dorian Ames Calderwood, hi", "attendee-10"),
                       ("Ines Sandoval came", "attendee-12")]:
        assert named(ppl, text) == [(slug, "mentioned", None)], text
    assert named(ppl, "Hi, I'm Theo Brandvold.") == [("attendee-1", "introduced", None)]
    assert named(ppl, "And this is Mara Lindqvist") == [("attendee-2", "introduced", None)]
    # (T5) `Mara` alone is attendee Mara Lindqvist's first name too: it names no one.
    assert named(ppl, "I'm Mara, and this is Theo Brandvold.") == [("attendee-1", "introduced", None)]


def test_nothing_but_the_exact_name_cards_an_attendee(files):
    ppl = fp.load(files[0])
    for text in ("Have you met Theo yet?", "I'm Theo.", "Hi, this is Theo from the lab.", "Theo.", "Oh, meet Theo!",
                 "I saw Brandvold at lunch.", "I saw Theo Brandvolt there.", "I'm Theo Brandvolt.",
                 "Teo Brandvold", "Ines Zandoval", "I met Inez today.", "Inez.",
                 "I met Wendell today.", "I'm Wendell.", "Wendell.", "Halvard", "I'm Hal.", "June Solberg",
                 "I follow Irisflowers on X.", "Ben", "Dorian Calderwood, hi", "Pia Novak", "I'm Pia Novak.",
                 "Theodora Fenvick"):
        assert [s for s, _, _ in named(ppl, text) if s.startswith("attendee-")] == [], text


def test_everyone_else_matches_as_before(files):
    ppl, before = fp.load(files[0]), fp.load(files[1])
    lines = ["I met Marlow today.", "I'm Marlow.", "Marlow Prentice spoke.", "I'm Marlow Prentice.",
             "Marlow Brentice spoke.", "I'm Marlow Brentice.", "Marlow Prentiss spoke.", "Petra Brandt wrote it.",
             "I'm Petra Brandt.", "I'm Petra.", "Hi there, Myra.", "Myra.", "I met Mira.", "Benedikt.",
             "I saw Benedikt there.", "Saoirse Brennan", "Saoirse, hi", "Mara Quillfeather's book",
             "I'm Mara Lindqvist", "meet Petra J. Brandt", "Mara Quillfeather and Theo Brandvold"]
    for text in lines:
        assert [x for x in named(ppl, text) if not x[0].startswith("attendee-")] == named(before, text), text
    assert named(ppl, "Marlow Prentice spoke.") == [("marlow-prentice", "mentioned", None)]
    assert named(ppl, "Petra Brandt wrote it.") == [("petra-j-brandt", "mentioned", None)]
    assert named(ppl, "I'm Marlow.") == [("marlow-prentice", "introduced", None)]  # attendee Marlow Prentice is him
    assert named(ppl, "Benedikt Shore") == [("attendee-11", "mentioned", None)]  # (w12) their own full name wins
    assert named(ppl, "I'm Mara Lindqvist") == [("attendee-2", "introduced", None)]
    # (T5) But for a first name alone that an attendee shares (`Mara`: Mara Lindqvist): it names no one now.
    for text in ("I met Mara today.", "I'm Mara.", "Mara."):
        assert named(before, text) != [] and named(ppl, text) == [], text
    assert named(ppl, "Marlow and Mara and Mira") == [("mira", "mentioned", None)]


def test_the_roster_and_the_names_prompt_leave_attendees_out(files):
    ppl, before = fp.load(files[0]), fp.load(files[1])
    room = canon.room(ppl, "the Harbor Conference")
    assert room == canon.room(before, "the Harbor Conference")
    assert [ln for ln in room.splitlines() if ln.startswith("- ")] == [
        '- Marlow Prentice (speech-to-text has written it "Marlow Prentiss"): Builds tide gauges.',
        "- Mara Quillfeather: Studies shared memory.", '- Mira (speech-to-text has written it "Myra")',
        "- Petra J. Brandt", "- Benedikt"]
    assert stt.prompt_names(ppl, limit=10_000) == stt.prompt_names(before, limit=10_000)
    assert stt.prompt_names(ppl, limit=10_000) == ["Marlow Prentice", "Mara Quillfeather", "Mira", "Petra J. Brandt",
                                                   "Benedikt"]
    assert fp.is_attendee({"kind": " Attendee "}) and not fp.is_attendee({"kind": "other"})
    assert not fp.is_attendee({}) and not fp.is_attendee({"kind": ["attendee"]})


def test_an_attendees_card_and_photo(files, tmp_path, monkeypatch):
    ppl = fp.load(files[0])
    card = ppl.card(ppl.by_slug["attendee-1"], "mentioned")
    assert card["text"] == "Theo Brandvold." and card["photo_url"] is None
    p = card["person"]
    assert (p["photo"], p["openers"], p["talks"], p["speaking"], p["lately"]) == (None, [], [], None,
                                                                                    "Posts about agents.")
    assert p["site_profile"] == {"line": "Researcher", "about": "", "links": ["https://example.org"],
                                 "url": "https://tickets.example.org/people/1"}
    assert ppl.card(ppl.by_slug["attendee-15"])["person"]["openers"] == ["What are you building?"]
    assert not fp.is_attendee(ppl.by_slug["mira"]) and ppl.by_slug["marlow-prentice"] is not ppl.by_slug["attendee-3"]
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(files[0]))

    async def scenario() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            for slug in ("attendee-1", "attendee-3", "attendee-15"):
                assert (await client.get(f"/people/{slug}/photo")).status == 404, slug
            r = await client.get("/people/marlow-prentice/photo")
            assert r.status == 200 and await r.read() == b"\xff\xd8jpeg"

    asyncio.run(scenario())


SYLLABLES = ("ka", "lo", "mi", "ren", "do", "sa", "vi", "tor", "el", "an", "bri", "quin", "ash", "ju", "nor", "pel")


def synthetic(k: int) -> str:
    a, b, c, d = (SYLLABLES[(k // 16 ** j) % 16] for j in range(4))
    return f"{(a + c).title()} {(b + d + a).title()}"


def test_312_people_load_and_match_well_under_a_millisecond_a_line(tmp_path):
    names = [synthetic(k * 37) for k in range(312)]
    people = [{"name": n, "sounds_like": [n.split()[0][:-1]]} for n in names[:62]]
    people += [attendee(k, n) for k, n in enumerate(names[62:])]
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": people}))
    t0 = time.perf_counter()
    ppl = fp.load(path)
    load_ms = (time.perf_counter() - t0) * 1000
    assert len(ppl.people) == 312 and load_ms < 312 * 0.3, load_ms
    filler = ("so after the panel I went over and talked with a few people about what the conference should do next "
              "year and somebody said the room was far too warm but the coffee was good").split()
    lines = []
    for k, n in enumerate(names):
        cut = k % len(filler)
        lines += [" ".join(filler[:cut] + [n] + filler[cut:]), f"I'm {n.split()[0]}.", " ".join(filler)]
    times = []
    gc.disable()                                           # each line's cost, best of three: not the machine's noise
    try:
        for text in lines:
            best = float("inf")
            for _ in range(3):
                t0 = time.perf_counter()
                ppl.named_as(text)
                best = min(best, (time.perf_counter() - t0) * 1000)
            times.append(best)
    finally:
        gc.enable()
    assert statistics.mean(times) < 0.5 and statistics.median(times) < 0.5, (statistics.mean(times), max(times))
    hits = [ppl.named_as(f"I talked with {n} today") for n in names]
    assert all(len(h) == 1 and h[0][0]["name"] == n for h, n in zip(hits, names, strict=True))


def test_where_names_overlap_or_hold_one_another(files):
    ppl, before = fp.load(files[0]), fp.load(files[1])
    assert named(ppl, "I met Daniel Marlow Prentice today.") == [("marlow-prentice", "mentioned", None)]
    assert named(ppl, "I met Daniel Marlow today.") == [("attendee-18", "mentioned", None)]
    assert named(before, "I met Daniel Marlow today.") == [("marlow-prentice", "mentioned", None)]  # his first name
    assert named(ppl, "I met Ian Mira.") == [("attendee-19", "mentioned", None)]     # the longer name wins
    assert named(before, "I met Ian Mira.") == [("mira", "mentioned", None)]
    assert named(ppl, "I'm Theo Brandvold and this is Marlow.") == [("attendee-1", "introduced", None),
                                                                    ("marlow-prentice", "introduced", None)]
    assert named(ppl, "I'm Theo Brandvold and this is Mara.") == [("attendee-1", "introduced", None)]   # (T5)
    assert named(ppl, "Orla Pembrook asked first.") == []                            # her slug is a speaker's
    assert ppl.by_slug["mara-quillfeather"]["name"] == "Mara Quillfeather"
    assert named(ppl, "Mara Quillfeather asked first.") == [("mara-quillfeather", "mentioned", None)]


# (w12) An attendee's full name said exactly beats a shorter name of someone else at that place; a name of someone else
# that covers as many words or more still wins. Shaped as a people file may be: the speaker `corwin` (in lower case,
# with a `sounds_like` of its own) and `other-benedikt` (`benedikt`), each a one-word name that an attendee's full name
# goes on from.
SHORTER = [
    {"slug": "corwin", "name": "corwin", "sounds_like": ["Corwen"]},
    {"slug": "other-benedikt", "name": "benedikt", "kind": "other", "shown_as": "benedikt"},
    {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
    {"slug": "marlow-prentice", "name": "Marlow Prentice", "sounds_like": ["Marlow Prentiss"]},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather"},
    {"slug": "wren-adair-hale", "name": "Wren Adair Hale"},
    {"slug": "other-gideon-okonkwo", "name": "Gideon Okonkwo", "kind": "other"},
    attendee(9001, "Corwin Kole"), attendee(9002, "Benedikt Shore"),
    attendee(1, "Myra Okoro"),                     # goes on from a one-word `sounds_like` (a guard: such an entry
    attendee(2, "Marlow Brentice Price"),              # or a letter-off name never has a capital after it, so never
    attendee(3, "Mara Quillfeather Stone"),          # stood in an attendee's way); goes on from a speaker's full name
    attendee(4, "Wren Adair"),                       # inside a speaker's longer name
    attendee(5, "Gideon Okonkwo"),                   # someone else's full name, as many words
    attendee(6, "Marlow Prentiss"),                    # someone else's `sounds_like`, as many words
    attendee(7, "Marlow Brentice"),                    # someone else's name a letter off, as many words
]


def test_an_attendees_exact_name_beats_a_shorter_name_of_someone_else(tmp_path):
    both, alone = tmp_path / "people.json", tmp_path / "others.json"
    both.write_text(json.dumps({"people": SHORTER}))
    alone.write_text(json.dumps({"people": [p for p in SHORTER if not fp.is_attendee(p)]}))
    ppl, before = fp.load(both), fp.load(alone)
    for text, want in [
            ("I talked with Corwin Kole yesterday.", [("attendee-9001", "mentioned", None)]),
            ("i talked with corwin kole", [("attendee-9001", "mentioned", None)]),
            ("Corwin Kole's talk ran long.", [("attendee-9001", "mentioned", None)]),
            ("Hi, I'm Corwin Kole.", [("attendee-9001", "introduced", None)]),
            ("And this is Benedikt Shore!", [("attendee-9002", "introduced", None)]),
            ("We sat with Benedikt Shore at lunch.", [("attendee-9002", "mentioned", None)]),
            ("I'm Benedikt Shore and this is Corwin.", [("attendee-9002", "introduced", None),
                                                      ("corwin", "introduced", None)]),
            ("I met Myra Okoro today.", [("attendee-1", "mentioned", None)]),
            ("I'm Marlow Brentice Price.", [("attendee-2", "introduced", None)]),
            ("Mara Quillfeather Stone asked first.", [("attendee-3", "mentioned", None)]),
            ("I talked with Wren Adair today.", [("attendee-4", "mentioned", None)])]:
        assert named(ppl, text) == want, text
    for text, want in [                              # the shorter names alone, and the names as long or longer
            ("Corwin.", [("corwin", "mentioned", None)]), ("I'm Corwin.", [("corwin", "introduced", None)]),
            ("I talked with Corwin yesterday.", [("corwin", "mentioned", None)]),
            ("I met Corwen today.", [("corwin", "mentioned", "Corwen")]),
            ("Benedikt.", [("other-benedikt", "mentioned", None)]),
            ("I saw Benedikt there.", [("other-benedikt", "mentioned", None)]),
            ("I'm Benedikt.", [("other-benedikt", "introduced", None)]), ("Myra.", [("mira", "mentioned", "Myra")]),
            ("Marlow Brentice spoke.", [("marlow-prentice", "mentioned", "Marlow Brentice")]),
            ("Marlow Prentiss spoke.", [("marlow-prentice", "mentioned", "Marlow Prentiss")]),
            ("Mara Quillfeather asked first.", [("mara-quillfeather", "mentioned", None)]),
            ("I talked with Wren Adair Hale today.", [("wren-adair-hale", "mentioned", None)]),
            ("I met Gideon Okonkwo.", [("other-gideon-okonkwo", "mentioned", None)]),
            ("I'm Gideon Okonkwo.", [("other-gideon-okonkwo", "introduced", None)])]:
        assert named(ppl, text) == named(before, text) == want, text


# (T5, the code audit of Dec 3) A first name alone that any attendee shares names no one: attendee Talia saying "I'm
# Talia" showed speaker Talia Quinterra's card as introduced. Full names still card, a first name no attendee has still
# cards its speaker, and an attendee who is the speaker himself (his whole name, or his slug) takes nothing from him.
def test_a_first_name_an_attendee_shares_names_no_one(tmp_path):
    speakers = [{"slug": "talia-quinterra", "name": "Talia Quinterra"}, {"slug": "henrike-vos", "name": "Henrike Vos"}]
    path, before_path = tmp_path / "people.json", tmp_path / "speakers.json"
    path.write_text(json.dumps({"people": speakers + [attendee(1, "Talia Osei"), attendee(2, "Henrike Vos")]}))
    before_path.write_text(json.dumps({"people": speakers}))
    ppl, before = fp.load(path), fp.load(before_path)
    assert named(before, "I'm Talia.") == [("talia-quinterra", "introduced", None)]           # the control
    for text in ("I'm Talia.", "So I'm Talia, I run a lab.", "Hi, this is Talia.", "I met Talia today.", "Talia.",
                 "Thanks Talia, that was great."):
        assert named(ppl, text) == [], text
    assert named(ppl, "I'm Talia Quinterra.") == [("talia-quinterra", "introduced", None)]
    assert named(ppl, "I met Talia Quinterra today.") == [("talia-quinterra", "mentioned", None)]
    assert named(ppl, "I'm Talia Osei.") == [("attendee-1", "introduced", None)]
    assert named(ppl, "I'm Henrike.") == [("henrike-vos", "introduced", None)]           # attendee Henrike Vos is her
    assert named(ppl, "I met Henrike today.") == [("henrike-vos", "mentioned", None)]
    assert named(ppl, "I'm Talia, and this is Henrike.") == [("henrike-vos", "introduced", None)]

    his_slug = {**attendee(4, "Talia Q."), "slug": "talia-quinterra"}
    path.write_text(json.dumps({"people": speakers + [attendee(3, "Talia"), his_slug]}))
    assert named(fp.load(path), "I'm Talia.") == []                                      # a one-word attendee Talia
    path.write_text(json.dumps({"people": speakers + [his_slug]}))
    assert named(fp.load(path), "I'm Talia.") == [("talia-quinterra", "introduced", None)]     # his slug: him


# (T5, the verify of e34e530e) The attendee rule is the person cards' alone: a voice's name and the talk's namings read
# a first name as they always did. Speaker Lisbet Harrowgate (Stage 2) and Ambrus Telford (Stage 1) both at 3:10 PM Sun;
# attendee Lisbet Quaile shares Lisbet's first name.
def speakers_and_a_namesake(tmp_path):
    def talk(stage):
        return [{"date": "2026-12-06", "start": "15:10", "end": "15:40", "stage": stage, "title": ""}]
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [
        {"slug": "lisbet-harrowgate", "name": "Lisbet Harrowgate", "talks": talk("Stage 2")},
        {"slug": "ambrus-telford", "name": "Ambrus Telford", "talks": talk("Stage 1")},
        attendee(1, "Lisbet Quaile")]}))
    return fp.load(path)


def test_a_first_name_an_attendee_shares_still_names_a_voice(tmp_path):
    ppl = speakers_and_a_namesake(tmp_path)
    assert named(ppl, "Hi, I'm Lisbet.") == []                                            # no card
    assert fspeakers.says_who("Hi, I'm Lisbet.", ppl) == ("Lisbet", None)   # the voice is Lisbet, as on main
    assert fspeakers.says_who("My name is Lisbet.", ppl) == ("Lisbet", None)
    assert fspeakers.says_who("I'm Lisbet Harrowgate.", ppl) == ("Lisbet Harrowgate", "lisbet-harrowgate")


def test_a_first_name_an_attendee_shares_still_finds_his_talk_and_cards_no_one(tmp_path, monkeypatch):
    ppl = speakers_and_a_namesake(tmp_path)
    line = "Please welcome Lisbet."
    assert ft.named_slugs(ppl, line) == ["lisbet-harrowgate"]
    assert ft.welcomed(ppl, line, ["lisbet-harrowgate"]) == ["lisbet-harrowgate"]
    day = ft.Day(ppl, myday=FakeDay())                                                # no pick for the day
    talks = ft.SessionTalks(None, day, ppl)
    talks.heard(at(6, 15, 7), 0.0, 4.0, line, ft.named_slugs(ppl, line))             # the chair, 3 min early
    found = ft.which(at(6, 15, 20), day, lambda t: talks.evidence(t, at(6, 15, 20)))
    assert found is not None and (found[0].label, found[1]) == ("Lisbet Harrowgate", "heard")

    # The two card paths card no one on it; the server still gives the talks his slug.
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)

    async def scenario() -> None:
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.people = ppl
        assert await live.show_people(line) == ["lisbet-harrowgate"]
        assert live.session.rows(CARDS) == []
        assert await live.show_people("Please welcome Lisbet Harrowgate.") == ["lisbet-harrowgate"]
        assert [c["person"]["slug"] for c in live.session.rows(CARDS)] == ["lisbet-harrowgate"]

    asyncio.run(asyncio.wait_for(scenario(), 5))
    folder = listener.Folder(tmp_path / "listen", people=ppl)
    folder.transcript(0.0, 2.0, line)
    assert folder.cards == 0
    folder.transcript(3.0, 5.0, "Please welcome Lisbet Harrowgate.")
    assert folder.cards == 1
