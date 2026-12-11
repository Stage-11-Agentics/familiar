import asyncio
import datetime as dt
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import people as fp
from familiar import server


def person(name, one_line="Studies things.", photos=("a.jpg",), slug=None):
    return {"slug": slug or name.lower().replace(" ", "-"), "name": name, "one_line": one_line, "look_for": "Tall.",
            "openers": ["Hello?"], "photos": [{"src": s} for s in photos]}


PEOPLE = [person("Mara Quillfeather", photos=("m1.jpg", "m2.jpg")), person("Juno Okafor"),
          person("Juno Brightwater"), person("Tobias Renwick"), person("Ines Okonkwo", photos=()),
          person("Zoë O'Brien"), person("Rafe Lindqvist")]


@pytest.fixture
def ppl(tmp_path):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": PEOPLE}))
    return fp.load(path)


def names(ppl, text):
    return [p["name"] for p in ppl.introduced(text)]


def test_every_introduction_form_and_case_and_punctuation(ppl):
    for text in ("Hi, I'm Mara Quillfeather.", "I’m mara quillfeather", "I am MARA QUILLFEATHER!",
                 "so, uh... my name is Mara Quillfeather", "this is mara-quillfeather", "Oh, meet Mara Quillfeather."):
        assert names(ppl, text) == ["Mara Quillfeather"], text


def test_first_names(ppl):
    assert names(ppl, "Hello everyone, my name is Tobias!") == ["Tobias Renwick"]
    assert names(ppl, "I'm Mara and this is Rafe") == ["Mara Quillfeather", "Rafe Lindqvist"]
    assert names(ppl, "And this is Juno.") == []                          # two people share it
    assert names(ppl, "THIS IS JUNO BRIGHTWATER!") == ["Juno Brightwater"]


def test_outside_an_introduction_or_not_in_the_file_shows_nothing(ppl):
    assert names(ppl, "I read Rafe Lindqvist's paper on swarm memory.") == []
    assert names(ppl, "I'm Zebulon Marchetti, visiting from Lisbon.") == []
    assert names(ppl, "Tobias said hello to Mara Quillfeather") == []
    assert names(ppl, "meet") == [] and names(ppl, "") == [] and names(ppl, "this is a good point") == []


def test_order_and_once_per_line(ppl):
    assert names(ppl, "Tobias, meet Mara. This is Tobias Renwick again.") == ["Mara Quillfeather", "Tobias Renwick"]
    assert names(ppl, "I'm Mara. Meet Mara Quillfeather.") == ["Mara Quillfeather"]


def test_accents_and_apostrophes_are_ignored(ppl):
    assert names(ppl, "I'm Zoe OBrien") == ["Zoë O'Brien"]
    assert names(ppl, "my name is zoë o’brien") == ["Zoë O'Brien"]


def test_person_card(ppl):
    mara, ines = ppl.introduced("I'm Mara Quillfeather")[0], ppl.introduced("I am Ines Okonkwo")[0]
    card = ppl.card(mara)
    assert card == {"kind": "person", "text": "Mara Quillfeather. Studies things.",
                    "person": {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies things.",
                               "look_for": "Tall.", "openers": ["Hello?"], "photo": "m1.jpg", "speaking": None,
                               "talks": [], "listed_as": "", "track": "", "handles": "", "lately": "",
                               "site_profile": None, "status": None, "status_note": "",  # (w7) for the full card
                               "links": [], "x_bio": ""},                                 # (w12)
                    "heard": "introduced", "heard_as": None, "photo_url": None}  # the photo's file is not there
    assert ppl.card(mara, "mentioned")["heard"] == "mentioned"
    assert ppl.card(ines)["person"]["photo"] is None
    long = ppl.card({**mara, "one_line": "word " * 80})
    assert len(long["text"].split()) < 40


def test_load_forms(tmp_path):
    body = json.dumps({"built": "x", "people": PEOPLE}, indent=1)
    js = tmp_path / "data.js"
    js.write_text(f"// synthetic\nwindow.PEOPLE = {body};\n")
    assert [p["name"] for p in fp.load(js).people] == [p["name"] for p in PEOPLE]
    assert fp.load(js).introduced("I'm Rafe Lindqvist")
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps(PEOPLE))
    assert len(fp.load(listed).people) == len(PEOPLE)
    bare = tmp_path / "bare.json"
    bare.write_text(json.dumps({"people": [{"name": "Ada Lovelace"}]}))
    assert fp.load(bare).people[0]["slug"] == "ada-lovelace"
    assert fp.load(None) is None and fp.load("") is None


def test_load_refuses_bad_files(tmp_path):
    for body in ("not a file", "window.PEOPLE = {broken", json.dumps({"people": "x"}),
                 json.dumps({"people": [{"slug": "a"}]})):
        path = tmp_path / "bad.txt"
        path.write_text(body)
        with pytest.raises(ValueError):
            fp.load(path)
    with pytest.raises(ValueError):
        fp.load(tmp_path / "absent.json")


