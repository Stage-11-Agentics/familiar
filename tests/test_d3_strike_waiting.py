"""(d3; Astra on 1a756d96, item 2) What waits for a request when a span is struck. A line he typed in the span that
waits behind a request under way, or off the record, is asked nowhere after his tap, and a line typed after the span
is; so with an app or a direct question of it, a reaction to a card it took, what the stop would owe a notice, a
notice owed at his return, and what his words to the app left waiting off the record. Which typed lines are the
span's is the strike's own rule (`strike._Rules.typed_inside`): their `say` events' ids, as its plan took them. Every
line here is made up; stub models, no network."""
import asyncio
import json

from test_d3_strike_inflight import a_live, run
from test_d3_strike_races import Paused
from test_w5_listener import Script, engine
from test_w5_server import START, barrier, next_of
from test_w13_chatham import Held
from test_w16_wake import serve

from familiar import help as fhelp
from familiar import listener as fl
from familiar import server, store, wake
from familiar import strike as fstrike
from familiar.engines import Typed

RATE = 16000
SPAN = (20.0, 60.0)
FIRST = "Which ferry did we say we would take?"                    # typed at 5 s: before the span
SECRET = "Could my cousin have hidden the brass lamp under the floorboards?"   # at 30 s: in it
LATER = "When does the last ferry leave tonight?"                  # at 70 s: after it, while the offer waited
ANSWER_FIRST = json.dumps({"kind": "answer", "text": "The early one, by the old customs house."})
ANSWER_LATER = json.dumps({"kind": "answer", "text": "At eleven, from the north pier."})
ASK = fstrike.typed("delete that")


async def soon(check, within: float = 5.0) -> None:
    for _ in range(int(within / 0.01)):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("never came")


async def card_for(ws, seen: list, ref: str) -> dict:
    """The card that settles the typed line `ref` (alone, or with others)."""
    while True:
        msg = await next_of(ws, "card", seen)
        if msg.get("ref") == ref or ref in (msg.get("refs") or []):
            return msg


async def typed(ws, text: str, ref: str, at_s: float) -> None:
    await ws.send_json({"type": "say", "text": text, "ref": ref, "sample": int(at_s * RATE)})


def asked(backend) -> str:
    return json.dumps(backend.requests)


