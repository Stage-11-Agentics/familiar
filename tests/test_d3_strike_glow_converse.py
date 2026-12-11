"""(d3; the stack's verifier, N3b and N3c) Two copies a strike did not reach. The afterglow: a conversation closed and
waiting to be written loses the struck lines (and the people carded since the span began), one left too short is
dropped, and one being written when a span of it is struck shows nothing and keeps no words. A guest's conversation:
its model context read after the span's first audio is dropped, so the next turn reads the room afresh, and an answer
under way from it shows no card and keeps no words. Every name and line is made up; stub models, no network."""
import asyncio
import datetime as dt
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_d3_strike_races import Paused, until
from test_w5_listener import USAGE, Script
from test_w5_server import next_of
from test_w22_converse import opened, serve, turn

from familiar import afterglow as A
from familiar import converse, server, store
from familiar import listener as fl
from familiar import strike as fstrike
from familiar import words as fwords
from familiar.protocol import now_local

S = A.Settings(quiet=5, min_span=10, min_words=12, settle=0)
SPAN = (20.0, 80.0)
FERRY = "The ferry timetable changed in the spring and every sailing moved an hour later."
LAMP = "My cousin smuggled a brass lamp across the border inside a winter coat."
RIVER = "We walked along the river past the old mill until the streetlights came on."
SEARCH = {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "brass lamp border coat"}}


def now(seconds: float = 0.0) -> dt.datetime:
    return dt.datetime.now().astimezone() + dt.timedelta(seconds=seconds)


def at(seconds: float = 0.0) -> str:
    return now(seconds).isoformat(timespec="milliseconds")


def files(folder: Path) -> bytes:
    return b"".join(p.read_bytes() for p in folder.rglob("*.jsonl"))


def rows(folder: Path, name: str) -> list[dict]:
    path = folder / name
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


# --- the afterglow (N3b) ---------------------------------------------------------------------------------------------

def heard(start: float, end: float, text: str, ago: float = 120.0) -> A.Heard:
    return A.Heard(start, end, text, at(-ago))


def dana(ago: float) -> dict:
    return {"slug": "dana-reyes", "name": "Dana Reyes", "heard": "mentioned", "at": at(-ago), "one_line": "a pilot"}


class Glow:
    """An afterglow writer whose call is under way when `during` runs (a strike that lands while it writes)."""

    def __init__(self, during=lambda: None) -> None:
        self.s, self.backend, self.during, self.asked = S, SimpleNamespace(model="claude-opus-5-5"), during, []

    async def compose(self, conv: A.Conversation, within: float) -> A.Outcome:
        self.asked.append(conv)
        self.during()
        reply = {"glow": "A brass lamp crossed a border in a coat.", "door": "Ask where the lamp is now?",
                 "who": "Dana Reyes"}
        row = {"at": now_local(), "model": "claude-opus-5-5", "trigger": A.TRIGGER, "step": A.TRIGGER, "usd": 0.02,
               "ok": True, "tools": [{"tool": "web_search", "query": "brass lamp border coat"}]}
        return A.Outcome(A.card_fields(conv, reply), row, None, json.dumps(reply))


def a_live(tmp_path: Path, glow: Glow) -> server.Live:
    session = store.Session.create("personal", "gregorovich", "private", "file", home=tmp_path, mode="casual")
    live = server.Live(server.Hub(None, None), session, consented=True)
    live.glow = glow
    return live


def run(live: server.Live, work) -> None:
    async def go() -> None:
        try:
            await work()
        finally:
            for t in live.tasks:
                t.cancel()
    asyncio.run(go())


def test_a_conversation_waiting_loses_the_struck_lines_and_one_left_too_short_is_dropped(tmp_path):
    live = a_live(tmp_path, Glow())
    before = A.Conversation([heard(0.0, 6.0, FERRY), heard(7.0, 14.0, FERRY)], [], "quiet")   # none of it struck
    across = A.Conversation([heard(2.0, 8.0, FERRY), heard(10.0, 16.0, RIVER), heard(30.0, 36.0, LAMP)],
                            [dana(30.0)], "quiet")         # Dana carded since the span began: her card goes
    inside = A.Conversation([heard(15.0, 19.0, FERRY), heard(40.0, 46.0, LAMP), heard(50.0, 56.0, LAMP)],
                            [], "quiet")                   # one line left: under the ceiling's floor
    live.glow_queue = [(before, 0), (across, 0), (inside, 0)]
    live.glow_tracker = A.Tracker(S, people={"dana-reyes": dana(30.0)})
    live.strike_memory(fstrike.Struck(*SPAN), now(-60.0))
    assert [c for c, _ in live.glow_queue][0] is before
    [(_, _), (left, gen)] = live.glow_queue
    assert [h.text for h in left.lines] == [FERRY, RIVER] and left.people == [] and gen == 0
    assert live.glow_tracker.people == {}
    assert "lamp" not in json.dumps([[h.text for h in c.lines] for c, _ in live.glow_queue])


