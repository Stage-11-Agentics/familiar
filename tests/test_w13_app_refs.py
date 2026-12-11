"""(w13 with w12) A line to the app typed on a card's page carries the page's `ref`: what the desk makes of it (the
answer, the feedback card, a notice) carries that ref too, so the phone files it in that page's conversation instead of
leaving the page waiting for an answer that came as a card of its own."""

import asyncio
import json
import shutil

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import Script
from test_w5_server import START, barrier, next_of
from test_w8_answers import GOOD, Slow
from test_w12_help import HOW, HOW_TEXT, run, scripted
from test_w14_day import PEOPLE, SCHEDULE, day_cards, recording, slow_fake

from familiar import engines, myday, server
from familiar import help as fhelp

ABOUT = {"id": "c1", "kind": "fact", "text": "The tide keeps a memory of the moon."}


async def cards_of(ws, seen, *kinds):
    """The next card of each kind, in whatever order they come."""
    got: dict[str, dict] = {}
    while len(got) < len(kinds):
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        seen.append(msg)
        if msg.get("type") == "card" and msg.get("kind") in kinds:
            got.setdefault(msg["kind"], msg)
    return [got[k] for k in kinds]


def test_what_the_desk_makes_of_a_typed_line_carries_its_ref(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [HOW, HOW])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question: how do I log feedback?", "ref": "q1",
                            "about": ABOUT})
        said = await next_of(ws, "event", seen, kind="say")
        assert (said["to"], said["ref"], said["about"]) == ("app", "q1", ABOUT)
        answer = await next_of(ws, "card", seen, kind="help")
        assert (answer["text"], answer.get("ref")) == (HOW_TEXT, "q1")
        await ws.send_json({"type": "say", "text": "Feedback item: the page is lovely", "ref": "q2", "about": ABOUT})
        assert (await next_of(ws, "card", seen, kind="feedback")).get("ref") == "q2"
        # Off the record each waits for `ai_in`, and still carries its ref.
        await ws.send_json({"type": "ai_out"})
        await ws.send_json({"type": "say", "text": "App question: how do I end?", "ref": "q3"})
        await ws.send_json({"type": "say", "text": "Feedback item: the stripes are great", "ref": "q4"})
        await barrier(ws, seen)
        await ws.send_json({"type": "ai_in"})
        helped, noted = await cards_of(ws, seen, "help", "feedback")
        assert (helped.get("ref"), noted.get("ref")) == ("q3", "q4")
        # A line sent with no ref adds none.
        await ws.send_json({"type": "say", "text": "Feedback item: plain"})
        assert "ref" not in await next_of(ws, "card", seen, kind="feedback")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), compose), scenario)


def test_the_notice_for_an_app_question_carries_its_ref(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question: how do I change the voice?", "ref": "q1"})
        assert (await next_of(ws, "card", seen, kind="notice")).get("ref") == "q1"
        await ws.send_json({"type": "say", "text": "App question.", "ref": "q2"})   # waits for its question
        await ws.send_json({"type": "stop"})                                         # which never comes
        await next_of(ws, "stopped", seen)
        alone, = [m for m in seen if m["type"] == "card" and m.get("text") == fhelp.ALONE_TEXT]
        assert alone.get("ref") == "q2"

    run(tmp_path, monkeypatch, None, scenario)          # --listener off: no one to ask


# --- (w13 with w14) "my day" typed on a card's page: every outcome carries its ref ----------------------------------
# From the review of 05deec8 (A2, F2): `fhelp.Day` carried no line id, so no day card, refusal or notice carried the
# ref and the page read THINKING forever. Fable's probe `test_probe_day_ref.py` is the first test here.

@pytest.fixture
def home(tmp_path, monkeypatch):
    """test_w14_day's home: its programme and people beside an empty FAMILIAR_HOME."""
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.delenv("FAMILIAR_THRESHOLD_GAP", raising=False)
    monkeypatch.setenv("FAMILIAR_EVENT", "the Harbor Conference")
    return tmp_path / "home"


def day_room(home, monkeypatch, reader, scenario, *, realm: str = "personal") -> None:
    """A server whose "my day" reader is `reader`, and `scenario(hub, ws, sid)` on a session it started."""
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def go() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "realm": realm})
            sid = (await next_of(ws, "started"))["session_id"]
            await scenario(hub, ws, sid)
    asyncio.run(go())


def owed_notices(home, realm: str = "personal") -> list[dict]:
    sess = next((home / realm / "sessions").glob("*/*"))
    return json.loads((sess / "session.json").read_text()).get("notices_owed") or []