def test_from_env(tmp_path, monkeypatch):
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    assert fp.from_env() is None
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    assert fp.from_env().people


def test_boundaries_and_introductory_use():
    p = fp.People([{"name": "Mara Quillfeather", "slug": "mara"}])
    for text, want in {"I'm Mara Stone.": 0, "I'd like to meet Mara Quillfeather someday.": 0,
                       "It's nice to meet. Mara Quillfeather wrote the book.": 0, "I think this is Mara.": 0,
                       "I'm Mara.": 1, "Meet Mara Quillfeather.": 1, "I'm Mara and this is Mara.": 1}.items():
        assert len(p.introduced(text)) == want, text


def test_compound_and_accented_names():
    people = fp.People([{"name": "Jean-Luc Martin"}, {"name": "Jean-Paul Roy"}])
    assert [x["name"] for x in people.introduced("Meet Jean-Luc.")] == ["Jean-Luc Martin"]
    assert people.introduced("Meet Jean.") == []
    twins = fp.People([{"name": "Ana Díaz"}, {"name": "Ana Diaz"}])
    assert [x["name"] for x in twins.introduced("This is Ana Díaz.")] == ["Ana Díaz"]
    assert [x["name"] for x in twins.introduced("This is Ana Diaz.")] == ["Ana Diaz"]
    assert twins.introduced("This is Ana.") == []
    assert [x["name"] for x in fp.People([{"name": "Ana Díaz"}]).introduced("I'm ana diaz")] == ["Ana Díaz"]


def test_case_independent_and_questions():
    p = fp.People([{"name": "Mara Quillfeather", "slug": "mara"}])
    cases = [("I'm Mara Stone.", []), ("I'm Mara.", ["mara"]), ("I'm Mara Quillfeather.", ["mara"]),
             ("Did you also meet Mara Quillfeather?", []), ("Did you also meet Mara?", []),
             ("Oh and also meet Mara.", ["mara"])]
    for original, expected in cases:
        for line in (original, original.lower(), original.upper()):
            assert [r["slug"] for r in p.introduced(line)] == expected, line


def test_trailing_speech_after_a_first_name():
    p = fp.People([{"name": "Mara Quillfeather", "slug": "mara"}])
    cases = {"This is Mara speaking.": ["mara"], "My name is Mara by the way.": ["mara"], "This is Mara Stone.": [],
             "I'm Mara again, hello.": [], "I'm Mara by train.": [], "I'm Mara by.": [],
             "I'm Mara Stone speaking.": []}
    for raw, want in cases.items():
        for line in (raw, raw.lower(), raw.upper()):
            assert [r["slug"] for r in p.introduced(line)] == want, line


def test_a_possible_surname_after_a_first_name_is_one_whatever_follows():
    p = fp.People([{"name": "Mara Quillfeather", "slug": "mara"}])
    cases = {"My name is Mara Will.": [], "My name is Mara Will": [], "I'm Mara Can.": [],
             "My name is Mara Will from Boston.": [], "My name is Mara Will, hello.": [],
             "I'm Mara will be late.": [], "My name is Mara from Boston.": ["mara"]}
    for raw, want in cases.items():
        for line in (raw, raw.lower(), raw.upper()):
            assert [r["slug"] for r in p.introduced(line)] == want, line


# --- w4: a name mentioned, a person shown ---------------------------------------------------------------------------

MENTIONED = fp.People([{"name": n, "slug": n.split()[0].lower() if "Juno" not in n else n.lower().replace(" ", "-")}
                       for n in
                       ("Saoirse Brennan", "Dean B. Holt", "Bastian", "Grace Okafor", "Juno Okafor", "Juno Brightwater",
                        "Christian Lee", "Will Stone", "Jean-Luc Martin", "Mara Quillfeather")])


def heard(text, people=MENTIONED):
    return [(p["slug"], h) for p, h in people.named(text)]


@pytest.mark.parametrize("text, want", [
    ("I read Saoirse Brennan's paper.", ["saoirse"]),                 # full name, possessive
    ("SAOIRSE BRENNAN!", ["saoirse"]), ("saoirse-brennan wrote it", ["saoirse"]),  # case and punctuation ignored
    ("Have you seen Saoirse's paper?", ["saoirse"]),                # a first name, possessive
    ("I talked to Dean Holt.", ["dean"]), ("Dean B. Holt wrote it.", ["dean"]),  # first and last words
    ("bastian is great", ["bastian"]), ("Bastian's essay", ["bastian"]),  # a one-word name is a full name
    ("I met Grace and I liked her.", ["grace"]), ("I met Grace, she was nice.", ["grace"]),
    ("Ask Saoirse I'd say.", ["saoirse"]), ("Ask Dr. Saoirse.", ["saoirse"]),
    ("Talk to Jean-Luc about it.", ["jean-luc"]),
    ("So Will came by.", ["will"]),
    ("Saoirse said hi.", []), ("Hello. Saoirse is here.", []), ("Ask Mara.\nTheia came.", ["mara"]),  # opens a sentence
    ("I saw saoirse today.", []),                                 # lower case
    ("I met Grace Hopper.", []),                                # a capitalised word after it: someone else
    ("Will you come?", []), ("We met Juno.", []),               # opens a sentence; shared by two
    ("Ask the Saoirse.", []), ("An Saoirse", []),                   # an article before it
    ("Have you seen Dean?", []), ("a Christian approach", []),  # ordinary words
    ("Okafor said so.", []), ("I asked Brennan.", []),            # a surname alone
    ("Talk to Jean about it.", []),                             # part of a first name
    ('He said "Saoirse is here".', []),                          # it opens a quote
    ("Juno Okafor and Juno Brightwater", ["juno-okafor", "juno-brightwater"]),
])
def test_mentions(text, want):
    assert [s for s, _ in heard(text)] == want, text


