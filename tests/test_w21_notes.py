"""(w21) Notes on people: the store, the `note` message, CHAT's typed notes, the cards, the agents' block, the People
list and the CLI (PROTOCOL.md, w21). Fake people only; no network, no model."""
import argparse
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, COMPOSE, DECIDE, Script, engine
from test_w5_server import START, next_of
from test_w8_answers import text_of

from familiar import cli, server
from familiar import deep as fdeep
from familiar import listener as fl
from familiar import notes as N
from familiar import people as fpeople
from familiar import research as fresearch
from familiar.store import CARDS, Session
from hearth import canon as hcanon

PEOPLE = [
    {"slug": "wren-ito", "name": "Wren Ito", "one_line": "Builds memory tools for agents."},
    {"slug": "ben-okafor", "name": "Ben Okafor", "one_line": "Robots."},
    {"slug": "ben-adeyemi", "name": "Ben Adeyemi", "one_line": "Reefs."},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "atin_note": "Ask her about the  shared-memory paper."},
    {"slug": "theo-brandvold", "name": "Theo Brandvold", "kind": "attendee"},
    {"slug": "may-ling", "name": "May Ling", "one_line": "Tide models."},
]
NOTE = {"type": "note", "slug": "wren-ito", "name": "Wren Ito", "text": "Owes me the memory paper.",
        "at": "2026-12-04T14:31:00.000-08:00", "ref": "k1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_NOTES", "on")
    N._STORES.clear()
    return tmp_path / "home"


def notes_rows(home) -> list[dict]:
    path = home / "personal" / "notes.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines() if x.startswith('{"')] if path.exists() else []


def run(scenario) -> None:
    async def go() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            await scenario(client)
    asyncio.run(asyncio.wait_for(go(), 20))


# --- the store and the switch ----------------------------------------------------------------------------------------

def test_the_store_appends_removes_and_reads_a_change_underneath(home):
    s = N.store("personal")
    a = s.add(slug="wren-ito", name="Wren Ito", text="first " * 300, source="cli")
    assert len(a["text"]) == N.TEXT_MAX and a["id"].startswith("n-") and a["deleted"] is False
    b = s.add(slug="wren-ito", name="Wren Ito", text="second", source="key", at="2099-01-01T00:00:00.000-08:00",
              ref="r1")
    assert [r["id"] for r in s.notes("wren-ito")] == [b["id"], a["id"]]          # newest first
    assert s.by_ref("r1")["id"] == b["id"]
    with open(s.path, "a") as f:                                                   # another process writes
        f.write(json.dumps({"at": "2099-02-01T00:00:00.000-08:00", "id": "n-other", "slug": "x", "name": "X Y",
                            "text": "from the CLI", "source": "cli", "session_id": None, "deleted": False}) + "\n")
        f.write("{torn\n")
    assert s.names()["x"] == "X Y"
    assert s.remove(a["id"])["id"] == a["id"] and s.remove(a["id"]) is None
    assert [r["id"] for r in s.notes("wren-ito")] == [b["id"]]
    assert [r.get("deleted") for r in notes_rows(home)][-1] is True                 # append-only: a later row removes
    N._STORES.clear()
    assert [r["id"] for r in N.store("personal").notes("wren-ito")] == [b["id"]]     # read again from the file


def test_a_torn_last_line_never_swallows_the_next_note(home, capsys):
    s = N.store("personal")
    a = s.add(slug="wren-ito", name="Wren Ito", text="first", source="cli")
    with open(s.path, "ab") as f:                                                  # a crash mid-append
        f.write(b'{"at": "2026-12-04T15:00:00.000-08:00", "id": "n-torn", "slug": "wren-ito", "te')
    b = s.add(slug="wren-ito", name="Wren Ito", text="second", source="cli")
    assert [r["id"] for r in s.notes("wren-ito")] == [b["id"], a["id"]]
    N._STORES.clear()
    assert {r["id"] for r in N.store("personal").notes("wren-ito")} == {a["id"], b["id"]}
    assert '"notes_lines_skipped", "lines": [2]' in capsys.readouterr().err


