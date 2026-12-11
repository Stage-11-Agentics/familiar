"""W22 C1, conversation mode (Atin, Sat Dec 5, 1:02 AM: "guests read the answer", "the full instance"): a guest talks
with the session's agent through his phone. Each turn is answered at once on the agent's own canon, verbatim, with one
frame line in the user turn; while it is open the room's cards are held, and every way it closes lets them go."""
import asyncio
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, COMPOSE, DECIDE, Script
from test_w5_server import START, next_of, rows

from familiar import converse, engines, server
from familiar import listener as fl
from hearth import canon as hcanon

ROOM = "You are at the Harbor Conference."
ANSWER_1 = "It is a gathering about how people and their tools change each other."
ANSWER_2 = "I am GregorOvich, an AI who listens beside Atin."


# --- the words -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Thanks, bye!", "Okay, goodbye.", "Nice talking with you.", "See you later",
                                  "Take care, GregorOvich.", "bye bye"])
def test_a_short_leave_taking_is_a_goodbye(text):
    assert converse.is_goodbye(text)


@pytest.mark.parametrize("text", ["What does goodbye mean to an AI?", "Tell me about the bye-laws of the club.",
                                  "I said goodbye to my old job last year and started a lab that studies soil "
                                  "microbes and how they talk", "Hello there", ""])
def test_a_question_or_a_long_turn_is_not_a_goodbye(text):
    assert not converse.is_goodbye(text)


def test_a_reply_is_read_as_the_guest_reads_it():
    assert converse.read_reply("  Hello   there.\n\nSecond  para.  ") == ("Hello there.\n\nSecond para.", None)
    assert converse.read_reply('{"kind": "answer", "text": "From JSON."}') == ("From JSON.", None)
    assert converse.read_reply("NOTHING") == (None, "nothing")
    assert converse.read_reply("   ") == (None, "empty")


def test_a_long_answer_keeps_its_whole_sentences_and_paragraphs():
    para = " ".join(["Word"] * 9 + ["end."])                     # ten words, one sentence
    body = "\n\n".join([para] * 40)                                # 400 words in 40 paragraphs
    out, _ = converse.read_reply(body)
    assert len(out.split()) == converse.ANSWER_WORDS and out.endswith("end.") and out.count("\n\n") == 29
    flat = " ".join(["word"] * 400)                                # no sentence end: cut, with an ellipsis
    out, _ = converse.read_reply(flat)
    assert len(out.split()) == converse.ANSWER_WORDS and out.endswith("…")


def test_the_first_turn_carries_the_frame_the_context_and_the_words():
    blocks = converse.first_turn(ROOM, "THE PROGRAMME", "His day now.\n\n", [(61.0, "Welcome, everyone.")],
                                 ["Who are you?"])
    head, rest = blocks[0]["text"], blocks[1]["text"]
    assert head.startswith(converse.FRAME) and ROOM in head and "THE PROGRAMME" in head
    assert "cache_control" in blocks[0] and "cache_control" not in blocks[1]
    assert rest.startswith("His day now.") and "[01:01] Welcome, everyone." in rest
    assert rest.endswith("<guest_says>Who are you?</guest_says>")
    assert "Atin's phone" in converse.FRAME and "Atin is present" in converse.FRAME


def test_the_switch_and_the_model(monkeypatch):
    monkeypatch.delenv("FAMILIAR_CONVERSE", raising=False)
    assert not converse.on()
    monkeypatch.setenv("FAMILIAR_CONVERSE", "on")
    assert converse.on()
    monkeypatch.delenv("FAMILIAR_CONVERSE_MODEL", raising=False)
    assert converse.model() == "claude-opus-5-5"


# --- the server ------------------------------------------------------------------------------------------------------

class Slow(Script):
    def __init__(self, model: str, replies: list, delay: float):
        super().__init__(model, replies)
        self.delay = delay

    def call(self, request: dict) -> fl.Answer:
        time.sleep(self.delay)
        return super().call(request)


def serve(tmp_path, monkeypatch, compose, scenario, *, switch: str = "on"):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_CONVERSE", switch)
    monkeypatch.delenv("FAMILIAR_CONVERSE_MODEL", raising=False)
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)
    decide = Script("claude-haiku-5-5", [])

    def factory(info):
        return fl.SessionListener(fl.Engine(
            canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
            config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE, compose_for="proposals",
            room_text=ROOM))

    async def go():
        hub = server.Hub(None, factory)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(hub, client)
    asyncio.run(go())