def test_full_names_two_people_share_name_no_one():
    twins = fp.People([{"name": "Ana Díaz", "slug": "a1"}, {"name": "Ana Diaz", "slug": "a2"},
                       {"name": "Sam Lee", "slug": "s1"}, {"name": "Sam J. Lee", "slug": "s2"}])
    assert heard("Ask Ana Díaz.", twins) == [("a1", "mentioned")]   # exact spelling wins, as for introductions
    assert heard("Ask Sam Lee.", twins) == []                       # one's name, the other's first and last words
    assert heard("Ask Sam J. Lee.", twins) == [("s2", "mentioned")]
    assert heard("Ask Sam about it.", twins) == []


def test_named_order_and_heard():
    assert heard("I'm Mara Quillfeather and I like Saoirse.") == [("mara", "introduced"), ("saoirse", "mentioned")]
    assert heard("Saoirse Brennan, meet Mara.") == [("saoirse", "mentioned"), ("mara", "introduced")]
    assert heard("I'm Mara. Then Mara and Saoirse.") == [("mara", "introduced"), ("saoirse", "mentioned")]
    assert heard("Bastian and Bastian again") == [("bastian", "mentioned")]


def test_recall_introduced_once_mentioned_every_ten_minutes():
    r = fp.Recall()
    assert r.due("m", "mentioned", 0)
    r.note("m", "mentioned", 0)
    assert not r.due("m", "mentioned", 599) and r.due("m", "mentioned", 600)
    assert r.due("m", "introduced", 1)                    # whatever was mentioned before it
    r.note("m", "introduced", 1)
    assert not r.due("m", "introduced", 5000)              # once per session
    assert not r.due("m", "mentioned", 600) and r.due("m", "mentioned", 601)  # any card of that person counts


def test_a_speakers_card_carries_their_line_and_talks_as_instants(ppl):
    talks = [{"date": "2026-12-06", "start": "11:40", "day": "Sun Dec 6", "time": "11:40 AM–12:10 PM",
              "stage": "Stage 1", "kind": "talk", "title": " Tidal Trade ", "url": "https://example.org/1"},
             {"date": "2026-12-04", "start": "16:40", "time": "4:40–5:40 PM", "stage": "Stage 2", "title": ""},
             {"date": "2026-12-05", "start": "21:00", "end": "21:45", "time": "garbled", "stage": "Hall"},
             {"date": "2026-12-05", "start": "10:00", "time": "no end given"},
             {"date": "2026-12-05", "start": "25:00", "time": "bad start"},
             {"date": "Dec 5", "start": "10:00", "time": "bad date"},
             {"start": "10:00"}, "not a talk"]
    mara = {**ppl.introduced("I'm Mara Quillfeather")[0], "speaking": " Sun Dec 6, 11:40 AM–12:10 PM, Stage 1 ",
            "talks": talks}
    person = ppl.card(mara)["person"]
    assert person["speaking"] == "Sun Dec 6, 11:40 AM–12:10 PM, Stage 1"
    assert person["talks"] == [  # in order of start, Pacific time; the unusable ones left out
        {"starts_at": "2026-12-04T16:40:00-08:00", "ends_at": "2026-12-04T17:40:00-08:00", "stage": "Stage 2",
         "title": ""},
        {"starts_at": "2026-12-05T10:00:00-08:00", "ends_at": None, "stage": "", "title": ""},
        {"starts_at": "2026-12-05T21:00:00-08:00", "ends_at": "2026-12-05T21:45:00-08:00", "stage": "Hall",
         "title": ""},
        {"starts_at": "2026-12-06T11:40:00-08:00", "ends_at": "2026-12-06T12:10:00-08:00", "stage": "Stage 1",
         "title": "Tidal Trade", "url": "https://example.org/1"}]   # (w7) a talk's url when the file gives one
    summer = {**mara, "talks": [{"date": "2026-07-01", "start": "09:00", "time": "9:00–9:30 AM"}], "speaking": 7}
    assert ppl.card(summer)["person"]["talks"][0]["starts_at"] == "2026-07-01T09:00:00-07:00"  # daylight time
    assert ppl.card(summer)["person"]["speaking"] is None
    odd = ppl.card({**mara, "talks": "Sat 12:00", "speaking": ""})["person"]
    assert (odd["speaking"], odd["talks"]) == (None, [])