def test_a_typed_my_day_line_with_a_ref_is_settled_by_its_day_card(home, monkeypatch):
    async def scenario(hub, ws, sid) -> None:
        live = hub.live[sid]
        await ws.send_json({"type": "say", "text": "My day?", "ref": "q1"})
        ev = await next_of(ws, "event", kind="say")
        assert (ev["to"], ev["ref"]) == ("app", "q1")
        card = await next_of(ws, "card", kind="day")
        assert (card.get("ref"), card["day"]["reason"]) == ("q1", "asked")
        await ws.send_json({"type": "say", "text": "my day: Rosalind instead", "ref": "q2", "about": ABOUT})
        changed = await next_of(ws, "card", kind="day")
        assert (changed.get("ref"), changed["day"]["reason"]) == ("q2", "changed")
        await ws.send_json({"type": "say", "text": "my day: something odd", "ref": "q3"})
        unclear = await next_of(ws, "card", kind="day")
        assert (unclear.get("ref"), unclear["day"]["reason"]) == ("q3", "unclear")

        def broken(*_):
            raise RuntimeError("the reader fell over")
        hub.day_reader = broken                                          # an unsuccessful read: told, by its ref
        await ws.send_json({"type": "say", "text": "my day: pick Ottilie", "ref": "q4"})
        failed = await next_of(ws, "card", kind="day")
        assert (failed.get("ref"), failed["day"]["reason"]) == ("q4", "unclear")
        hub.day_reader = None                                            # no model to read it
        await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol", "ref": "q5"})
        none = await next_of(ws, "card", kind="day")
        assert none.get("ref") == "q5" and "no model to read it" in none["text"]
        programme = myday.programme
        monkeypatch.setattr(myday, "programme", broken)                  # a failure before any read: a notice
        await ws.send_json({"type": "say", "text": "my day: pick Calla", "ref": "q6"})
        notice = await next_of(ws, "card", kind="notice")
        monkeypatch.setattr(myday, "programme", programme)
        assert notice.get("ref") == "q6" and notice["text"].startswith('No answer to "my day: pick Calla"')
        assert live.app_refs == {} and {"q1", "q2", "q3", "q4", "q5", "q6"} <= set(live.settled_by_ref)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "my day: Rosalind instead", "ref": "q2"})  # resent: never read again
        assert await next_of(ws, "event", seen, kind="say") == live.says_by_ref["q2"]
        assert await next_of(ws, "card", seen, kind="day") == changed
        await barrier(ws, seen)
        assert [m for m in seen if m["type"] == "card"] == [changed]
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    day_room(home, monkeypatch, myday.reader("fake"), scenario)
    assert [c.get("ref") for c in day_cards(home)] == ["q1", "q2", "q3", "q4", "q5"]


def test_a_my_day_line_held_off_the_record_carries_its_ref_when_he_is_back(home, monkeypatch):
    async def scenario(hub, ws, sid) -> None:
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json({"type": "say", "text": "my day: pick Rosalind", "ref": "p1"})   # held: read once he is back
        await next_of(ws, "event", kind="say")
        await ws.send_json({"type": "ai_in"})
        assert (await next_of(ws, "card", kind="day")).get("ref") == "p1"
        hub.day_reader = slow_fake(0.4)
        await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol", "ref": "p2"})
        await asyncio.sleep(0.1)
        await ws.send_json({"type": "ai_out"})                           # its card is made while he is off
        await next_of(ws, "event", kind="ai_out")
        await asyncio.sleep(0.6)
        await ws.send_json({"type": "ai_in"})
        card = await next_of(ws, "card", kind="day")
        assert card["text"].startswith("Picked Dagny Ferreol") and card.get("ref") == "p2"
        assert hub.live[sid].app_refs == {}
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    day_room(home, monkeypatch, myday.reader("fake"), scenario)


def test_my_day_refused_at_the_stop_carries_its_ref(home, monkeypatch):
    async def scenario(hub, ws, sid) -> None:
        await ws.send_json({"type": "say", "text": "my day: pick Rosalind", "ref": "s1"})
        await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol", "ref": "s2"})
        await ws.send_json({"type": "say", "text": "My day?", "ref": "s3"})
        await asyncio.sleep(0.1)
        await ws.send_json({"type": "stop"})
        seen: list[dict] = []
        await next_of(ws, "stopped", seen)
        cards = {c.get("ref"): c for c in seen if c["type"] == "card" and c["kind"] == "day"}
        assert cards["s1"]["text"].startswith("Picked Rosalind")
        assert "the session ended before it was read" in cards["s2"]["text"]
        assert cards["s3"]["day"]["reason"] == "asked"                   # (w13) asked with no words: his day
        assert set(cards) == {"s1", "s2", "s3"}

    day_room(home, monkeypatch, recording([], {"pick Rosalind": 0.5}), scenario)