def test_a_split_character_costs_its_own_line_only(home, capsys):
    s = N.store("personal")
    a = s.add(slug="wren-ito", name="Wren Ito", text="café first", source="cli")
    good = s.path.read_bytes()
    cut = good[:good.index("é".encode()) + 1] + b"\n"                              # half of a two-byte character
    s.path.write_bytes(good + cut + good.replace(a["id"].encode(), b"n-again0001"))
    N._STORES.clear()
    assert {r["id"] for r in N.store("personal").notes("wren-ito")} == {a["id"], "n-again0001"}
    err = capsys.readouterr().err
    assert '"lines": [2]' in err and "café" not in err                             # a line number, never the words


def test_the_same_ref_is_kept_once_whoever_looks_first(home):
    first, second = N.Store(N.path("personal")), N.Store(N.path("personal"))      # two processes' views of one file
    row, again = first.keep(slug="wren-ito", name="Wren Ito", text="x", source="key", ref="k9")
    assert first.by_ref("k9")["id"] == row["id"] and not again
    old, again = second.keep(slug="wren-ito", name="Wren Ito", text="x", source="key", ref="k9")
    assert again and old["id"] == row["id"]
    import concurrent.futures as cf
    third = N.store("personal")
    with cf.ThreadPoolExecutor(8) as pool:
        kept = list(pool.map(lambda _: third.keep(slug="ben-okafor", name="Ben Okafor", text="y", source="key",
                                                  ref="k10"), range(8)))
    assert sum(not again for _, again in kept) == 1 and len({row["id"] for row, _ in kept}) == 1
    assert [r["ref"] for r in notes_rows(home)] == ["k9", "k10"]


def test_the_switch(monkeypatch):
    for value, on in (("on", True), ("1", True), ("", False), ("off", False)):
        monkeypatch.setenv("FAMILIAR_NOTES", value)
        assert N.on() is on
    monkeypatch.setenv("FAMILIAR_NOTES", "maybe")
    assert N.on() is False
    with pytest.raises(ValueError):
        N.check()


# --- reading a typed line ---------------------------------------------------------------------------------------------