def test_recall_from_cards_jsonl():
    now = dt.datetime.now().astimezone()
    at = lambda minutes: (now - dt.timedelta(minutes=minutes)).isoformat(timespec="milliseconds")  # noqa: E731
    rows = [{"kind": "person", "person": {"slug": "a"}, "heard": "mentioned", "emitted_at": at(11)},
            {"kind": "person", "person": {"slug": "b"}, "heard": "mentioned", "emitted_at": at(3)},
            {"kind": "person", "person": {"slug": "c"}, "emitted_at": at(30)},          # a T3 card: introduced
            {"kind": "comment", "text": "x", "emitted_at": at(1)},
            {"kind": "person", "person": {"slug": "d"}, "heard": "mentioned", "emitted_at": "garbled"}]
    r, t = fp.Recall.from_cards(rows), now.timestamp()
    assert r.due("a", "mentioned", t) and not r.due("b", "mentioned", t)
    assert not r.due("c", "introduced", t) and r.due("c", "mentioned", t) and r.due("b", "introduced", t)
    assert not r.due("d", "mentioned", t + 10_000)        # a time unknown never re-shows


def photo_people(tmp_path):
    (tmp_path / "people" / "photos").mkdir(parents=True)
    (tmp_path / "people" / "photos" / "a.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "people" / "photos" / "b.PNG").write_bytes(b"\x89PNGpng")
    (tmp_path / "people" / "photos" / "c.gif").write_bytes(b"GIF89a")
    (tmp_path / "secret.jpg").write_bytes(b"secret")
    rows = [("Ada One", ["photos/a.jpg", "photos/b.PNG"]), ("Bo Two", ["photos/b.PNG"]), ("Cy Three", ["photos/c.gif"]),
            ("Di Four", ["../secret.jpg"]), ("Ed Five", ["photos/absent.jpg"]), ("Fy Six", []),
            ("Gu Seven", [str(tmp_path / "secret.jpg")])]
    path = tmp_path / "people" / "people.json"
    path.write_text(json.dumps({"people": [{"name": n, "photos": [{"src": s} for s in srcs]} for n, srcs in rows]}))
    return path


def test_photo_url_only_when_the_file_is_there(tmp_path):
    ppl = fp.load(photo_people(tmp_path))
    urls = {p["slug"]: ppl.card(p)["photo_url"] for p in ppl.people}
    assert urls == {"ada-one": "/people/ada-one/photo", "bo-two": "/people/bo-two/photo", "cy-three": None,
                    "di-four": None, "ed-five": None, "fy-six": None, "gu-seven": None}


def test_photo_route(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(photo_people(tmp_path)))

    async def scenario() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            r = await client.get("/people/ada-one/photo")
            assert r.status == 200 and r.content_type == "image/jpeg" and await r.read() == b"\xff\xd8jpeg"
            r = await client.get("/people/bo-two/photo")
            assert r.status == 200 and r.content_type == "image/png"
            for slug in ("cy-three", "di-four", "ed-five", "fy-six", "gu-seven", "nobody", "..%2Fsecret.jpg"):
                assert (await client.get(f"/people/{slug}/photo")).status == 404, slug
            monkeypatch.delenv("FAMILIAR_PEOPLE")
            assert (await client.get("/people/ada-one/photo")).status == 404

    asyncio.run(scenario())


def test_server_mentions_in_every_mode_and_after_a_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(photo_people(tmp_path)))

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private",
                                "input": "file", "sample_rate": 16000, "mode": "casual"})
            started = await asyncio.wait_for(ws.receive_json(), 5)
            while started.get("type") != "started":
                started = await asyncio.wait_for(ws.receive_json(), 5)
            live = hub.live[started["session_id"]]
            for text in ("We read Ada One's notes.", "Then Ada again.", "I'm Ada One.", "I'm Ada One.",
                         "and Bo Two too"):
                await live.emit_line({"text": text, "audio_start": 0.0, "audio_end": 1.0, "final": True})
            cards = [c for c in live.session.rows(server.CARDS) if c.get("kind") == "person"]
            assert [(c["person"]["slug"], c["heard"], c["photo_url"]) for c in cards] == [
                ("ada-one", "mentioned", "/people/ada-one/photo"), ("ada-one", "introduced", "/people/ada-one/photo"),
                ("bo-two", "mentioned", "/people/bo-two/photo")]
            # A restart rebuilds the rule from cards.jsonl: Ada's mention 61 minutes back re-shows, Bo's does not
            # ((d1) the server's repeat is an hour).
            path = live.session.path / server.CARDS
            rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
            old = (dt.datetime.now().astimezone() - dt.timedelta(minutes=61)).isoformat(timespec="milliseconds")
            path.write_text("".join(json.dumps({**r, "emitted_at": old} if r["person"]["slug"] == "ada-one" else r)
                                    + "\n" for r in rows))
            revived = server.Live(hub, live.session, consented=True)
            now = dt.datetime.now().timestamp()
            recall = revived.recall
            assert recall.due("ada-one", "mentioned", now) and not recall.due("bo-two", "mentioned", now)
            assert not recall.due("ada-one", "introduced", now)
            await ws.send_json({"type": "stop"})

    asyncio.run(scenario())