def test_a_line_typed_in_the_span_behind_a_request_under_way_is_never_asked_and_one_typed_after_it_is(
        tmp_path, monkeypatch):
    decide = Paused("claude-haiku-5-5", [ANSWER_FIRST, ANSWER_LATER])
    made: list[fl.Engine] = []

    def factory(info):
        made.append(engine(decide))
        return fl.SessionListener(made[-1])

    async def scenario(hub, client):
        seen: list = []
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        live = hub.live[(await next_of(ws, "started", seen))["session_id"]]
        await typed(ws, FIRST, "q0", 5.0)
        await soon(decide.asked.is_set)                                   # its request is with the model
        await typed(ws, SECRET, "q1", 30.0)                               # both wait for the next request
        await typed(ws, LATER, "q2", 70.0)
        await barrier(ws, seen)
        await soon(lambda: len(made[0].says) == 2)
        live.next_sample = 100 * RATE
        await live.strike(ASK, *SPAN)                                     # his tap
        decide.go.set()
        answer = await card_for(ws, seen, "q2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert answer.get("ref") == "q2" and answer.get("refs") is None   # it settles his later line alone

    serve(tmp_path, monkeypatch, factory, scenario)
    assert LATER in asked(decide) and "brass lamp" not in asked(decide)


def test_what_waits_off_the_record_of_a_struck_span_is_never_asked_and_what_came_after_it_is(tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", [ANSWER_FIRST, ANSWER_LATER])

    def factory(info):
        return fl.SessionListener(engine(decide))

    async def scenario(hub, client):
        seen: list = []
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        live = hub.live[(await next_of(ws, "started", seen))["session_id"]]
        await typed(ws, FIRST, "q0", 5.0)
        first = await card_for(ws, seen, "q0")                            # shown since the span began: it goes too
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", seen, kind="ai_out")
        await ws.send_json({"type": "react", "id": first["id"], "verdict": "keep"})   # held: it quotes the card
        await typed(ws, SECRET, "q1", 30.0)
        await typed(ws, LATER, "q2", 70.0)
        await barrier(ws, seen)
        await soon(lambda: [k for k, _ in live.held] == ["react", "said", "said"])
        live.next_sample = 100 * RATE
        await live.strike(ASK, *SPAN)
        await soon(lambda: [k for k, _ in live.held] == ["said"])
        await ws.send_json({"type": "ai_in"})
        answer = await card_for(ws, seen, "q2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert answer.get("ref") == "q2"

    serve(tmp_path, monkeypatch, factory, scenario)
    after = json.dumps(decide.requests[1:])
    assert LATER in after and "brass lamp" not in asked(decide) and "customs house" not in after


class Listening:
    """The room's listener, as the worker tells it of a strike."""

    def __init__(self) -> None:
        self.struck: list = []

    def strike(self, start: float, end: float, ids=()) -> None:
        self.struck.append((start, end, set(ids)))


def test_the_worker_takes_the_spans_typed_lines_questions_and_reactions_from_all_it_holds_and_the_stop_owes(tmp_path):
    inside, after = Typed(SECRET, None, "e3"), Typed(LATER, None, "e9")
    app_asked, app_later = fhelp.Ask("where is the lamp now?", "app question", True, ids=("e4",)), \
        fhelp.Ask("how do I end?", "app question", True, ids=("e8",))
    direct, direct_later = wake.Direct("phosphor", "who hid it?", "Phosphor, who hid it?", ids=("t2",)), \
        wake.Direct("phosphor", "when is lunch?", "Phosphor, when is lunch?", ids=("t7",))
    quoted = ("react", ("c1", "keep", "phone", {"kind": "comment", "text": "Ask where the lamp went."}))
    earlier = ("react", ("c0", "keep", "phone", {"kind": "comment", "text": "Ask about the ferry."}))
    gone = frozenset({"e3", "e4", "t2", "c1"})

    async def work() -> tuple:
        live, room = a_live(tmp_path), Listening()
        live.listener = room
        live.held = [("said", inside), ("said", after), ("help", app_asked), ("help", app_later),
                     (server.DIRECT, direct), (server.DIRECT, direct_later), quoted, earlier]
        live.lis_q.put_nowait(("strike", (*SPAN, gone)))
        live.lis_q.put_nowait(None)
        await live.listener_worker()
        held = list(live.held)
        live.stopping = True                              # the stop has begun: what it owes a notice
        live.unsaid, live.unasked, live.undirected = [inside, after], [app_asked, app_later], [direct, direct_later]
        live.lis_q.put_nowait(("strike", (*SPAN, gone)))
        live.lis_q.put_nowait(None)
        await live.listener_worker()
        return held, live, room

    held, live, room = asyncio.run(work())
    assert held == [("said", after), ("help", app_later), (server.DIRECT, direct_later), earlier]
    assert (live.unsaid, live.unasked, live.undirected) == ([after], [app_later], [direct_later])
    assert room.struck == [(*SPAN, set(gone))] * 2                      # the listener is told, the stop's too


def test_what_his_words_to_the_app_left_waiting_off_the_record_goes_when_its_line_is_struck(tmp_path):
    live = a_live(tmp_path)
    line, kept = {"id": "t2", "text": "Feedback item: the lamp story ran long."}, {"id": "t1", "text": "Morning."}
    later = {"id": "t5", "text": "Feedback item: the ferry card was late."}
    stays = [fhelp.Ask("how do I end?", "app question", True, ids=("e8",)), fhelp.Alone("app question", id="t6")]
    live.app_held = [fhelp.Ask("where is the lamp?", "app question", True, ids=("e3",)),
                     fhelp.Day("lamp talk instead", True, ids=("e3",)), fhelp.Alone("app question", id="t2"),
                     fhelp.Mark("the lamp", line, (kept,), True),
                     fhelp.Note("the lamp story ran long", (line,), (), True),
                     server.HeldDay({"kind": "day", "text": "Lamp talk at noon."}, ("e3",)),
                     fhelp.Note("the ferry card was late", (later,), (kept, line), True), *stays]
    live.strike_held(fstrike.Struck(*SPAN, lines=["t2"], says=["e3"]))
    note = fhelp.Note("the ferry card was late", (later,), (kept,), True)   # the struck line out of its lines before
    assert live.app_held == [note, *stays]


def test_a_notice_owed_at_his_return_for_a_line_struck_is_never_paid_and_its_ref_is_owed_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))   # the realm's notes and digests: this test's own
    live = a_live(tmp_path)
    for i, (text, ref, at_s) in enumerate([(SECRET, "q1", 30.0), (LATER, "q2", 70.0)]):
        live.session.append(store.EVENTS, {"type": "event", "kind": "say", "id": f"e{i + 3}", "at": server.now_local(),
                                           "text": text, "ref": ref, "sample": int(at_s * RATE)})
    live.meta["notices_owed"] = [{"typed": SECRET, "earlier": 0, "reason": "off_record", "ref": "q1"},
                                 {"typed": LATER, "earlier": 0, "reason": "off_record", "ref": "q2"}]
    live.typed_refs = {SECRET: [("q1",)], LATER: [("q2",)]}
    later = fhelp.Ask("when is the last ferry?", "app question", True, ids=("e4",))
    live.app_held = [fhelp.Ask("where is the lamp now?", "app question", True, ids=("e3",)), later]
    live.next_sample = 100 * RATE
    run(live, lambda: live.strike(ASK, *SPAN))
    assert [o["ref"] for o in live.meta["notices_owed"]] == ["q2"] and live.typed_refs == {LATER: [("q2",)]}
    assert live.app_held == [later]                       # what his words to the app left waiting off the record
    assert "brass lamp" not in (live.session.path / "session.json").read_text()


def test_a_line_a_strike_took_while_it_was_being_taken_is_asked_nowhere(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    live = a_live(tmp_path)
    live.listener = fl.SessionListener(engine(Script("claude-haiku-5-5", [])))
    sent = live.send_event

    async def struck_meanwhile(msg: dict, detail: dict) -> dict:  # his tap, on another link, as the event goes out
        live.struck_ids.add(msg["id"])
        return await sent(msg, detail)
    live.send_event = struck_meanwhile                    # type: ignore[method-assign]
    run(live, lambda: live.say(SECRET, "q1", sample=30 * RATE))
    assert live.lis_q.empty() and live.typed_refs == {}


def test_a_line_typed_in_the_span_that_a_request_under_way_carried_is_never_asked_again():
    # its request fails as he goes off the record, after the strike, and would be asked again with its typed lines
    e = engine(Held(fl.Answer(False, reason="ai_out")))
    e.say(Typed(SECRET, None, "e3"))
    e.say(Typed(LATER, None, "e9"))

    async def go() -> None:
        task = asyncio.ensure_future(e._request("say", 100.0, 1))
        await asyncio.sleep(0.1)
        e.strike(*SPAN, ["e3"])
        e.backend.go.set()
        await task
    asyncio.run(go())
    assert e.says == [LATER] and e.says[0].id == "e9"