async def opened(client, seen: list, cid: str = "v1"):
    ws = await client.ws_connect("/ws")
    await ws.send_json(START)
    sid = (await next_of(ws, "started", seen))["session_id"]
    await ws.send_json({"type": "converse", "id": cid, "on": True, "agent": "gregorovich",
                        "at": "2026-12-05T10:30:00.000-08:00"})
    state = await next_of(ws, "converse", seen, id=cid)
    assert state == {"type": "converse", "id": cid, "state": "open", "agent": "gregorovich"}
    return ws, sid


async def turn(ws, seen: list, text: str, ref: str, cid: str = "v1") -> dict:
    await ws.send_json({"type": "say", "text": text, "ref": ref, "converse": cid, "heard": True})
    await next_of(ws, "converse", seen, id=cid, ref=ref)          # its receipt
    return await next_of(ws, "card", seen, converse=cid, ref=ref)


async def room_card(hub, sid: str, text: str) -> None:
    """A card of the room's listener (a pause's), as one ends."""
    await hub.live[sid].apply_reply(engines.Reply(
        {"trigger": "pause", "model": "claude-haiku-5-5", "usd": 0.0, "step": "decide"},
        {"kind": "comment", "text": text}))


def room_cards(seen: list) -> list[str]:
    return [m["text"] for m in seen if m.get("type") == "card" and "converse" not in m]


def test_two_turns_give_two_answers_on_the_agents_canon_verbatim(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [ANSWER_1, ANSWER_2])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        first = await turn(ws, seen, "What is this conference about?", "g1")
        second = await turn(ws, seen, "And who are you?", "g2")
        assert (first["kind"], first["text"], first["who"], first["agent"], first["converse"]) == (
            "answer", ANSWER_1, "gregorovich", "gregorovich", "v1")
        assert (second["text"], second["ref"]) == (ANSWER_2, "g2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario)
    one, two = compose.requests
    for r in (one, two):                                           # the full instance: the canon, verbatim, alone
        assert [b["text"] for b in r["system"]] == [CANON] and r["model"] == "claude-opus-5-5"
    first_user = one["messages"][0]["content"]
    assert first_user[0]["text"].startswith(converse.FRAME) and ROOM in first_user[0]["text"]
    assert first_user[-1]["text"].endswith("<guest_says>What is this conference about?</guest_says>")
    assert [m["role"] for m in two["messages"]] == ["user", "assistant", "user"]   # the conversation so far
    assert two["messages"][1]["content"][-1]["text"] == ANSWER_1
    assert two["messages"][2]["content"][-1]["text"] == "<guest_says>And who are you?</guest_says>"
    assert sum(converse.FRAME in str(m["content"]) for m in two["messages"]) == 1   # the frame line once
    kept = rows(tmp_path, converse.FILE)
    assert [r["what"] for r in kept] == ["open", "turn", "answer", "turn", "answer", "close"]
    assert kept[1]["who"] == "guest" and kept[1]["heard"] is True and kept[2]["who"] == "gregorovich"
    asked = [r for r in rows(tmp_path, "requests.jsonl") if r["trigger"] == "converse"]
    assert len(asked) == 2 and all(r["card_id"] and r["converse"] == "v1" for r in asked)
    assert not [r for r in rows(tmp_path, "events.jsonl") if r.get("kind") == "say"]   # never his typed line


def test_the_room_holds_its_cards_while_it_is_open_and_shows_them_after(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [ANSWER_1])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        await room_card(hub, sid, "A card of the room while the guest talks.")
        await turn(ws, seen, "What is this conference about?", "g1")
        await ws.send_json({"type": "converse", "id": "v1", "on": False})
        await next_of(ws, "converse", seen, id="v1", state="closed", reason="end")
        await room_card(hub, sid, "A card of the room after.")
        await next_of(ws, "card", seen, text="A card of the room after.")
        assert room_cards(seen) == ["A card of the room after."]
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario)
    held = [r for r in rows(tmp_path, "unshown.jsonl") if r.get("reason") == "converse"]
    assert [r["text"] for r in held] == ["A card of the room while the guest talks."]


async def close_by(how: str, hub, ws, sid: str, seen: list) -> None:
    if how == "end":
        await ws.send_json({"type": "converse", "id": "v1", "on": False})
    elif how == "goodbye":
        await turn(ws, seen, "Thanks, bye!", "g9")
    elif how == "off_record":
        await ws.send_json({"type": "ai_out"})
    elif how == "replaced":
        await ws.send_json({"type": "converse", "id": "v2", "on": True})
    elif how == "stopped":
        await ws.send_json({"type": "stop"})
    # idle: nothing at all