def test_speakable_false_is_never_carded_but_keeps_its_name():
    people = fp.People([{"name": "Saoirse Brennan", "slug": "t", "speakable": False},
                        {"name": "Saoirse Stone", "slug": "s"},
                        {"name": "Ada Lovelace", "slug": "a", "speakable": True},
                        {"name": "Mara Quillfeather Brown", "slug": "mb", "speakable": False},
                        {"name": "Mara Quillfeather", "slug": "m"}])
    assert heard("I'm Saoirse Brennan and I met Saoirse Brennan's friend.", people) == []
    assert heard("Ask Saoirse about it.", people) == []                 # the first name is still shared
    assert heard("Ask Saoirse Stone and Ada.", people) == [("s", "mentioned"), ("a", "mentioned")]
    assert heard("Meet Mara Quillfeather Brown.", people) == []      # the longer name takes the words: no one else


def test_shown_as_is_what_the_card_shows():
    p = {"name": "Dean B. Holt", "shown_as": "Dean Holt", "slug": "dean", "one_line": "Writes about ferries."}
    people = fp.People([p])
    card = people.card(people.named("I talked to Dean B. Holt.")[0][0], "mentioned")
    assert card["person"]["name"] == "Dean Holt" and card["text"] == "Dean Holt. Writes about ferries."
    assert heard("I talked to Dean Holt.", people) == [("dean", "mentioned")]   # matching uses name, not shown_as
    assert fp.People([{**p, "name": "Zed Q", "shown_as": "Dean Holt"}]).named("Ask Dean Holt.") == []


def test_a_repeat_introduction_counts_as_a_mention():
    r = fp.Recall()
    assert r.take("m", "mentioned", 0) == "mentioned"
    assert r.take("m", "introduced", 1) == "introduced"      # right after a mention
    assert r.take("m", "introduced", 300) is None            # a repeat under 10 minutes after the last card
    assert r.take("m", "mentioned", 500) is None              # suppressed: the clock still runs from the last card
    assert r.take("m", "introduced", 601) == "mentioned"     # over 10 minutes: a mention


def test_introductions_by_first_and_last_words():
    people = fp.People([{"name": "Dean Avery Pike", "slug": "d"}, {"name": "Sam J. Lee", "slug": "s1"},
                        {"name": "Sam Lee", "slug": "s2"}])
    assert heard("Oh, meet Dean Pike.", people) == [("d", "introduced")]
    assert heard("I'm Sam Lee.", people) == []                # one's name, the other's first and last words


# --- w5: a name said with a letter off ------------------------------------------------------------------------------

NEAR = fp.People([{"name": "Marlow Prentice", "slug": "marlow"}, {"name": "Dean B. Holt", "slug": "dean"},
                  {"name": "Joe Park", "slug": "joe"}, {"name": "Bastian", "slug": "bastian"},
                  {"name": "Linnea Voskuil", "slug": "linnea"}, {"name": "Lior Gorski", "slug": "lior"},
                  {"name": "Alexandra K. Morgan", "slug": "alex"}, {"name": "Grace Bishop", "slug": "grace"}])


@pytest.mark.parametrize("text, want", [
    ("I hope to meet Marlow Brentice.", [("marlow", "mentioned")]),   # Atin's line, Nov 30: p heard as b
    ("I'm Marlow Brentice.", [("marlow", "introduced")]),
    ("Marlow Brentice!", [("marlow", "mentioned")]),                     # a full name may open its line
    ("Marlow Brentice's talk was the best.", [("marlow", "mentioned")]),  # possessive
    ("Meet Marlow Brentice's assistant.", [("marlow", "mentioned")]),     # a possessive is no introduction
    ("Ask Marlow Brentice I think.", [("marlow", "mentioned")]),          # `I` may follow
    ("Narlow Prentice wrote it.", [("marlow", "mentioned")]),           # m and n
    ("Linnea Foskuil spoke.", [("linnea", "mentioned")]),               # f and v
    ("Grace Bishob spoke.", [("grace", "mentioned")]), ("Grace Pishop spoke.", [("grace", "mentioned")]),  # b and p
    ("Alexandra K. Morgam wrote it.", [("alex", "mentioned")]),         # the full form of a three-word name
    ("Alexandra Morgam wrote it.", [("alex", "mentioned")]),            # its first and last words
    ("Linnea Voskuil and Marlow Brentice", [("linnea", "mentioned"), ("marlow", "mentioned")]),
    ("Marlow Prenticer wrote it.", []), ("Marlow Prentic spoke.", []),  # no letter added or dropped
    ("Marlow Pretnice wrote it.", []),                                  # no letters swapped
    ("Linea Voskuil spoke.", []),                                       # dropped
    ("Alexandra K. Morgen wrote it.", []),                              # a and e do not sound alike
    ("Dan Holt wrote it.", []), ("Dean Hold wrote it.", []),            # words under 5 letters: only exactly
    ("Leor Gorski spoke.", []), ("Joe Bark wrote it.", []), ("Jon Park spoke.", []),
    ("last marlow Brentice said so", []), ("marlow brentice", []),     # not written with capitals
    ("Marlow brentice", []), ("i'm marlow brentice", []),
    ("Marlow Brentice Foster spoke.", []),                              # a capitalised word after it: someone else
    ("Narlow Brentice spoke.", []),                                     # no word equal
    ("I met Brentice today.", []), ("Prentice came.", []), ("Ask Prentice.", []),  # one word alone
    ("Bastiam is great.", []),                                            # a one-word name only exactly
    ("Dean P. Holt spoke.", []),                                        # an initial only exactly
])
def test_a_name_with_a_letter_off(text, want):
    assert heard(text, NEAR) == want, text