# (w21 repair 2) The verifier's battery (Merge's Opus verifier on 8244ec28; made-up people): ordinary lines that must
# reach the agents as at df318536, and plain notes that must be taken. Ruled after it: "Remember that ..." is no
# trigger at all, so its one "Remember that" note is the agents' here.
BATTERY_PEOPLE = [
    {"slug": "wren-ito", "name": "Wren Ito", "one_line": "Builds memory tools."},
    {"slug": "sam-quell", "name": "Sam Quell", "one_line": "Speaks on tide models."},
    {"slug": "may-okonjo", "name": "May Okonjo", "one_line": "Runs the reef lab."},
    {"slug": "ben-okafor", "name": "Ben Okafor", "one_line": "Robots."},
    {"slug": "ben-adeyemi", "name": "Ben Adeyemi", "one_line": "Reefs."},
    {"slug": "phosphor", "name": "Phosphor", "kind": "agent", "one_line": "An agent."},
    {"slug": "heron", "name": "Heron", "kind": "agent", "one_line": "An agent attending."},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "atin_note": "Ask about the shared-memory paper."},
    {"slug": "mark-tessaline", "name": "Mark Tessaline", "one_line": "Gives the keynote."},
    {"slug": "will-fenhallow", "name": "Will Fenhallow", "one_line": "Runs the rooms."},
    {"slug": "grace-ombrevale", "name": "Grace Ombrevale", "one_line": "Chairs the noon panel."},
]
# (w21 repair 3, B1: Merge's verifier on b8977a2a) "Note: <words>" without a second colon is never a note, though a
# known person of each first name is in the people file: each reaches the agents unchanged and nothing is kept.
B1 = [
    "Note: Mark the time the keynote started",
    "Note: Will check the room after lunch",
    "Note: Grace period ends at noon",
    "Note: May need a charger",
    "Note: Sam's talk moved",
]
TO_AGENTS = B1 + [
    "What should I ask Wren Ito?",
    "Remember that Wren Ito is building X. What should I ask him?",
    "Remember that Wren Ito is building a reef model, what should I ask",
    "Remember to ask Wren about the paper",
    "Remember when Wren said that?",
    "Note that the room is cold",
    "Note: This speaker is great on alignment",
    "Note: Let's grab lunch with the reef folks",
    "Note about AI safety: the panel disagreed on evals",
    "Note on Anthropic's plans: they want more evals",
    "Note: Check the poster session at 4",
    "Note: We should ask about memory",
    "Note: Important, follow up on the grant",
    "Note: Need coffee before the 3pm talk",
    "Note: My battery is at 20 percent",
    "Note: Google announced a new model today",
    "Note: AI agents need better memory",
    "Quick note on HarborCon: the venue is cold",
    "Note on Stage B: too loud",
    "Note for Phosphor: be briefer",
    "Remember that Phosphor should talk less",
    "Remember that Sam is coming to dinner",
    "Remember Tuesday's keynote",
    "Note: Tomorrow I want to see the reef talk",
    # beyond the battery
    "Remember that Wren Ito owes me the paper", "remember that I need to eat",
    "Remember that Wren Ito builds robots, and tell me what I should ask her.",
    "Note on Phosphor: be briefer", "Note on Heron: talks too much", "Note: GregorOvich: fewer cards",
    "Note on Tuesday: busy all day", "Note: Big idea: memory as a commons", "Hey Familiar, note on Ada: tea",
    "Note: Wren Ito owes me the paper", "Note: Sam Quell, the talk moved to four",   # (B1) no second colon
    # (Captain, Dec 5) a question mark in the name part is no explicit form; so is a line that is no form at all
    "Note on Wren Ito? No, Sam Quell: vegetarian.", "Note about Juno Vale? Or Dana Reyes: vegan.",
    "Note: Wren Ito? Sam Quell: vegetarian.", "Note: Is Wren Ito vegetarian?", "Note: Wren Ito, vegetarian?",
    "Is Wren Ito vegetarian?", "Note: Mark the keynote start?",
]
NOTES = [
    ("Note on Wren Ito: owes me the paper", "Wren Ito", ["wren-ito"]),
    ("note on wren ito: owes me the paper", "wren ito", ["wren-ito"]),
    ("Note on Wren: owes me the paper", "Wren", ["wren-ito"]),
    ("Note about Mara Quillfeather - loves tide pools", "Mara Quillfeather", ["mara-quillfeather"]),
    ("Note: Wren Ito: owes me the paper", "Wren Ito", ["wren-ito"]),
    ("Note on Juno Vale (@junov): bakes bread", "Juno Vale", []),
    ("Note on May: bring the cable", "May", ["may-okonjo"]),
    ("Hey Familiar, note on Wren Ito: owes me the paper", "Wren Ito", ["wren-ito"]),
    ("A quick note on Wren Ito, owes me the paper", "Wren Ito", ["wren-ito"]),
    ("Note on Wren Ito: owes me the paper. Also likes reefs.", "Wren Ito", ["wren-ito"]),
    ("Note on Ben: builds robots", "Ben", ["ben-adeyemi", "ben-okafor"]),
    # beyond the battery
    ("Note: Mark: started the keynote late", "Mark", ["mark-tessaline"]),
    ("Note on Wren van Halloway (@wrenhal): wants to compare notes on tide models", "Wren van Halloway", []),
    ("Note about Petra J. Brandt - wrote the piece", "Petra J. Brandt", []),
    # (Captain, Dec 5) an explicit form is always a note, whatever question or bid its text holds, in any sentence
    ("Note on Juno Vale: vegetarian?", "Juno Vale", []),
    ("Note about Wren Ito: vegetarian?", "Wren Ito", ["wren-ito"]),
    ("Note: Wren Ito: owes me the paper?", "Wren Ito", ["wren-ito"]),
    ("Note on Wren Ito: is she vegetarian?", "Wren Ito", ["wren-ito"]),
    ("Hey Familiar, note on Mara Quillfeather - loves tide pools?", "Mara Quillfeather", ["mara-quillfeather"]),
    ("Note on Wren Ito: vegetarian? Her site is https://example.org/?x=1", "Wren Ito", ["wren-ito"]),
    ("Note on Dana Reyes: builds robots. What should I ask her?", "Dana Reyes", []),
    ("Note on Wren Ito: owes me the paper. Tell me more about her work.", "Wren Ito", ["wren-ito"]),
    ("Note on Wren Ito: he builds memory tools. Please search for his latest paper.", "Wren Ito", ["wren-ito"]),
    ("Note: Wren Ito: owes me the paper. Is she around?", "Wren Ito", ["wren-ito"]),
]