def test_an_afterglow_written_across_a_strike_shows_nothing_and_keeps_no_words(tmp_path):
    conv = A.Conversation([heard(2.0, 8.0, FERRY), heard(10.0, 16.0, RIVER), heard(30.0, 36.0, LAMP)], [], "quiet")
    glow = Glow()
    live = a_live(tmp_path, glow)
    glow.during = lambda: live.strikes.append(SPAN)        # his tap on STRIKE while the model has it
    run(live, lambda: live.afterglow(conv, 5.0, live.glow_gen))
    folder = live.session.path
    assert rows(folder, "cards.jsonl") == [] and rows(folder, "unshown.jsonl") == []
    [request] = rows(folder, "requests.jsonl")
    assert request["usd"] == 0.02 and request["tools"] == [{"tool": "web_search"}]   # its numbers, not its search
    assert b"lamp" not in files(folder) and b"Dana" not in files(folder)
    done = live.listener_last
    assert (done["outcome"], done["held"], done["card_id"]) == ("held", "struck", None)
    assert "query" not in json.dumps(done["calls"]) and round(live.spend, 6) == 0.02


def test_an_afterglow_struck_while_it_waited_is_never_written_and_one_beside_the_span_is(tmp_path):
    glow = Glow()
    live = a_live(tmp_path, glow)
    live.strikes.append(SPAN)
    struck = A.Conversation([heard(10.0, 16.0, RIVER), heard(30.0, 36.0, LAMP)], [], "quiet")
    beside = A.Conversation([heard(90.0, 96.0, FERRY), heard(97.0, 104.0, RIVER)], [], "quiet")

    async def work() -> None:
        await live.afterglow(struck, 5.0, live.glow_gen)
        await live.afterglow(beside, 5.0, live.glow_gen)
    run(live, work)
    assert glow.asked == [beside]                          # the struck one never reached the model
    [card] = rows(live.session.path, "cards.jsonl")
    assert card["kind"] == "afterglow" and card["from"] == beside.from_at
    assert len(rows(live.session.path, "requests.jsonl")) == 1


def test_an_afterglow_struck_while_it_waits_its_turn_sends_its_writer_nothing(tmp_path):
    # (Astra on 9ea22921, item 7) taken from the queue before the strike, then waiting on the lock the strike holds:
    # its lines reach no model after it
    glow = Glow()
    live = a_live(tmp_path, glow)
    conv = A.Conversation([heard(2.0, 8.0, FERRY), heard(10.0, 16.0, RIVER), heard(30.0, 36.0, LAMP)], [], "quiet")
    thinking = live.listener_thinking

    async def waits(trigger, key):
        live.strikes.append(SPAN)                          # his tap while it waits
        return await thinking(trigger, key)
    live.listener_thinking = waits
    run(live, lambda: live.afterglow(conv, 5.0, live.glow_gen))
    assert glow.asked == []
    folder = live.session.path
    assert rows(folder, "cards.jsonl") == [] and rows(folder, "unshown.jsonl") == []
    assert rows(folder, "requests.jsonl") == []
    done = live.listener_last
    assert (done["outcome"], done["held"], done["card_id"], done["calls"]) == ("held", "struck", None, [])


# --- a guest's conversation (N3c) ------------------------------------------------------------------------------------

ANSWER_1 = "A lamp in a coat is a fine smuggler's story; ask what the guards were looking for."
ANSWER_2 = "Ferries change their timetables with the tides of tourism."
ANSWER_3 = "Mills along rivers ground grain for whole valleys."