# The cases the w5 review found against the conference's people file (here synthetic): never these.
NEAR_MISSES = fp.People([{"name": n, "slug": n.lower().replace(" ", "-")} for n in (
    "Ronan Varga", "Talia Quinterra", "Rhys Talbot", "Maren Calloway", "Ansel Corin Vantongeren", "Pell Lindgren",
    "Lucan Thornbury")])


@pytest.mark.parametrize("text", [
    "Ronan Vargas's lab", "Talia Quintorra spoke.", "Rhys Talcot spoke.", "Karen Calloway spoke.",
    "Daren Calloway spoke.", "Laren Calloway spoke.", "Ansel Vantongerens spoke.", "Ansela Vantongeren spoke.",
    "Pella Lindgren spoke.", "Lucan Thornbur spoke.", "Pell Lindgron spoke.",
])
def test_review_near_misses_name_no_one(text):
    assert heard(text, NEAR_MISSES) == [], text


def test_heard_as_is_the_words_heard_only_when_loose():
    assert [(p["slug"], h, a) for p, h, a in NEAR.named_as("I hope to meet Marlow Brentice.")] == [
        ("marlow", "mentioned", "Marlow Brentice")]
    assert [a for _, _, a in NEAR.named_as("I hope to meet Marlow Prentice.")] == [None]
    assert [a for _, _, a in NEAR.named_as("Ask Alexandra K. Morgam.")] == ["Alexandra K Morgam"]
    person = NEAR.named_as("Marlow Brentice")[0][0]
    assert NEAR.card(person, "mentioned", "Marlow Brentice")["heard_as"] == "Marlow Brentice"
    assert NEAR.card(person, "mentioned")["heard_as"] is None


def test_a_letter_off_from_two_names_names_no_one():
    two = fp.People([{"name": "Marlow Naldan", "slug": "n"}, {"name": "Marlow Maltan", "slug": "m"},
                     {"name": "Nolan Quill", "slug": "nq"}])
    assert heard("Ask Marlow Maldan.", two) == []                     # one sound-alike letter from both
    assert heard("Ask Marlow Maldan's team.", two) == []              # its words are taken: no first name inside
    assert heard("Ask Nolan Quill about it.", two) == [("nq", "mentioned")]
    assert heard("Ask Marlow Maltan.", two) == [("m", "mentioned")]   # an exact name wins
    assert heard("Ask Marlow Naltan.", two) == []                     # near both again (d and t, n and m)
    assert heard("Ask Marlow Naldam.", two) == [("n", "mentioned")]   # n heard as m: near one only
    unspeakable = fp.People([{"name": "Marlow Prentice", "slug": "n"},
                             {"name": "Narlow Brentice", "slug": "u", "speakable": False}])
    assert heard("Ask Marlow Brentice about it.", unspeakable) == []    # near the unspeakable one too


def test_sound_alike():
    for a, b, want in [("brentice", "prentice", True), ("prentice", "brentice", True), ("bishob", "bishop", True),
                       ("foskuil", "voskuil", True), ("tavid", "david", True), ("zara", "sara", True),
                       ("prentice", "prentice", True), ("prenticer", "prentice", False),
                       ("pretnice", "prentice", False), ("morgen", "morgan", False), ("prentice", "prentcie", False),
                       ("brentise", "prentice", False), ("quintorra", "quinterra", False), ("talcot", "talbot", False)]:
        assert fp._sound_alike(a, b) is want, (a, b)


# --- w6: sounds_like, what the ear writes for a name ---------------------------------------------------------------