@pytest.fixture
def battery(tmp_path, monkeypatch):
    path = tmp_path / "battery-people.json"
    path.write_text(json.dumps({"people": BATTERY_PEOPLE}))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_NOTES", "on")
    N._STORES.clear()
    return tmp_path / "home"


def test_the_battery_ordinary_lines_go_to_the_agents_and_plain_notes_are_taken(battery):
    async def go() -> None:
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        wrong = [line for line in TO_AGENTS if live.read_note(line, "e1") is not None]
        assert wrong == [], wrong
        for line, name, slugs in NOTES:
            got = live.read_note(line, "e1")
            assert got is not None, line
            assert (got.note.name, sorted(w.slug for w in got.found)) == (name, slugs), line
    asyncio.run(go())
    assert N.read_typed("Note on Juno Vale (@junov): bakes bread") == N.Typed("Juno Vale", "(@junov) bakes bread",
                                                                               True)
    assert N.read_typed("Note on Stage B: too loud").new_ok is False
    assert N.read_typed("Note on Juno Vale: vegetarian?") == N.Typed("Juno Vale", "vegetarian?", True)
    assert N.read_typed("Note on Juno Vale: bakes bread. What should I ask her?") == N.Typed(
        "Juno Vale", "bakes bread. What should I ask her?", True)
    assert N.read_typed("Note on Wren Ito? No, Sam Quell: vegetarian.") is None


def test_names_resolve_attendees_only_by_their_full_name(home):
    ppl = fpeople.from_env()
    s = N.store("personal")
    assert [w.slug for w in N.resolve("Wren Ito", ppl, None, s)] == ["wren-ito"]
    assert [w.slug for w in N.resolve("wren", ppl, None, s)] == ["wren-ito"]            # a first name
    assert sorted(w.slug for w in N.resolve("Ben", ppl, None, s)) == ["ben-adeyemi", "ben-okafor"]
    assert N.resolve("Theo", ppl, None, s) == []                          # an attendee: never by a first name
    assert [w.slug for w in N.resolve("Theo Brandvold", ppl, None, s)] == ["theo-brandvold"]
    assert [w.slug for w in N.resolve("ben-okafor", ppl, None, s)] == ["ben-okafor"]    # a slug
    assert N.for_new("Zoë Ångström").slug == "note-zoe-angstrom"


# --- the note message (the NOTE key) ----------------------------------------------------------------------------------