def test_my_day_dropped_after_the_settle_or_typed_off_then_end_carries_its_ref(home, monkeypatch):
    monkeypatch.setattr(server, "DAY_SETTLE_S", 0.2)

    async def scenario(hub, ws, sid) -> None:
        await ws.send_json({"type": "say", "text": "my day: pick Rosalind", "ref": "d1"})
        await asyncio.sleep(0.1)
        await ws.send_json({"type": "stop"})
        seen: list[dict] = []
        await next_of(ws, "stopped", seen)
        refused, = [c for c in seen if c["type"] == "card" and c["kind"] == "day"]
        assert "the session ended before it was read" in refused["text"] and refused.get("ref") == "d1"

    day_room(home, monkeypatch, recording([], {"pick Rosalind": 0.8}), scenario)

    async def off_then_end(hub, ws, sid) -> None:
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json({"type": "say", "text": "my day: pick Rosalind", "ref": "o1"})
        await ws.send_json({"type": "say", "text": "My day?", "ref": "o2"})
        await next_of(ws, "event", kind="say", ref="o2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    shutil.rmtree(home / "personal" / "sessions")
    day_room(home, monkeypatch, myday.reader("fake"), off_then_end)
    assert [(o["typed"], o["reason"], o.get("ref")) for o in owed_notices(home)] == [
        ("my day: pick Rosalind", "stopped", "o1"), ("my day", "stopped", "o2")]


def test_my_day_in_a_company_session_is_a_notice_that_carries_its_ref(home, monkeypatch):
    async def scenario(hub, ws, sid) -> None:
        await ws.send_json({"type": "say", "text": "my day: pick Rosalind", "ref": "k1"})
        notice = await next_of(ws, "card", kind="notice")
        assert (notice["text"], notice.get("ref")) == (fhelp.DAY_PERSONAL, "k1")
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol", "ref": "k2"})
        await ws.send_json({"type": "say", "text": "My day?", "ref": "k3"})
        await next_of(ws, "event", kind="say", ref="k3")
        assert hub.live[sid].app_refs != {}
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    day_room(home, monkeypatch, myday.reader("fake"), scenario, realm="company")
    assert [(o["typed"], o["reason"], o.get("ref")) for o in owed_notices(home, "company")] == [
        ("my day: pick Dagny Ferreol", "personal", "k2"), ("my day", "personal", "k3")]


# --- (w13) an app question typed in two lines keeps both refs (review of 05deec8, A3, F3) ---------------------------

def test_an_app_question_typed_in_two_lines_is_answered_with_both_refs(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [HOW])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question.", "ref": "m1", "about": ABOUT})   # waits for it
        await ws.send_json({"type": "say", "text": "How do I log feedback?", "ref": "m2", "about": ABOUT})
        answer = await next_of(ws, "card", seen, kind="help")
        assert (answer["text"], answer.get("ref"), answer.get("refs")) == (HOW_TEXT, "m2", ["m1", "m2"])
        live = hub.live[sid]
        assert live.settled_by_ref["m1"] is live.settled_by_ref["m2"] and live.app_refs == {} and not live.typed_refs
        await ws.send_json({"type": "say", "text": "App question.", "ref": "m1"})   # either line resent: its answer
        assert await next_of(ws, "card", seen, kind="help") == answer
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), compose), scenario)


def test_the_notice_for_an_app_question_typed_in_two_lines_carries_both_refs(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        await ws.send_json({"type": "say", "text": "App question.", "ref": "n1"})
        await ws.send_json({"type": "say", "text": "How do I change the voice?", "ref": "n2"})
        notice = await next_of(ws, "card", kind="notice")
        assert (notice.get("ref"), notice.get("refs")) == ("n2", ["n1", "n2"])
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, None, scenario)          # --listener off: no one to ask


@pytest.mark.parametrize("agent_s, app_s", [(0.5, 0.0), (0.3, 0.8)], ids=["app_first", "agent_first"])
def test_an_app_question_after_his_question_to_the_agent_is_answered_where_he_asked(tmp_path, monkeypatch, agent_s,
                                                                                     app_s):
    """(w13) "How do I end?" typed to the agent, then "App question." alone: the label claims the question, and the
    app's answer carries both refs, so it is filed in the conversation he asked it in; the agent's answer, still on
    its way when the label came, no longer settles it, whichever comes first (the same words: before, the first to
    come took the oldest ref, so the two refs could cross)."""
    compose = Slow([HOW], app_s, model="claude-opus-5-5")

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "How do I end?", "ref": "h1", "about": ABOUT})
        await next_of(ws, "event", seen, kind="say")
        await ws.send_json({"type": "say", "text": "App question.", "ref": "h2"})
        agent, answer = await cards_of(ws, seen, "answer", "help")
        assert (answer["text"], answer.get("ref"), answer.get("refs")) == (HOW_TEXT, "h2", ["h1", "h2"])
        assert "ref" not in agent and "refs" not in agent, agent
        live = hub.live[sid]
        assert live.settled_by_ref["h1"] is live.settled_by_ref["h2"] and not live.typed_refs
        await ws.send_json({"type": "say", "text": "How do I end?", "ref": "h1"})   # sent again: the app's answer
        assert await next_of(ws, "card", seen, kind="help") == answer
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Slow([GOOD], agent_s), compose), scenario)