# The shape of the conference file's first rows (Nov 30, from Atin's voice), all synthetic.
EAR = fp.People([{"name": "Mira", "slug": "mira", "sounds_like": ["Myra"]},
                 {"name": "Wren Orr", "slug": "wren", "sounds_like": ["Renn"]},
                 {"name": "Bastian", "slug": "bastian", "sounds_like": ["Bastien"]},
                 {"name": "Hugo Nasser", "slug": "hugo", "sounds_like": ["NASA"]},
                 {"name": "Marlow Prentice", "slug": "marlow", "sounds_like": ["Marlow Brentice"]},
                 {"name": "Myrna Haddix", "slug": "myrna"}, {"name": "Dean B. Holt", "slug": "dean"}])


def heard_as(text, people=EAR):
    return [(p["slug"], h, a) for p, h, a in people.named_as(text)]


def test_atins_four_lines_card_his_four_people():
    """Nov 30, 9:55 PM, t72 to t75 of his session: what Whisper wrote for Mira, Wren, Bastian and Nasser."""
    assert heard_as("Hi there, Myra.") == [("mira", "mentioned", "Myra")]
    assert heard_as("Myra. Renn.") == [("mira", "mentioned", "Myra"), ("wren", "mentioned", "Renn")]
    assert heard_as("Bastien.") == [("bastian", "mentioned", "Bastien")]
    assert heard_as("NASA") == [("hugo", "mentioned", "NASA")]


@pytest.mark.parametrize("text, want", [
    ("I'd love to meet Myra today.", [("mira", "mentioned")]),        # mid-sentence
    ("Have you read Bastien's essays?", [("bastian", "mentioned")]),         # possessive
    ("Ask Bastien I think.", [("bastian", "mentioned")]),                    # `I` may follow
    ("Myra, great to meet you.", []),                                  # opens its sentence, more after a comma
    ("So. Bastien?", [("bastian", "mentioned")]),                            # a sentence of its own
    ("I'm Bastien.", [("bastian", "introduced")]), ("this is Myra", [("mira", "introduced")]),
    ("Meet Renn Orr.", [("wren", "introduced")]),                  # a one-word entry for one word of the name
    ("Hi Hugo NASA.", [("hugo", "mentioned")]), ("Renn Orr spoke.", [("wren", "mentioned")]),
    ("Have you met Marlow Brentice?", [("marlow", "mentioned")]),          # a two-word entry
    ("Marlow Brentice spoke first.", [("marlow", "mentioned")]),           # which may open its sentence
    ("NASA flew it in 2003.", []), ("Myra said so.", []),          # one word opening a sentence, a word after
    ("Bastien's essay.", []),                                              # ... or a possessive after
    ("We studied the NASA budget.", []), ("a Bastien", []),              # after an article
    ("I met myra", []), ("bastien.", []), ("nasa", []),                  # not written with a capital
    ("Myra Joplin sang.", []), ("Ask Renn ID.", []),                  # a capitalised word after: someone else
    ("Myrak wrote it.", []), ("Renns", []),                          # only a whole word
    ("I met Myrna today.", [("myrna", "mentioned")]),                    # another person's first name, untouched
])
def test_sounds_like(text, want):
    assert heard(text, EAR) == want, text


def test_a_first_name_that_is_its_whole_sentence():
    """(w6) With the names prompt, Whisper writes his `Wren.` right: a unique first name that is a sentence of its
    own counts, as a one-word entry does."""
    assert heard_as("Hi there, Mira. Mira. Wren. Bastian. NASA") == [
        ("mira", "mentioned", None), ("wren", "mentioned", None), ("bastian", "mentioned", None),
        ("hugo", "mentioned", "NASA")]
    assert heard("Wren!", EAR) == [("wren", "mentioned")] and heard("So. Hugo?", EAR) == [("hugo", "mentioned")]
    assert heard("Wren, hi.", EAR) == [] and heard("Wren said so.", EAR) == []
    assert heard("Wren's talk.", EAR) == [] and heard("Dean.", EAR) == []     # possessive; an ordinary word


def test_heard_as_for_sounds_like_and_never_for_the_name():
    assert heard_as("Meet Renn Orr.") == [("wren", "introduced", "Renn Orr")]
    assert heard_as("I met Mira and Bastian.") == [("mira", "mentioned", None), ("bastian", "mentioned", None)]
    person = EAR.by_slug["mira"]
    assert EAR.card(person, "mentioned", "Myra")["heard_as"] == "Myra"


def test_an_entry_two_people_may_be_shows_both_cards():
    """The lead, Nov 30, 10:24 PM: `Myra` sits between Mira and Myrna Haddix; both cards rather than one guess."""
    tie = fp.People([{"name": "Mira", "slug": "mira", "sounds_like": ["Myra"]},
                     {"name": "Myrna Haddix", "slug": "myrna", "sounds_like": ["Myra"]}])
    both = [("mira", "mentioned", "Myra"), ("myrna", "mentioned", "Myra")]
    assert heard_as("Hi there, Myra.", tie) == both
    assert heard_as("I'm Myra.", tie) == both                          # an introduction of a tie introduces neither
    assert heard_as("Myra.", tie) == both
    assert heard_as("Myra said so.", tie) == []                        # the one-word guards hold for a tie too
    assert heard_as("I met Mira and Myrna.", tie) == [("mira", "mentioned", None), ("myrna", "mentioned", None)]
    assert heard_as("I'm Myrna Haddix.", tie) == [("myrna", "introduced", None)]   # the name itself is no tie