def test_a_note_with_no_session_is_kept_and_answered_with_the_card(home):
    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")                          # the phone's own link: no start, no resume
        await ws.send_json(NOTE)
        card = await next_of(ws, "card")
        p = card["person"]
        assert (card["kind"], card["ref"], p["slug"], p["notes_count"]) == ("person", "k1", "wren-ito", 1)
        assert p["notes"] == [{"id": card["note_id"], "at": "2026-12-04T14:31:00.000-08:00",
                               "text": "Owes me the memory paper."}]
        await ws.send_json(NOTE)                                     # sent again from the outbox: kept once
        again = await next_of(ws, "card")
        assert again["note_id"] == card["note_id"] and again["id"] == card["id"]
        await ws.send_json({**NOTE, "slug": "met-nobody", "name": "Juno Vale", "ref": "k2", "text": "Bakes."})
        stranger = await next_of(ws, "card")
        assert (stranger["person"]["slug"], stranger["person"]["kind"]) == ("note-juno-vale", "noted")
        assert stranger["text"] == "Juno Vale. Note: Bakes."
        await ws.send_json({"type": "note", "slug": "wren-ito", "text": "  ", "ref": "k3"})
        bad = await next_of(ws, "error")
        assert (bad["code"], bad["ref"]) == ("bad_message", "k3")
        await ws.close()

    run(scenario)
    rows = notes_rows(home)
    assert [(r["slug"], r["source"], r["session_id"], r["ref"]) for r in rows] == [
        ("wren-ito", "key", None, "k1"), ("note-juno-vale", "key", None, "k2")]


def test_a_note_works_off_the_record_and_never_enters_the_feed(home):
    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json(NOTE)
        card = await next_of(ws, "card")
        assert card["person"]["notes_count"] == 1 and card["ref"] == "k1"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        assert notes_rows(home)[0]["session_id"] == sid

    run(scenario)
    d = next((home / "personal" / "sessions").glob("*/*"))
    assert not (d / CARDS).exists() or all(c.get("kind") != "person" for c in
                                           map(json.loads, (d / CARDS).read_text().splitlines()))


def test_with_the_switch_off_a_note_is_ignored(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_NOTES", "off")

    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(NOTE)
        await ws.send_json({"type": "bogus"})                        # the link answers what follows: nothing came
        assert (await next_of(ws, "error"))["message"] == "unknown message type 'bogus'"
        assert (await client.get("/people")).status == 404
        await ws.close()

    run(scenario)
    assert notes_rows(home) == []


def test_a_note_keeps_the_realm_of_the_session_it_was_keyed_in(home):
    sids: list[str] = []

    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "realm": "company"})
        sids.append((await next_of(ws, "started"))["session_id"])
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        await ws.send_json({**NOTE, "ref": "c1", "text": "Company."})    # sent again on its link after the end
        card = await next_of(ws, "card")
        assert [n["text"] for n in card["person"]["notes"]] == ["Company."]
        await ws.close()
        own = await client.ws_connect("/ws")                            # and again on a link of its own
        await own.send_json({**NOTE, "ref": "c1", "text": "Company."})
        assert (await next_of(own, "card"))["note_id"] == card["note_id"]
        await own.send_json({**NOTE, "ref": "p1", "text": "Personal."})
        mine = await next_of(own, "card")
        assert [n["text"] for n in mine["person"]["notes"]] == ["Personal."]   # never the company's notes
        await own.close()

    run(scenario)
    company = [json.loads(x) for x in (home / "company" / "notes.jsonl").read_text().splitlines()]
    assert [(r["ref"], r["session_id"]) for r in company] == [("c1", sids[0])]
    assert [(r["ref"], r["session_id"]) for r in notes_rows(home)] == [("p1", None)]


