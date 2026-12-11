"""S0 (Atin, Sat Dec 5: "remove speaking aloud"): the server sends no `speak` and no `proposal`. A line the listener
offers to say is an ordinary card he reads (`comment`, or `answer` to a line he typed), with `would_say`, in every mode.
Every conversation here is synthetic, and no test calls a model."""
import asyncio

import pytest
from test_w5_server import START, barrier, next_of, rows
from test_w16_wake import serve
from test_w20_mixer import Held, mixer

from familiar import engines

LINE = "Ask her what the garden taught her."


@pytest.fixture(autouse=True)
def _no_say_aloud(monkeypatch):
    monkeypatch.delenv("FAMILIAR_SAY_CARDS", raising=False)   # the deploy's default is off


def offered(tmp_path, monkeypatch, start: dict, steps, *, prefs: dict | None = None, out: bool = False):
    """A session in which the listener returns each of `steps` (a `Reply` per request); returns every message seen
    and the session's events."""
    mixer(monkeypatch)
    made: list[Held] = []

    def factory(info):
        made.append(Held())
        return made[-1]

    seen: list = []

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(start)
        await next_of(ws, "started", seen)
        if prefs:
            await ws.send_json({"type": "prefs", **prefs})
        if out:
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", seen, kind="ai_out")
        for n, step in enumerate(steps, start=1):
            made[0].items = [engines.Started(n, getattr(step, "trigger", "pause")), step(n)]
            if out:                                           # a request ends unseen while he is off the record
                await asyncio.sleep(0.5)
            else:
                await next_of(ws, "listener", seen, state="done")
        await barrier(ws, seen)
        for card in [m for m in seen if m["type"] == "card"]:   # a keep on a card (the old SAY IT) speaks nothing
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "keep"})
            await next_of(ws, "event", seen, kind="react", target_id=card["id"])
        await barrier(ws, seen)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, factory, scenario)
    return seen, rows(tmp_path, "events.jsonl")


def say(n: int) -> engines.Reply:
    return engines.Reply(None, proposal={"text": LINE}, key=n)


def never_spoken(seen, events) -> None:
    assert not [m for m in seen if m["type"] in ("proposal", "speak")]
    assert not [e for e in events if e["kind"] in ("speak", "proposal", "proposal_closed")]


@pytest.mark.parametrize("start,prefs", [
    ({**START, "mode": "casual"}, None),                               # conversation mode, spoken lines `ask`
    ({**START, "mode": "casual"}, {"spoken": "never"}),                # conversation mode, `never`
    ({**START, "mode": "talk"}, None),                                 # talk mode
    ({**START, "mode": "talk"}, {"spoken": "never"}),
], ids=["casual-ask", "casual-never", "talk-ask", "talk-never"])
def test_a_line_to_say_is_one_card_with_its_text_in_every_mode(tmp_path, monkeypatch, start, prefs):
    seen, events = offered(tmp_path, monkeypatch, start, [say], prefs=prefs)
    cards = [m for m in seen if m["type"] == "card"]
    assert [(c["kind"], c["text"], c.get("would_say")) for c in cards] == [("comment", LINE, True)]
    never_spoken(seen, events)
    done = [m for m in seen if m["type"] == "listener" and m.get("state") == "done"]
    assert done[0]["outcome"] == "card" and done[0]["card_id"] == cards[0]["id"] and done[0]["proposal_id"] is None


def test_a_line_he_typed_to_is_answered_with_an_answer_card(tmp_path, monkeypatch):
    def typed(n):
        return engines.Reply(None, proposal={"text": LINE}, key=n, typed=("what should I say to her?",))
    typed.trigger = "say"

    seen, events = offered(tmp_path, monkeypatch, {**START, "mode": "casual"}, [typed])
    cards = [m for m in seen if m["type"] == "card"]
    assert [(c["kind"], c["text"], c.get("would_say")) for c in cards] == [("answer", LINE, True)]
    never_spoken(seen, events)


def test_two_lines_keep_the_listeners_spacing_and_each_is_a_card(tmp_path, monkeypatch):
    seen, events = offered(tmp_path, monkeypatch, {**START, "mode": "talk"}, [say, say])
    assert [c["text"] for c in seen if c["type"] == "card"] == [LINE, LINE]
    never_spoken(seen, events)


def test_off_the_record_a_line_to_say_shows_nothing(tmp_path, monkeypatch):
    seen, events = offered(tmp_path, monkeypatch, {**START, "mode": "casual"}, [say], out=True)
    assert not [m for m in seen if m["type"] == "card"]
    never_spoken(seen, events)
    assert not [r for r in rows(tmp_path, "requests.jsonl") if r.get("card_id") or r.get("proposal_id")]


def test_say_aloud_is_refused_and_speaks_nothing_with_the_switch_off(tmp_path, monkeypatch):
    mixer(monkeypatch)
    made: list[Held] = []

    def factory(info):
        made.append(Held())
        return made[-1]

    seen: list = []

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "mode": "casual"})
        started = await next_of(ws, "started", seen)
        assert started["session_id"]
        made[0].items = [engines.Started(1, "pause"),
                         engines.Reply(None, card={"kind": "comment", "text": LINE}, key=1)]
        card = await next_of(ws, "card", seen)
        status = await next_of(ws, "status", seen)
        assert status.get("say_cards") is False and status["speaker"] is False
        await ws.send_json({"type": "say_aloud", "id": card["id"], "ref": "a1"})
        refused = await next_of(ws, "say_aloud", seen)
        assert refused["error"] == "off" and refused["ref"] == "a1"
        await barrier(ws, seen)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, factory, scenario)
    assert not [m for m in seen if m["type"] == "speak"]
    assert not [e for e in rows(tmp_path, "events.jsonl") if e["kind"] == "speak"]