def test_a_tie_with_a_first_name_and_three_ways_names_no_one():
    people = fp.People([{"name": "Mira", "slug": "mira", "sounds_like": ["Jay", "Owen"]},
                        {"name": "Jay Patel", "slug": "jay"},
                        {"name": "Odin Vale", "slug": "odin", "sounds_like": ["Owen", "Odin Veil"]},
                        {"name": "Owen Hart", "slug": "owen", "sounds_like": ["Oh When"]},
                        {"name": "Ash Quell", "slug": "ash", "sounds_like": ["Odin Veil"]}])
    assert heard("I met Jay today.", people) == [("mira", "mentioned"), ("jay", "mentioned")]  # Jay Patel's first name
    assert heard("Ask Odin Veil.", people) == [("odin", "mentioned"), ("ash", "mentioned")]    # two lists
    assert heard("Hello there, Owen.", people) == []                    # two lists and Owen Hart's first name: three
    assert heard("Hello there, Owen's team.", people) == []             # its words are taken: no first name inside
    assert heard("Ask Oh When about it.", people) == [("owen", "mentioned")]
    assert heard("Ask Odin Vale.", people) == [("odin", "mentioned")]   # the name itself wins


def test_unspeakable_people_count_in_a_tie_but_are_never_carded():
    people = fp.People([{"name": "Bastian", "slug": "bastian", "sounds_like": ["Bastien"]},
                        {"name": "telos", "slug": "telos", "speakable": False, "sounds_like": ["Bastien"]},
                        {"name": "Saoirse Brennan", "slug": "saoirse", "sounds_like": ["Taya"]},
                        {"name": "Taya Quill", "slug": "taya", "speakable": False},
                        {"name": "Tay Morrow", "slug": "tay", "sounds_like": ["Taya"]}])
    assert heard("I met Bastien today.", people) == [("bastian", "mentioned")]
    assert heard("I met Taya today.", people) == []                      # three, one of them unspeakable


def test_malformed_sounds_like_is_ignored(tmp_path):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [
        {"name": "Bastian", "sounds_like": "Bastien"}, {"name": "Mira", "sounds_like": [None, 3, "", "  Myra  "]},
        {"name": "Wren Orr", "sounds_like": {"x": 1}}]}))
    people = fp.load(path)
    assert heard("I met Bastien today.", people) == []
    assert heard("I met Myra today.", people) == [("mira", "mentioned")]
    assert fp.sounds_like(people.by_slug["mira"]) == ["Myra"]


def test_review_guards_for_one_word_entries():
    """(w6) The review's wrong cards: a capitalised word before a one-word entry is someone else's name; a word heard
    in capitals is an acronym unless it is its whole sentence."""
    assert heard("We moved everything to Glen Renn last year.", EAR) == []
    assert heard("It was like NASA.", EAR) == [] and heard("Since NASA, labs got stricter.", EAR) == []
    assert heard("Compared to ESA and NASA, this was mild.", EAR) == []
    assert heard("NASA", EAR) == [("hugo", "mentioned")] and heard("Hi Hugo NASA.", EAR) == [("hugo", "mentioned")]
    assert heard("Ask Bastien.", EAR) == [("bastian", "mentioned")]             # the word before opens the sentence
    assert heard("Can I Bastien?", EAR) == [("bastian", "mentioned")]           # `I` before


def test_review_a_tie_keeps_the_next_introduction():
    tie = fp.People([{"name": "Mira", "slug": "mira", "sounds_like": ["Myra"]},
                     {"name": "Myrna Haddix", "slug": "myrna", "sounds_like": ["Myra"]},
                     {"name": "Kai Moreno", "slug": "kai-moreno"}])
    assert heard("this is Myra and this is Kai", tie) == [
        ("mira", "mentioned"), ("myrna", "mentioned"), ("kai-moreno", "introduced")]


def test_review_ties_and_introductions_keep_the_w4_guards():
    zed = fp.People([{"name": "Zed Quint", "slug": "zed", "sounds_like": ["Dean"]},
                     {"name": "Dean B. Holt", "slug": "dean"}])
    assert heard("Talk to Dean about it.", zed) == [("zed", "mentioned")]   # `Dean` alone is no one's first name
    assert heard("I'm Renn will from Boston.", EAR) == []                    # a longer name, held back
    assert heard("I'm Renn Will from Boston.", EAR) == []
    assert heard("I'm Renn from Boston.", EAR) == [("wren", "introduced")]


def test_review_a_one_letter_entry_is_none():
    people = fp.People([{"name": "Bastian", "slug": "bastian", "sounds_like": ["’s", "G", "Bastien"]}])
    assert heard("Hi S.", people) == [] and heard("Plan G.", people) == []
    assert heard("I met Bastien.", people) == [("bastian", "mentioned")]