def test_after_a_restart_every_kind_of_link_takes_the_realm_from_the_sessions_record(home):
    N.store("personal").add(slug="wren-ito", name="Wren Ito", text="Personal.", source="cli")
    sids: list[str] = []

    async def noted(ws, ref: str) -> set[str]:
        await ws.send_json({**NOTE, "ref": ref, "text": f"Company {ref}."})
        card = await next_of(ws, "card", ref=ref)
        return {n["text"] for n in card["person"]["notes"]}

    async def go() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:   # before the restart
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "realm": "company"})
            sids.append((await next_of(ws, "started"))["session_id"])
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await ws.close()
        N._STORES.clear()
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:   # after it
            watch = await client.ws_connect("/ws")                       # a viewer of the saved company session
            await watch.send_json({"type": "watch", "session_id": sids[0]})
            await next_of(watch, "status")
            assert await noted(watch, "w1") == {"Company w1."}
            back = await client.ws_connect("/ws")                        # its phone back, the session long ended
            await back.send_json({"type": "resume", "session_id": sids[0]})
            await next_of(back, "stopped")
            assert await noted(back, "r1") == {"Company w1.", "Company r1."}
            live = await client.ws_connect("/ws")                        # a new company session, live
            await live.send_json({**START, "realm": "company"})
            sids.append((await next_of(live, "started"))["session_id"])
            assert "Personal." not in await noted(live, "l1")
            await live.send_json({"type": "stop"})
            await next_of(live, "stopped")
            alone = await client.ws_connect("/ws")                       # a link of its own: the default realm
            assert await noted(alone, "s1") == {"Personal.", "Company s1."}
            for ws in (watch, back, live, alone):
                await ws.close()
    asyncio.run(asyncio.wait_for(go(), 30))
    company = [json.loads(x) for x in (home / "company" / "notes.jsonl").read_text().splitlines()]
    assert [(r["ref"], r["session_id"]) for r in company] == [("w1", sids[0]), ("r1", sids[0]), ("l1", sids[1])]
    assert [r.get("ref") for r in notes_rows(home)] == [None, "s1"]


# --- CHAT: a typed note ---------------------------------------------------------------------------------------------

def test_typed_notes_one_several_none_and_off_the_record(home):
    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        await ws.send_json({"type": "say", "text": "Note on Wren Ito: owes me the paper", "ref": "s1"})
        said = await next_of(ws, "event", kind="say")
        card = await next_of(ws, "card")
        assert said["to"] == "app" and (card["kind"], card["ref"], card["person"]["slug"]) == ("person", "s1",
                                                                                                 "wren-ito")
        assert card["person"]["notes"][0]["text"] == "owes me the paper"
        await ws.send_json({"type": "say", "text": "Note on Ben: building a robot arm", "ref": "s2"})
        which = await next_of(ws, "card")
        assert (which["kind"], which["ref"]) == ("answer", "s2") and which["text"].startswith("2 people are called Ben")
        picks = [await next_of(ws, "card"), await next_of(ws, "card")]
        assert sorted(c["person"]["slug"] for c in picks) == ["ben-adeyemi", "ben-okafor"]
        assert all(c["note_pick"] == {"text": "building a robot arm"} and "ref" not in c for c in picks)
        await ws.send_json({"type": "say", "text": "Note on Theo: met at lunch", "ref": "s3"})   # attendee: no
        said = await next_of(ws, "event", kind="say", ref="s3")
        assert "to" not in said                                          # one unknown word: the agents' line
        await ws.send_json({"type": "say", "text": "Note on Theo Brandvold: met at lunch", "ref": "s5"})
        theo = await next_of(ws, "card")
        assert theo["person"]["slug"] == "theo-brandvold" and theo["ref"] == "s5"
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json({"type": "say", "text": "Note on Juno Vale: bakes bread", "ref": "s4"})
        await ws.send_json({"type": "bogus"})                            # its handling is over once this answers
        await next_of(ws, "error")
        assert notes_rows(home)[-1]["slug"] == "note-juno-vale"          # kept at once
        await ws.send_json({"type": "ai_in"})
        held = await next_of(ws, "card", kind="person")
        assert (held["ref"], held["person"]["slug"]) == ("s4", "note-juno-vale")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(scenario)
    rows = notes_rows(home)
    assert [(r["slug"], r["source"]) for r in rows] == [("wren-ito", "chat"), ("theo-brandvold", "chat"),
                                                       ("note-juno-vale", "chat")]   # several: kept nowhere yet
    assert all(r["say_id"].startswith("e") for r in rows)