def the_room(live: server.Live) -> None:
    """What the room heard: the ferry before the span, the lamp inside it, and the phone's words of the lamp, ahead of
    any line of Atlas's."""
    live.history += [{"type": "transcript", "id": "t1", "text": FERRY, "audio_start": 2.0, "audio_end": 8.0,
                      "final": True, "emitted_at": at(-100)},
                     {"type": "transcript", "id": "t2", "text": LAMP, "audio_start": 30.0, "audio_end": 36.0,
                      "final": True, "emitted_at": at(-50)}]
    live.match.add(fwords.PHONE, "w1", 40.0, 44.0, "the lamp stayed in the coat pocket", at=at(-45))


def sent(compose: Script, n: int) -> str:
    return json.dumps(compose.requests[n]["messages"])


def test_a_strike_drops_a_guests_context_read_after_its_span_began_and_the_next_turn_reads_the_room_afresh(
        tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [ANSWER_1, ANSWER_2, ANSWER_3])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        the_room(live)
        await turn(ws, seen, "What was that story about?", "g1")
        live.strike_memory(fstrike.Struck(*SPAN, lines=["t2"], words=["w1"]), now(5.0))   # began after it was read
        second = await turn(ws, seen, "And the ferry?", "g2")
        live.strike_memory(fstrike.Struck(*SPAN, lines=["t2"], words=["w1"]), now(-60.0))   # began before it
        third = await turn(ws, seen, "What about the mill?", "g3")
        await ws.send_json({"type": "stop"})
        await asyncio.sleep(0.2)
        assert (second["text"], third["text"]) == (ANSWER_2, ANSWER_3)

    serve(tmp_path, monkeypatch, compose, scenario)
    assert "brass lamp" in sent(compose, 0) and "lamp stayed" in sent(compose, 0)   # sent before: beyond reach
    assert [m["role"] for m in compose.requests[1]["messages"]] == ["user", "assistant", "user"]   # left alone
    third = compose.requests[2]["messages"]
    assert [m["role"] for m in third] == ["user"] and converse.FRAME in json.dumps(third)   # read afresh
    assert "lamp" not in json.dumps(third) and FERRY in json.dumps(third)
    assert "What about the mill?" in json.dumps(third) and ANSWER_1 not in json.dumps(third)