@pytest.mark.parametrize("how", ["end", "goodbye", "idle", "off_record", "stopped", "replaced"])
def test_every_close_lets_the_rooms_cards_go(tmp_path, monkeypatch, how):
    monkeypatch.setattr(converse, "IDLE_S", 0.4)
    compose = Script("claude-opus-5-5", ["Goodbye, and thank you."])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        assert hub.live[sid].converse.holds()
        await close_by(how, hub, ws, sid, seen)
        closed = await next_of(ws, "converse", seen, id="v1", state="closed")
        assert closed["reason"] == how
        live = hub.live.get(sid)
        if how == "stopped":
            await next_of(ws, "stopped", seen)
            assert not live.converse.holds()
            return
        if how == "replaced":                                     # the new one holds; its own END lets them go
            assert live.converse.holds() and live.converse.id == "v2"
            await ws.send_json({"type": "converse", "id": "v2", "on": False})
            await next_of(ws, "converse", seen, id="v2", state="closed", reason="end")
        if how == "off_record":
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "status", seen, ai_out=False)
        assert not live.converse.holds()
        await room_card(hub, sid, "The room again.")
        await next_of(ws, "card", seen, text="The room again.")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario)
    closes = [r for r in rows(tmp_path, converse.FILE) if r["what"] == "close" and r["converse"] == "v1"]
    assert [r["reason"] for r in closes] == [how]


def test_an_answer_that_comes_after_end_is_kept_but_never_shown(tmp_path, monkeypatch):
    compose = Slow("claude-opus-5-5", [ANSWER_1], 0.4)

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        await ws.send_json({"type": "say", "text": "What is this?", "ref": "g1", "converse": "v1"})
        await next_of(ws, "converse", seen, id="v1", ref="g1")
        await ws.send_json({"type": "converse", "id": "v1", "on": False})
        await next_of(ws, "converse", seen, id="v1", state="closed", reason="end")
        await asyncio.sleep(0.8)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert not [m for m in seen if m.get("type") == "card"]

    serve(tmp_path, monkeypatch, compose, scenario)
    unshown = [r for r in rows(tmp_path, converse.FILE) if r["what"] == "unshown"]
    assert [(r["reason"], r["text"], r["refs"]) for r in unshown] == [("end", ANSWER_1, ["g1"])]


def test_a_turn_resent_is_answered_once_and_a_closed_ones_is_refused(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [ANSWER_1])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        first = await turn(ws, seen, "What is this conference about?", "g1")
        await ws.send_json({"type": "say", "text": "What is this conference about?", "ref": "g1", "converse": "v1"})
        again = await next_of(ws, "card", seen, ref="g1")
        assert again == first
        await ws.send_json({"type": "say", "text": "Hello?", "ref": "g2", "converse": "v7"})
        assert (await next_of(ws, "converse", seen, id="v7"))["reason"] == "unknown"
        assert (await next_of(ws, "error", seen, ref="g2"))["code"] == "converse_closed"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario)
    assert len(compose.requests) == 1


def test_switched_off_a_conversation_never_opens(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [])

    async def scenario(hub, client):
        seen: list = []
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started", seen))["session_id"]
        await ws.send_json({"type": "converse", "id": "v1", "on": True})
        assert await next_of(ws, "converse", seen, id="v1") == {"type": "converse", "id": "v1", "state": "closed",
                                                                 "reason": "off"}
        assert not hub.live[sid].converse.holds()
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario, switch="off")


def test_a_failed_call_is_a_notice_on_the_guests_screen(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [fl.Answer(False, reason="error", status=500)])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        notice = await turn(ws, seen, "What is this?", "g1")
        assert notice["kind"] == "notice" and notice["converse"] == "v1" and "say it again" in notice["text"]
        assert hub.live[sid].converse.holds()                     # still open: the guest may ask again
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)

    serve(tmp_path, monkeypatch, compose, scenario)


def test_a_wake_word_heard_while_it_is_open_asks_nothing(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        await hub.live[sid].emit_line({"text": "Hey Grigorovich, what is next on the programme?",
                                       "audio_start": 1.0, "audio_end": 4.0, "final": True})
        await asyncio.sleep(0.3)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert not [m for m in seen if m.get("type") == "listener" and m.get("trigger") == "direct"]

    serve(tmp_path, monkeypatch, compose, scenario)
    assert compose.requests == []