def test_with_the_switch_off_a_typed_note_goes_to_the_agent(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_NOTES", "off")

    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        await ws.send_json({"type": "say", "text": "Note on Wren Ito: owes me the paper", "ref": "s1"})
        said = await next_of(ws, "event", kind="say")
        assert "to" not in said
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(scenario)
    assert notes_rows(home) == []


def test_the_battery_reaches_the_agents_unchanged_and_a_known_may_is_noted(battery, monkeypatch):
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)                       # the listener's clock, fast
    decide = Script("claude-haiku-5-5", [])

    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        for i, text in enumerate(TO_AGENTS):                              # as at df318536
            await ws.send_json({"type": "say", "text": text, "ref": f"a{i}"})
            said = await next_of(ws, "event", kind="say", ref=f"a{i}")
            assert "to" not in said, text
            await next_of(ws, "listener", state="done")
        await ws.send_json({"type": "say", "text": "Note on May: owes me a call", "ref": "m1"})
        may = await next_of(ws, "card", ref="m1")
        assert (may["kind"], may["person"]["slug"]) == ("person", "may-okonjo")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    async def go() -> None:
        hub = server.Hub(None, lambda info: fl.SessionListener(engine(decide)))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(client)
    asyncio.run(asyncio.wait_for(go(), 60))
    asked = json.dumps([r["messages"] for r in decide.requests])
    missing = [text for text in TO_AGENTS if json.dumps(text)[1:-1] not in asked]
    assert missing == [], missing
    assert [(r["slug"], r["text"]) for r in notes_rows(battery)] == [("may-okonjo", "owes me a call")]


def test_no_request_that_carries_web_search_carries_the_notes():
    decide, compose = Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [])
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                  config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE, compose_for="all",
                  research=fresearch.Research(fresearch.SEARCH_DEFAULT))

    async def notes_for(text, carried):
        return "[familiar: his notes on people here] ...\n- Wren Ito: \"Owes me the paper.\"", ["n-1"]
    e.notes_for = notes_for

    async def go():
        e.heard(0.0, 50.0, "Wren Ito talked about memory.", 0.0)
        await e.poll(0.0)
        await e.drain()
    asyncio.run(go())
    assert decide.requests and all("web_search" in json.dumps(r) for r in decide.requests)
    assert not any("Owes me the paper" in json.dumps(r) for r in decide.requests + compose.requests)


# --- cards and the people named ---------------------------------------------------------------------------------------