def test_an_answer_under_way_at_a_strike_shows_no_card_and_keeps_no_words(tmp_path, monkeypatch):
    first = fl.Answer(True, text=ANSWER_1, content=[SEARCH, {"type": "text", "text": ANSWER_1}], usage=dict(USAGE))
    compose = Paused("claude-opus-5-5", [first, ANSWER_2])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        the_room(live)
        await ws.send_json({"type": "say", "text": "What was that story about?", "ref": "g1", "converse": "v1"})
        await until(compose.asked)
        live.strike_memory(fstrike.Struck(*SPAN, lines=["t2"], words=["w1"]), now(-60.0))   # his tap meanwhile
        compose.go.set()
        notice = await next_of(ws, "card", seen, converse="v1", ref="g1")
        second = await turn(ws, seen, "And the ferry?", "g2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert notice["kind"] == "notice" and "that stretch was struck" in notice["text"]
        assert second["text"] == ANSWER_2
        assert [m["text"] for m in seen if m.get("type") == "card" and m.get("kind") == "answer"] == [ANSWER_2]

    serve(tmp_path, monkeypatch, compose, scenario)
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    kept = rows(folder, converse.FILE)
    assert ANSWER_1 not in json.dumps(kept)
    assert [(r["what"], r.get("reason")) for r in kept if r["what"] in ("answer", "unshown", "unanswered")] == [
        ("unanswered", "struck"), ("answer", None)]
    asked = [r for r in rows(folder, "requests.jsonl") if r["trigger"] == "converse"]
    assert asked[0]["card_id"] is None and asked[0]["tools"] == [{"tool": "web_search"}]   # its numbers stay
    assert asked[0]["input_tokens"] == USAGE["input_tokens"]
    second = compose.requests[1]["messages"]
    assert [m["role"] for m in second] == ["user"] and "lamp" not in json.dumps(second)


# --- a guest's conversation begun before the span (Astra on 9ea22921, item 4) ----------------------------------------

ASK_BEFORE = "What is this conference about?"
ASK_INSIDE = "My cousin hid a brass lamp in his winter coat at the border."
ASK_AFTER = "Where does the ferry leave from?"
ASK_NEXT = "And how long is the crossing?"
REPLY_1 = "It gathers people who study how tools and people change each other."
REPLY_2 = "A winter coat makes a poor hiding place for anything brass."
REPLY_3 = "The ferry leaves from the north pier."
REPLY_4 = "About forty minutes on a calm day."


class Second(Script):
    """A backend whose second call stays with the model until the test lets it go."""

    def __init__(self, model: str, replies: list) -> None:
        super().__init__(model, replies)
        self.asked, self.go = threading.Event(), threading.Event()

    def call(self, request: dict) -> fl.Answer:
        if self.requests and not self.asked.is_set():
            self.asked.set()
            self.go.wait(5)
        return super().call(request)


async def a_moment() -> dt.datetime:
    """Now, with the server's millisecond times on either side of it."""
    await asyncio.sleep(0.01)
    t = now()
    await asyncio.sleep(0.01)
    return t


def text_of(m: dict) -> str:
    """A message's text, its blocks joined (the last user turn is sent as a cached block)."""
    c = m["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c if isinstance(b, dict))


async def say(ws, seen: list, text: str, ref: str) -> None:
    """A guest's turn, taken (its receipt), its answer not waited for."""
    await ws.send_json({"type": "say", "text": text, "ref": ref, "converse": "v1"})
    await next_of(ws, "converse", seen, id="v1", ref=ref)


def test_a_conversation_begun_before_a_span_keeps_none_of_it_and_keeps_the_turns_before_and_after_it(
        tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [REPLY_1, REPLY_2, REPLY_3, REPLY_4])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        await turn(ws, seen, ASK_BEFORE, "g1")             # before the span: kept, with its answer
        since = await a_moment()
        await turn(ws, seen, ASK_INSIDE, "g2")             # within it
        upto = await a_moment()
        await turn(ws, seen, ASK_AFTER, "g3")              # after it, while the offer waited for his tap
        live.strike_memory(fstrike.Struck(*SPAN), since, upto)
        last = await turn(ws, seen, ASK_NEXT, "g4")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert last["text"] == REPLY_4

    serve(tmp_path, monkeypatch, compose, scenario)
    fourth = compose.requests[3]["messages"]
    assert [m["role"] for m in fourth] == ["user", "assistant", "user"]
    assert ASK_BEFORE in json.dumps(fourth[0]) and REPLY_1 in json.dumps(fourth[1])
    assert text_of(fourth[2]) == converse.said([ASK_AFTER, ASK_NEXT])   # his guest's words after the span stay
    assert "lamp" not in json.dumps(fourth) and REPLY_2 not in json.dumps(fourth)
    assert REPLY_3 not in json.dumps(fourth)               # an answer written since the span began may retell it


def test_a_guests_turn_queued_within_a_span_is_never_asked_and_one_after_it_is(tmp_path, monkeypatch):
    compose = Paused("claude-opus-5-5", [REPLY_1, REPLY_3])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        await say(ws, seen, ASK_BEFORE, "g1")
        await until(compose.asked)                         # its request under way, begun before the span
        since = await a_moment()
        await say(ws, seen, ASK_INSIDE, "g2")              # queued behind it, within the span
        upto = await a_moment()
        await say(ws, seen, ASK_AFTER, "g3")               # queued, after the span
        live.strike_memory(fstrike.Struck(*SPAN), since, upto)
        notice = await next_of(ws, "card", seen, converse="v1", ref="g2")
        compose.go.set()
        first = await next_of(ws, "card", seen, converse="v1", ref="g1")
        third = await next_of(ws, "card", seen, converse="v1", ref="g3")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert notice["kind"] == "notice" and "that stretch was struck" in notice["text"]
        assert (first["text"], third["text"]) == (REPLY_1, REPLY_3) and third.get("refs") is None

    serve(tmp_path, monkeypatch, compose, scenario)
    assert len(compose.requests) == 2 and "lamp" not in json.dumps(compose.requests)
    assert text_of(compose.requests[1]["messages"][-1]) == converse.said([ASK_AFTER])
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    assert [(r.get("refs"), r.get("reason")) for r in rows(folder, converse.FILE) if r["what"] == "unanswered"] == [
        (["g2"], "struck")]


def test_an_answer_under_way_to_a_turn_within_a_span_is_struck_though_its_conversation_began_before(
        tmp_path, monkeypatch):
    compose = Second("claude-opus-5-5", [REPLY_1, REPLY_2, REPLY_3])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        await turn(ws, seen, ASK_BEFORE, "g1")
        since = await a_moment()
        await say(ws, seen, ASK_INSIDE, "g2")
        await until(compose.asked)                         # its answer being written
        live.strike_memory(fstrike.Struck(*SPAN), since, await a_moment())   # his tap meanwhile
        compose.go.set()
        notice = await next_of(ws, "card", seen, converse="v1", ref="g2")
        third = await turn(ws, seen, ASK_AFTER, "g3")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert notice["kind"] == "notice" and "that stretch was struck" in notice["text"]
        assert third["text"] == REPLY_3
        assert [m["text"] for m in seen if m.get("type") == "card" and m.get("kind") == "answer"] == [REPLY_1, REPLY_3]

    serve(tmp_path, monkeypatch, compose, scenario)
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    assert REPLY_2 not in json.dumps(rows(folder, converse.FILE))
    third = compose.requests[2]["messages"]
    assert [m["role"] for m in third] == ["user", "assistant", "user"]
    assert text_of(third[2]) == converse.said([ASK_AFTER])
    assert "lamp" not in json.dumps(third) and REPLY_2 not in json.dumps(third)


# --- an answer whose card a strike took as it waited to go out (Astra on 1a756d96, item 3) ---------------------------

ASK_LAMP = "Where would someone hide a brass lamp at a border crossing?"


async def written(folder: Path, kind: str) -> dict:
    """The first card of `kind` in cards.jsonl, once it is there."""
    for _ in range(500):
        got = next((r for r in rows(folder, store.CARDS) if r.get("kind") == kind), None)
        if got is not None:
            return got
        await asyncio.sleep(0.01)
    raise AssertionError("never written")


@pytest.mark.parametrize("began", ["before", "after"])
def test_an_answer_whose_card_a_strike_took_as_it_waited_to_go_out_keeps_no_words(tmp_path, monkeypatch, began):
    # its strike check passed and its card went into cards.jsonl; then it waited for the publishing lock behind his
    # tap's strike, which took the card from the file and from every client. Nothing of it is written after: no
    # converse.jsonl row with its words, no web search, no memory; his guest is told. The span began before the request
    # (it read the span), or after it began (its card came within the span: every card since then goes)
    first = fl.Answer(True, text=ANSWER_1, content=[SEARCH, {"type": "text", "text": ANSWER_1}], usage=dict(USAGE))
    compose = Paused("claude-opus-5-5", [first, REPLY_3])

    async def scenario(hub, client):
        seen: list = []
        ws, sid = await opened(client, seen)
        live = hub.live[sid]
        await say(ws, seen, ASK_LAMP, "g1")
        await until(compose.asked)
        start = 0.0
        if began == "after":                               # the span's first audio came after the request began
            start, t = 10.0, (await a_moment()).timestamp()
            live.arrivals.extend([(t - 1.0, 160000), (t, 163200)])
            await asyncio.sleep(0.01)
        async with live.lock:                              # held a moment (a status going out): the strike waits first
            strike = asyncio.ensure_future(live.strike(fstrike.Ask(60.0, "typed"), start, 55.0))
            await asyncio.sleep(0)
            compose.go.set()
            card = await written(live.session.path, "answer")   # its card, waiting behind the strike
        await strike
        third = await turn(ws, seen, ASK_AFTER, "g2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        event = next(m for m in seen if m.get("type") == "event" and m.get("kind") == fstrike.EVENT)
        assert card["id"] in event["cards"] and third["text"] == REPLY_3
        assert card["id"] not in [m.get("id") for m in seen]   # withheld
        g1 = [m for m in seen if m.get("type") == "card" and m.get("ref") == "g1"]
        assert [(m["kind"], "that stretch was struck" in m["text"]) for m in g1] == [("notice", True)]

    serve(tmp_path, monkeypatch, compose, scenario)
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    assert ANSWER_1 not in json.dumps(rows(folder, converse.FILE)) + json.dumps(rows(folder, store.CARDS))
    assert [(r["what"], r.get("reason")) for r in rows(folder, converse.FILE) if r["what"] in (
        "answer", "unshown", "unanswered")] == [("unanswered", "struck"), ("answer", None)]
    asked = [r for r in rows(folder, "requests.jsonl") if r["trigger"] == "converse"]
    assert asked[0]["card_id"] is None and asked[0]["tools"] == [{"tool": "web_search"}]   # its numbers stay
    assert asked[0]["input_tokens"] == USAGE["input_tokens"]
    second = compose.requests[1]["messages"]
    assert ANSWER_1 not in json.dumps(second) and "brass lamp border" not in json.dumps(second)