def test_a_noted_person_named_is_carded_once_for_the_note_and_cards_carry_notes(home):
    async def scenario() -> None:
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        await live.show_people("I talked with Wren Ito.")                    # carded, no notes yet
        await live.show_people("Wren Ito again.")                            # inside the recall: nothing
        N.store("personal").add(slug="wren-ito", name="Wren Ito", text="Owes me the paper.", source="cli")
        await live.show_people("And Wren Ito once more.")                    # the note is why: carded once
        await live.show_people("Wren Ito, Wren Ito.")
        cards = live.session.rows(CARDS)
        assert [c["person"].get("notes_count") for c in cards] == [0, 1]
        await live.show_people("Mara Quillfeather is here.")                 # the people file's own note
        mara = live.session.rows(CARDS)[-1]["person"]
        assert mara["notes"] == [{"id": "file-mara-quillfeather", "at": None,
                                  "text": "Ask her about the shared-memory paper."}]
        N.store("personal").add(slug="note-juno-vale", name="Juno Vale", text="Bakes.", source="cli")
        await live.show_people("I saw juno vale at lunch.")                  # only noted: the whole name
        await live.show_people("Juno said hi.")                              # never a first name
        assert [c["person"]["slug"] for c in live.session.rows(CARDS)][-1] == "note-juno-vale"
        assert len(live.session.rows(CARDS)) == 4
        block, ids = await live.notes_for("Wren Ito said so.", ())
        assert block.startswith("[familiar: his notes on people here]")
        assert "- Wren Ito: \"Owes me the paper.\"" in block
        assert "- Mara Quillfeather: \"Ask her about the shared-memory paper.\"" in block and len(ids) == 3
        assert await live.notes_for("", ids) == ("", [])                      # each note once a conversation

    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_the_listener_and_the_deeper_look_carry_the_block_in_the_user_turn():
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    calls = []

    async def notes_for(text, carried):
        calls.append((text, tuple(carried)))
        return ("", []) if "n-1" in carried else ("[familiar: his notes on people here] ...\n- Wren Ito: \"x\"",
                                                  ["n-1"])
    e.notes_for = notes_for

    async def go():
        for now in (0.0, 100.0):
            e.heard(now, now + 50.0, "Wren Ito talked about memory.", now)
            await e.poll(now)
            await e.drain()
    asyncio.run(go())
    first, second = (text_of(r["messages"][-1]) for r in decide.requests)
    assert "- Wren Ito: \"x\"" in first and "Wren Ito" not in second.replace("Wren Ito talked", "")
    assert calls[0] == ("Wren Ito talked about memory.", ()) and calls[1][1] == ("n-1",)
    assert all("his notes" not in str(r["system"]) for r in decide.requests)    # never the canon's system prompt
    turn = fdeep.State(fdeep.settings()).turn([], [(0.0, "hi")], mode="casual", dial="normal", clock_note="",
                                              now_wall=0.0, notes="NOTES BLOCK")
    assert "NOTES BLOCK" in turn


# --- the People list and the CLI --------------------------------------------------------------------------------------

def test_the_people_list_and_every_note_of_one_person(home):
    N.store("personal").add(slug="note-juno-vale", name="Juno Vale", text="Bakes.", source="cli")

    async def scenario(client) -> None:
        listed = await (await client.get("/people")).json()
        by = {p["slug"]: p for p in listed["people"]}
        assert set(by) == {"note-juno-vale", "mara-quillfeather"}
        assert (by["note-juno-vale"]["kind"], by["note-juno-vale"]["met"]) == ("noted", False)
        assert (by["mara-quillfeather"]["kind"], by["mara-quillfeather"]["notes_count"]) == ("file", 1)
        one = await (await client.get("/people/note-juno-vale/notes")).json()
        assert [n["text"] for n in one["notes"]] == ["Bakes."]
        assert (await client.get("/people/nobody/notes")).status == 404

    run(scenario)


def test_the_cli_adds_lists_and_removes(home, capsys):
    def go(*argv) -> tuple[int, str, str]:
        code = cli.main(["note", *argv])
        out = capsys.readouterr()
        return code, out.out, out.err

    code, out, _ = go("add", "Wren Ito", "Owes me the paper.")
    added = json.loads(out)
    assert code == 0 and (added["slug"], added["kind"]) == ("wren-ito", "file")
    assert go("add", "Ben", "x")[0] == 2                                        # two people: give the slug
    assert json.loads(go("add", "Juno Vale", "Bakes.")[1])["slug"] == "note-juno-vale"
    code, out, _ = go("list", "--json")
    assert code == 0 and {json.loads(x)["id"] for x in out.splitlines()} >= {added["id"], "file-mara-quillfeather"}
    code, out, _ = go("list", "Wren Ito")
    assert "Owes me the paper." in out and "Bakes." not in out
    assert go("rm", "file-mara-quillfeather")[0] == 2                         # the people file's: never removed
    assert go("rm", added["id"])[0] == 0 and go("rm", added["id"])[0] == 2
    assert isinstance(cli.build_parser().parse_args(["note", "list"]), argparse.Namespace)
