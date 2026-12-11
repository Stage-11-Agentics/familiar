"""W18 Deep Cards: his `cards` (the phone's `prefs`: fewer, normal, more) and the deeper look beside the quick tier
(Atin, Dec 3 night: "I want to be able to turn up the amount of cards I get"; "I'd like to spend more intelligence").
Every conversation here is synthetic, and no test calls a model."""
import asyncio
import datetime as dt
import json
import threading
import time
import types

import pytest
from test_w5_listener import Script
from test_w5_server import START, barrier, next_of, rows
from test_w6_research import SlowClient, SlowStream
from test_w16_wake import engine, serve, spoken

from familiar import canon as fcanon
from familiar import deep as fdeep
from familiar import listener as fl
from familiar import protocol, server

DEEP = fcanon.ListenerConfig(model="claude-opus-5-5", effort="high", max_output_tokens=16000)
ROOM = [(0.0, "Atin: So the archive keeps every agent transcript forever?"),
        (6.0, "Speaker 2: Forever, and we fine-tune on it once a quarter."),
        (12.0, "Atin: Who decides what counts as private in that set?"),
        (18.0, "Speaker 2: Right now nobody. It just goes in.")]
QUESTION = '{"facet": "question", "text": "Ask who can take a transcript back out once a model has trained on it."}'


def deep_engine(decide=None, look=None, mode=None, **settings) -> tuple[fl.Engine, Script]:
    e = engine(decide or Script("claude-haiku-5-5", []), mode=mode)
    look = look or Script("claude-opus-5-5", [QUESTION])
    s = fdeep.Settings(**{"every": 20.0, "gap": 0.0, "lull": 600.0, "lull_min": 600.0, **settings})
    e.attach_deep(fdeep.State(s), look, DEEP)
    return e, look


def hear(e: fl.Engine, lines=ROOM, at: float = 0.0) -> None:
    for t, text in lines:
        e.heard(at + t, at + t + 6.0, text, at + t + 6.0)


def looked(e: fl.Engine, now: float) -> list:
    async def go():
        e._poll_deep(now)
        if e.deep_task is not None:
            await e.deep_task
        return e.take()
    return asyncio.run(go())


# --- his `cards` ------------------------------------------------------------------------------------------------------

def test_normal_changes_nothing_and_more_or_fewer_move_the_rooms_rules_and_note():
    e, _ = deep_engine()
    before = (e.rules, e._note(30.0))
    assert e.set_cards("normal") == "normal" and (e.rules, e._note(30.0)) == before == (fl.Rules(), before[1])
    assert "more cards" not in before[1] and "fewer cards" not in before[1]
    assert e.set_cards("more") == "more"
    assert (e.rules.card_gap, e.rules.min_speech_for_pause, e.rules.interval) == (40.0, 10.0, 30.0)
    assert "asked for more cards" in e._note(30.0)
    assert e.set_cards("loud") == "more"                            # an unknown value changes nothing
    assert e.set_cards("fewer") == "fewer" and e.rules == fl.Rules(card_gap=240.0)
    assert "asked for fewer cards" in e._note(30.0)
    assert e.set_cards("normal") == "normal" and e.rules == fl.Rules() and e._note(30.0) == before[1]
    e.rules = fl.Rules(card_gap=3.0, pause_gap=0.2)                       # rules set after the engine was made
    assert e.set_cards("normal") == "normal" and e.rules == fl.Rules(card_gap=3.0, pause_gap=0.2)
    e.set_cards("more")
    assert (e.rules.card_gap, e.rules.pause_gap) == (40.0, 0.2)
    e.set_cards("normal")
    assert e.rules == fl.Rules(card_gap=3.0, pause_gap=0.2)


# --- when a look comes ------------------------------------------------------------------------------------------------

def state(speech: float, **settings) -> fdeep.State:
    st = fdeep.State(fdeep.Settings(**settings))
    st.speech = speech
    return st


@pytest.mark.parametrize("speech, quiet, cards, why", [
    (240.0, 0.0, "normal", "interval"),         # four minutes of new speech
    (239.0, 0.0, "normal", None),
    (90.0, 25.0, "normal", "lull"),             # a lull after a minute and a half
    (90.0, 20.0, "normal", None),
    (89.0, 30.0, "normal", None),
    (479.0, 0.0, "fewer", None),                # fewer: twice as long
    (480.0, 0.0, "fewer", "interval"),
    (120.0, 0.0, "more", "interval"),           # more: half
    (45.0, 25.0, "more", "lull"),
])
def test_a_look_is_due_after_minutes_of_new_speech_or_at_a_lull(speech, quiet, cards, why):
    assert state(speech).due(1000.0, 1000.0 - quiet, cards) == why


def test_no_look_within_its_gap_after_a_failure_or_past_the_hours_ceiling():
    st = state(300.0)
    st.last_start = 950.0
    assert st.due(1000.0, 1000.0) is None and st.due(1000.0, 1000.0, "more") == "interval"   # gap 90 s, more 45
    st = state(300.0)
    st.retry_at = 1010.0
    assert st.due(1000.0, 1000.0) is None
    st = state(300.0)
    st.spent = [(time.monotonic(), 1.99)]
    assert st.due(1000.0, 1000.0) == "interval"
    st.spent.append((time.monotonic(), 0.02))
    assert st.due(1000.0, 1000.0) is None


@pytest.mark.parametrize("text, got", [
    ("NOTHING", (None, "nothing")),
    ("nothing.", (None, "nothing")),
    (QUESTION, (("question", "question", "Ask who can take a transcript back out once a model has trained on it."),
                None)),
    ('```json\n{"facet": "follow-up", "text": "Send Dana the paper."}\n```',
     (("follow_up", "remember", "Send Dana the paper."), None)),
    ('{"facet": "connection", "text": "Lee Park talks on data trusts at 2:30."}',
     (("connection", "fact", "Lee Park talks on data trusts at 2:30."), None)),
    ('{"facet": "summary", "text": "They talked about archives."}', (None, "unknown_kind")),
    ('{"facet": "point", "text": " "}', (None, "no_text")),
    ("I think the point is consent.", (None, "not_json")),
    ("", (None, "empty")),
])
def test_a_looks_reply_is_read(text, got):
    assert fdeep.read(text) == got


# --- a look ----------------------------------------------------------------------------------------------------------

def test_a_look_is_a_request_of_its_own_and_its_card_is_marked_deep():
    e, look = deep_engine()
    hear(e)
    started, reply = looked(e, 30.0)
    assert started.trigger == protocol.DEEP and reply.key == started.key
    assert reply.card == {"kind": "question", "text": "Ask who can take a transcript back out once a model has "
                          "trained on it.", "deep": True, "facet": "question"}
    assert reply.request["trigger"] == reply.request["step"] == "deep" and reply.request["model"] == "claude-opus-5-5"
    (request,) = look.requests
    assert request["model"] == "claude-opus-5-5" and e.messages == []      # never the room's conversation
    assert request["system"][-1]["cache_control"]["ttl"] == "1h"           # the canon, cached
    (turn,) = request["messages"]
    stable, volatile = turn["content"]
    assert stable["cache_control"] == {"type": "ephemeral", "ttl": "1h"} and "cache_control" not in volatile
    assert stable["text"].startswith("[familiar: the deeper look]") and "Harbor Conference" in stable["text"]
    assert "[00:18] Speaker 2: Right now nobody. It just goes in." in volatile["text"]
    assert "Mode: conversation." in volatile["text"] and volatile["text"].endswith(fdeep.ASK)
    assert looked(e, 31.0) == []                                            # its speech was taken: none due


def ago(seconds: float) -> str:
    """An `emitted_at` this long before now: a look lists only cards under an hour old (`deep.CARDS_SHOWN_S`), so a
    fixed time stops being listed an hour after it (this test failed from 11 AM on Dec 4, its cards' day)."""
    return dt.datetime.fromtimestamp(time.time() - seconds).astimezone().isoformat(timespec="milliseconds")


def test_a_look_lists_the_cards_on_his_phone_and_the_rooms_next_request_hears_of_its_card():
    e, look = deep_engine(look=Script("claude-opus-5-5", [QUESTION, "NOTHING"]))
    e.card_shown({"id": "c1", "kind": "fact", "text": "Quarterly fine-tunes are common.", "emitted_at": ago(120.0)})
    e.react("c1", "too_basic", "tap", {"kind": "fact", "text": "Quarterly fine-tunes are common."})
    hear(e)
    (_, reply) = looked(e, 30.0)
    assert '"Quarterly fine-tunes are common." (he rated it: too entry level)' in look.requests[0]["messages"][0][
        "content"][1]["text"]
    e.card_shown({"id": "c2", **reply.card, "emitted_at": ago(90.0)})
    assert e.reacts[-1].startswith('<also_shown kind="question" by="the deeper look">Ask who can take')
    hear(e, at=30.0)
    looked(e, 60.0)
    second = look.requests[1]["messages"][0]["content"][1]["text"]
    assert "question (a deeper look): \"Ask who can take" in second
    assert "The conversation before your last look, for context:" in second and "New since your last look:" in second


def test_talk_mode_a_hold_a_room_request_under_way_and_going_off_the_record():
    e, look = deep_engine(mode="talk")
    hear(e)
    held = ["no_ais_ask"]
    e.deep_hold = lambda: held[0]
    assert looked(e, 30.0) == [] and look.requests == []                  # a no-AIs ask waits for his answer
    held[0] = None

    async def room_busy():
        e.task = asyncio.get_running_loop().create_future()               # the room's request, under way
        e._poll_deep(30.0)
        e.task.set_result(None)
        return e.deep_task
    assert asyncio.run(room_busy()) is None and look.requests == []       # the quick card first, then the look
    e.outbox.append(fl.engines.Reply(None, {"kind": "fact", "text": "A quick card."}, key=99))
    assert looked(e, 30.0)[-1].key == 99 and look.requests == []          # ... once it is on his phone
    looked(e, 30.0)
    assert "Mode: talk. He is in the audience" in look.requests[0]["messages"][0]["content"][1]["text"]

    e, look = deep_engine(look=Script("claude-opus-5-5", [fl.Answer(False, reason="ai_out")]))
    hear(e)
    (_, reply) = looked(e, 30.0)
    assert (reply.card, reply.held) == (None, "off_record")
    assert e.deep.speech == 24.0 and e.deep.retry_at == 0.0               # its speech counts again once he is back


def test_going_off_the_record_closes_a_look_under_way():
    backend = fl.DeepBackend(SlowClient(), "claude-opus-5-5")

    async def go():
        work = asyncio.ensure_future(asyncio.to_thread(backend.call, {"model": "claude-opus-5-5"}, 30.0))
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        backend.set_out(True)
        answer = await asyncio.wait_for(work, 5)
        return answer, time.monotonic() - t0

    answer, took = asyncio.run(go())
    assert (answer.ok, answer.reason) == (False, "ai_out") and took < 1.0
    assert backend.call({"model": "claude-opus-5-5"}, 30.0).reason == "ai_out"   # none begins while out


def test_a_stop_closes_a_look_under_way_and_never_waits_for_it():
    e, _ = deep_engine(look=fl.DeepBackend(SlowClient(), "claude-opus-5-5"))
    listener = fl.SessionListener(e)
    hear(e)

    async def go():
        e._poll_deep(30.0)
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        out = await listener.finish()
        return out, time.monotonic() - t0

    out, took = asyncio.run(go())
    (look,) = [r for r in out if hasattr(r, "card")]
    assert (look.card, look.held) == (None, "stopped") and took < 1.0


# --- at the server ---------------------------------------------------------------------------------------------------

def test_prefs_from_the_producer_are_kept_logged_and_survive_a_revive(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GRACE", 0.2)
    made: list[fl.Engine] = []

    def factory(info):
        made.append(engine(Script("claude-haiku-5-5", [])))
        return fl.SessionListener(made[-1])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "prefs", "cards": "more"})           # sent at connect, before the start
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await barrier(ws, seen)
        assert made[0].cards_pref == "more" and hub.live[sid].meta["cards"] == "more"
        await ws.send_json({"type": "prefs", "cards": "loud"})           # unknown: ignored, never answered
        await ws.send_json({"type": "prefs"})
        viewer = await client.ws_connect("/ws")
        await viewer.send_json({"type": "watch", "session_id": sid})
        await next_of(viewer, "status")
        await viewer.send_json({"type": "prefs", "cards": "fewer"})      # a viewer's: ignored
        await barrier(viewer, [])
        await barrier(ws, seen)
        errors = [m for m in seen if m["type"] == "error" and "barrier" not in m["message"]]
        assert errors == [] and made[0].cards_pref == "more"
        await ws.send_json({"type": "prefs", "cards": "more"})           # the same again: no second event
        await ws.send_json({"type": "prefs", "cards": "fewer"})
        await barrier(ws, seen)
        assert made[0].cards_pref == "fewer" and made[0].rules.card_gap == 240.0
        await viewer.close()
        await ws.close()
        for _ in range(100):                                              # the grace runs out: finalized
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})        # revived from its files
        await next_of(ws, "resumed")
        assert made[-1] is not made[0] and made[-1].cards_pref == "fewer"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    prefs = [e["cards"] for e in rows(tmp_path, "events.jsonl") if e["kind"] == "prefs"]
    assert prefs == ["more", "fewer"]


def test_a_deep_card_reaches_the_phone_marked_deep_and_a_look_raises_no_thinking_mark(tmp_path, monkeypatch):
    """The Captain's ruling on the verifier's item 7: the phone's thinking mark is the quick listener's; a look sends
    no `listener` message, begun or done, live or to a client that attaches. Its row keeps its `r<n>` id."""
    def factory(info):
        e, _ = deep_engine(every=5.0)                                     # two lines of 3 s each
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        for t, text in ROOM[:2]:
            await spoken(hub, sid, text, t)
        card = await next_of(ws, "card", seen)
        assert (card["kind"], card["deep"], card["facet"]) == ("question", True, "question")
        await barrier(ws, seen)
        viewer = await client.ws_connect("/ws")
        await viewer.send_json({"type": "watch", "session_id": sid})
        attached: list = []
        await next_of(viewer, "status", attached)
        await barrier(viewer, attached)
        told = [m for m in seen + attached if m["type"] == "listener"
                and (m.get("trigger") == "deep" or m["id"] == "r1" or m.get("card_id") == card["id"])]
        assert told == [], f"a look reached a client as a listener request: {told}"
        await viewer.close()
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    (row,) = [r for r in rows(tmp_path, "requests.jsonl") if r["trigger"] == "deep"]
    (card,) = rows(tmp_path, "cards.jsonl")
    assert row["card_id"] == card["id"] and card["deep"] is True and row["listener_id"] == "r1"


def test_the_deploy_turns_it_on_and_a_bad_setting_stops_serve(monkeypatch):
    with open("scripts/deploy") as f:
        assert 'export FAMILIAR_DEEP="${FAMILIAR_DEEP:-on}"' in f.read()
    monkeypatch.setenv("FAMILIAR_DEEP", "on")
    monkeypatch.setenv("FAMILIAR_DEEP_EFFORT", "enormous")
    with pytest.raises(ValueError):
        fdeep.check()
    monkeypatch.setenv("FAMILIAR_DEEP", "maybe")
    with pytest.raises(ValueError):
        fdeep.on()
    monkeypatch.setenv("FAMILIAR_DEEP", "off")
    fdeep.check()
    assert json.dumps(fdeep.Settings().__dict__)                          # every setting is plain data


# --- the Merge Captain's review of 09caf147 (A to G) ------------------------------------------------------------------

NAMED = (6.0, "Mara Quillfeather: Forever, and we fine-tune on it once a quarter.")
UNNAME = (6.0, NAMED[1], "Forever, and we fine-tune on it once a quarter.")
NAMED_ROOM = [ROOM[0], NAMED, *ROOM[2:]]
SAYS_HER_NAME = {"id": "c7", "kind": "question", "text": "Ask Mara Quillfeather who may take a transcript back out.",
                 "deep": True, "facet": "question", "emitted_at": "2026-12-04T10:00:30.000-08:00"}


class Gated(Script):
    """A Script whose calls each wait to be let go (at most 5 s)."""

    def __init__(self, model: str, replies: list):
        super().__init__(model, replies)
        self.go = threading.Event()

    def call(self, request: dict) -> fl.Answer:
        self.go.wait(5)
        return super().call(request)


async def until(check, within: float = 5.0) -> None:
    t0 = time.monotonic()
    while not check():
        assert time.monotonic() - t0 < within, "it never came"
        await asyncio.sleep(0.02)


def test_names_taken_back_take_a_looks_card_out_of_what_the_room_is_told():
    """(A) A look's card waits in the room's next turn as `<also_shown>`, and may say a name a Chatham House span then
    takes back: the unname drops it, as it drops a reaction's quote; one the conversation already holds drops the
    conversation; and a card the server no longer quotes is neither listed nor told."""
    e, _ = deep_engine()
    e.card_shown(SAYS_HER_NAME)
    assert "Quillfeather" in e.reacts[-1] and e.deep.shown
    e.messages = [{"role": "user", "content": fcanon.deep_shown_line("fact", "Mara Quillfeather runs the archive.")},
                  {"role": "assistant", "content": "NOTHING"}]
    e.unname([UNNAME])
    assert e.reacts == [] and e.deep.shown == [] and e.messages == []
    e.card_shown({**SAYS_HER_NAME, "id": "c8"}, quoted=False)
    assert e.reacts == [] and e.deep.shown == []

    decide = Gated("claude-haiku-5-5", [fl.Answer(False, reason="network", status=503)])
    e, _ = deep_engine(decide)
    e.heard(NAMED[0], NAMED[0] + 6.0, NAMED[1], 12.0)
    e.card_shown(SAYS_HER_NAME)

    async def under_way() -> None:                                        # the room's request carries it, and fails
        task = asyncio.ensure_future(e._request("pause", 100.0, 1))
        await asyncio.sleep(0.1)
        e.unname([UNNAME])
        decide.go.set()
        await task
    asyncio.run(under_way())
    assert decide.requests and not any("Quillfeather" in r for r in e.reacts)   # requeued without it


def test_a_looks_card_written_before_names_were_taken_back_is_neither_listed_nor_told(tmp_path, monkeypatch):
    """(A) Through the server: a span reaches back over a named line while a look has it (what `Live.nameless` does),
    so its card is one the server no longer quotes. It shows, and goes into neither the look's list nor the room's
    next turn."""
    made: list[fl.Engine] = []
    look = Gated("claude-opus-5-5", [json.dumps({"facet": "question", "text": SAYS_HER_NAME["text"]})])

    def factory(info):
        e, _ = deep_engine(look=look, every=5.0)
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        for t, text in NAMED_ROOM[:2]:
            await spoken(hub, sid, text, t)
        await until(lambda: made[0].deep_task is not None)
        live = hub.live[sid]
        live.unquoted |= {str(m.get("id")) for m in live.history if m.get("type") == "card"}
        live.cut_keys |= set(live.listening)
        live.lis_q.put_nowait(("unname", [UNNAME]))
        look.go.set()
        card = await next_of(ws, "card", seen)
        await barrier(ws, seen)
        e = made[0]
        assert card["deep"] is True and "Quillfeather" in card["text"]    # shown: he is in the room
        assert not any(r.startswith("<also_shown") for r in e.reacts), e.reacts
        assert all(c.id != card["id"] for c in e.deep.shown)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)


def test_names_taken_back_while_the_programme_is_read_are_out_of_that_look(monkeypatch):
    """(B) The look reads its window after the programme, with no wait between that and its request: a span that
    takes a name back during the read is in the look that was reading."""
    e, look = deep_engine()
    hear(e, NAMED_ROOM)
    reading, go = threading.Event(), threading.Event()
    real = fl.fprogramme.for_turn

    def slow(*args, **kwargs):
        reading.set()
        go.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(fl.fprogramme, "for_turn", slow)

    async def run() -> None:
        e._poll_deep(30.0)
        await until(reading.is_set)
        e.unname([UNNAME])
        go.set()
        await e.deep_task
    asyncio.run(run())
    sent = json.dumps(look.requests[0])
    assert "Quillfeather" not in sent and "[00:06] Forever, and we fine-tune on it once a quarter." in sent


def test_a_call_closed_before_it_began_makes_no_request():
    """(C) A bounded call closed before its stream opens (he went off the record between the backend's check and
    the open) makes no request at all."""
    client = SlowClient()
    closed = fl._Abortable(client)
    closed.abort()
    with pytest.raises(Exception):  # noqa: B017 - any failure of the call: what counts is that no request was made
        with closed.stream(model="claude-opus-5-5"):
            pass
    assert client.requests == []
    backend = fl.DeepBackend(client, "claude-opus-5-5")
    opened = backend._open

    def off_as_it_opens():
        c = opened()
        backend.set_out(True)
        return c

    backend._open = off_as_it_opens
    assert backend.call({"model": "claude-opus-5-5"}, 30.0).reason == "ai_out" and client.requests == []


class Connecting:
    """A client whose request waits for its response headers until let go (or 3 s): no stream to close yet."""

    def __init__(self):
        self.messages, self.requests, self.go = self, [], threading.Event()

    def stream(self, **request):
        self.requests.append(request)
        self.go.wait(3)
        return SlowStream()


def test_end_is_not_held_by_a_look_still_connecting():
    """(D) A look still waiting for its headers has nothing to close: the stop goes on without it, its reply held
    `stopped`, and nothing of it is taken after."""
    client = Connecting()
    e, _ = deep_engine(look=fl.DeepBackend(client, "claude-opus-5-5"))
    listener = fl.SessionListener(e)
    hear(e)

    async def go():
        e._poll_deep(30.0)
        key = e.started                                                   # the look's own
        await until(lambda: client.requests != [])
        t0 = time.monotonic()
        out = await listener.finish()
        took = time.monotonic() - t0
        client.go.set()
        await asyncio.sleep(0.3)
        return key, out, took, e.take()

    key, out, took, later = asyncio.run(go())
    (look,) = [r for r in out if getattr(r, "key", None) == key and hasattr(r, "card")]
    assert took < 1.0, f"the stop waited {took:.2f} s for a look still connecting"
    assert (look.card, look.held, look.request) == (None, "stopped", None) and later == []


def test_no_look_begins_once_end_is_asked_or_the_stop_has_begun():
    """(E) While an ended recording's audio still comes in, or once End is asked, no look begins."""
    def held(**kw):
        live = types.SimpleNamespace(stopping=False, stopped=False, meta={}, asks=[])
        for k, v in kw.items():
            setattr(live, k, v)
        return server.Live.deep_held(live)
    assert held() is None
    assert held(meta={"end_asked": {"at": "x", "reason": "stopped from the server"}}) == "end_asked"
    assert held(meta={"ended": True}) == "ended"
    assert held(stopping=True) == "stopped" and held(stopped=True) == "stopped"


class SlowLook(Script):
    def __init__(self, model: str, replies: list, delay: float):
        super().__init__(model, replies)
        self.delay = delay

    def call(self, request: dict) -> fl.Answer:
        time.sleep(self.delay)
        return super().call(request)


def test_a_look_that_ends_as_the_stop_runs_shows_no_card(tmp_path, monkeypatch):
    """(E, the verifier's probe) He ends the session while a look runs; the look ends during the stop's earlier
    steps (here a slow one; the transcript's drain or Jev's settle in production). Its card never shows: it is held
    `stopped`, from the top of the stop."""
    made: list[fl.Engine] = []

    def factory(info):
        e, _ = deep_engine(look=SlowLook("claude-opus-5-5", [QUESTION], 0.5), every=5.0)
        made.append(e)
        return fl.SessionListener(e)

    slow = server.Live.day_settle

    async def day_settle(self):
        await asyncio.sleep(1.0)
        return await slow(self)

    monkeypatch.setattr(server.Live, "day_settle", day_settle)
    got: list = []

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        for t, text in ROOM[:2]:
            await spoken(hub, sid, text, t)
        await until(lambda: made[0].deep_task is not None)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        got.extend(m for m in seen if m["type"] == "card")

    serve(tmp_path, monkeypatch, factory, scenario)
    assert got == [], "a look's card was shown during the stop"
    assert any(r["trigger"] == "deep" and r["reason"] == "stopped" for r in rows(tmp_path, "unshown.jsonl"))


def test_a_failed_look_counts_toward_the_ceiling():
    """(F) A look whose call failed with no usage (closed, late, refused at the door) counts at an estimate of its
    input, so a run of failures meets the ceiling too."""
    e, look = deep_engine(look=Script("claude-opus-5-5", [fl.Answer(False, reason="network")]))
    hear(e)
    (_, reply) = looked(e, 30.0)
    assert reply.request is None and reply.reason == "network"                # no usage: no row
    counted = e.deep.spent_hour(time.monotonic())
    assert counted > 0, "a failed look cost the ceiling nothing"
    tokens = len(json.dumps([look.requests[0]["system"], look.requests[0]["messages"]], ensure_ascii=False)) // 4
    assert counted == pytest.approx(fl.est_usd("claude-opus-5-5", {"input_tokens": tokens}))


def test_serve_refuses_a_deep_model_with_no_price(monkeypatch):
    """(F) A FAMILIAR_DEEP_MODEL neither Hearth nor Familiar prices (a typo) would cost the ceiling nothing, which
    then never holds: `serve` stops at start."""
    monkeypatch.setenv("FAMILIAR_DEEP", "on")
    monkeypatch.setenv("FAMILIAR_DEEP_MODEL", "claude-opus-5-5")
    fdeep.check()
    monkeypatch.setenv("FAMILIAR_DEEP_MODEL", "claude-opsu-5-5")
    with pytest.raises(ValueError, match="no price"):
        fdeep.check()


FEEDBACK = "That's a feedback item: my colleague Okafor said the cards come too often."
MARK = "Mark that: email Ben Ruiz about the bike repair tonight."


def test_his_words_to_the_app_never_reach_a_look(tmp_path, monkeypatch):
    """(G, the verifier's probe) A feedback item and a mark said aloud are his to the app, kept from every model on
    main: no look's list carries them, as no request of the room's does."""
    looks: list[Script] = []
    rooms: list[Script] = []

    def factory(info):
        rooms.append(Script("claude-haiku-5-5", []))
        e = engine(rooms[-1])
        e.rules = e.base_rules = fl.Rules(interval=5.0, min_speech_for_pause=1.0, pause_gap=0.3)
        looks.append(Script("claude-opus-5-5", []))
        e.attach_deep(fdeep.State(fdeep.Settings(every=5.0, gap=0.0, lull=600.0, lull_min=600.0)), looks[-1], DEEP)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, FEEDBACK, 0.0)
        await next_of(ws, "card", seen, kind="feedback")
        for t, text in ROOM[:2]:
            await spoken(hub, sid, text, 10.0 + t)
        await until(lambda: len(looks[0].requests) >= 1)
        await spoken(hub, sid, MARK, 30.0)
        await next_of(ws, "card", seen, kind="mark")
        for t, text in ROOM[2:]:
            await spoken(hub, sid, text, 40.0 + t)
        await until(lambda: len(looks[0].requests) >= 2)
        await barrier(ws, seen)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    looked_at = json.dumps(looks[0].requests)
    heard = json.dumps(rooms[0].requests)
    for name in ("Okafor", "Ruiz"):
        assert name not in looked_at, f"his words to the app reached a look: {name}"
        assert name not in heard


def test_a_revived_session_lists_only_the_rooms_cards_and_keeps_its_hours_spend(tmp_path, monkeypatch):
    """(G, F) A revived session's look lists the cards it showed before, the room's alone (never his feedback item),
    and its looks of the last hour still count toward the ceiling."""
    monkeypatch.setattr(server, "GRACE", 0.2)
    made: list[fl.Engine] = []

    def factory(info):
        e, _ = deep_engine(every=5.0)
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, FEEDBACK, 0.0)
        noted = await next_of(ws, "card", seen, kind="feedback")
        for t, text in ROOM[:2]:
            await spoken(hub, sid, text, 10.0 + t)
        deep = await next_of(ws, "card", seen, deep=True)
        await ws.close()
        for _ in range(100):                                              # the grace runs out: finalized
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})        # revived from its files
        await next_of(ws, "resumed")
        revived = made[-1]
        assert revived is not made[0]
        assert [c.id for c in revived.deep.shown] == [deep["id"]], (noted["id"], revived.deep.shown)
        assert revived.deep.spent_hour(time.monotonic()) > 0
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)


# --- the room's own cards alone: an allow-list (the Merge Captain on 1ea8960e) ----------------------------------------

LINE_TO_SAY = '{"kind": "say", "text": "Caspian, what would you unlearn first?"}'


class Entered(Gated):
    """A Gated script that says when its call has begun."""

    def __init__(self, model: str, replies: list):
        super().__init__(model, replies)
        self.entered = threading.Event()

    def call(self, request: dict) -> fl.Answer:
        self.entered.set()
        return super().call(request)


def test_a_direct_answer_shown_after_a_switch_to_talk_mode_is_never_listed(tmp_path, monkeypatch):
    """He asks a direct question in casual mode and taps START TALK before its line to say comes: talk mode shows it
    as an `answer` card. That card is the direct question's: in its voice (`agent`), one of `direct_ids` before it is
    sent (and from the files, for a revive), so no look lists it and no rating of it reaches the room."""
    asked = Entered("claude-haiku-5-5", [LINE_TO_SAY])
    made: list[fl.Engine] = []
    at_publish: dict[str, bool] = {}
    tell = server.Live.tell_shown

    def tell_shown(self, msg, told=True):
        at_publish[str(msg.get("id"))] = msg.get("id") in self.direct_ids
        return tell(self, msg, told)

    monkeypatch.setattr(server.Live, "tell_shown", tell_shown)

    def factory(info):
        e, _ = deep_engine(decide=asked, every=600.0)
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "mode": "casual"})
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, "Hey Grigorovich, what should I ask the first speaker?", 0.0)
        await until(asked.entered.is_set)                                 # read in casual mode: a line to say
        await ws.send_json({"type": "mode", "mode": "talk"})
        await next_of(ws, "event", seen, kind="mode", mode="talk")
        asked.go.set()
        card = await next_of(ws, "card", seen, kind="answer")
        live = hub.live[sid]
        assert card["text"] == "Caspian, what would you unlearn first?"
        assert card.get("agent") == "gregorovich", f"talk mode's answer lost its voice: {card}"
        assert at_publish.get(card["id"]) is True, "it joined direct_ids only after it was sent"
        assert card["id"] not in [c.id for c in made[0].deep.shown], "a look lists a direct question's answer"
        assert not server.deep_lists(card)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert card["id"] in server.direct_ids_in(live.session)          # rebuilt from the files on revive

    serve(tmp_path, monkeypatch, factory, scenario)


TYPED = "What should I ask about the archive"
ROOM_FACT = '{"kind": "fact", "text": "The archive keeps every transcript."}'
TYPED_QUESTION = '{"kind": "question", "text": "Ask Caspian who may read the archive."}'


class Room(Script):
    """The room's listener: a fact at its first request of the room's speech, a question for his typed line, and
    NOTHING after."""

    def call(self, request: dict) -> fl.Answer:
        typed = TYPED in json.dumps(request["messages"][-1])
        rooms = [r for r in self.requests if TYPED not in json.dumps(r["messages"][-1])]
        self.replies = [TYPED_QUESTION if typed else "NOTHING" if rooms else ROOM_FACT]
        return super().call(request)


def test_the_rooms_own_cards_are_listed_and_a_typed_lines_answer_is_not(tmp_path, monkeypatch):
    """The allow-list keeps what the room's listener, a look and a name heard make: a quick card of the room's speech,
    a look's card and a person card all reach a look's list. An answer to a line he typed is his talk to the app, even
    a `question` sent with no `ref` (nothing on the card says it), and is never listed."""
    (tmp_path / "people.json").write_text(json.dumps({"people": [{"name": "Caspian Feyre", "slug": "caspian-feyre"}]}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    made: list[fl.Engine] = []

    def factory(info):
        e = engine(Room("claude-haiku-5-5", []))
        e.rules = e.base_rules = fl.Rules(interval=5.0, min_speech_for_pause=1.0, pause_gap=0.3)
        e.attach_deep(fdeep.State(fdeep.Settings(every=5.0, gap=0.0, lull=600.0, lull_min=600.0)),
                      Script("claude-opus-5-5", [QUESTION]), DEEP)
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, "Atin: I came in with Caspian Feyre this morning.", 0.0)
        for t, text in ROOM:
            await spoken(hub, sid, text, 5.0 + t)

        def cards() -> list:
            return [m for m in seen if m["type"] == "card"]

        while not {"person", "fact"} <= {c["kind"] for c in cards()} or not any(c.get("deep") for c in cards()):
            await next_of(ws, "card", seen)
        await ws.send_json({"type": "say", "text": TYPED})
        answer = await next_of(ws, "card", seen, kind="question", text="Ask Caspian who may read the archive.")
        await barrier(ws, seen)
        assert "ref" not in answer and "deep" not in answer
        listed = [c.id for c in made[0].deep.shown]
        room = {c["id"] for c in cards() if c["kind"] in ("person", "fact") or c.get("deep")}
        assert len(room) == 3 and room <= set(listed), (room, listed)
        assert answer["id"] not in listed, "a look lists his typed line's answer"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)


ROOM_CARDS = [
    {"type": "card", "id": "c1", "kind": "fact", "text": "A quick card.", "emitted_at": "t"},
    {"type": "card", "id": "c2", "kind": "question", "text": "The writer's.", "replaces": "c1", "emitted_at": "t"},
    {"type": "card", "id": "c3", "kind": "comment", "text": "Quick.", "quick": True, "replaces": "r4",
     "emitted_at": "t"},
    {"type": "card", "id": "c4", "kind": "remember", "text": "A look's.", "deep": True, "facet": "follow_up",
     "emitted_at": "t"},
    {"type": "card", "id": "c5", "kind": "person", "text": "Caspian Feyre", "person": {"slug": "caspian-feyre"},
     "heard": "mentioned", "heard_as": None, "photo_url": None, "emitted_at": "t"},
    {"type": "card", "id": "c6", "kind": "talk", "text": "FOR THE Q&A: ...", "question": "...", "lines": [],
     "talk": {"n": 1}, "emitted_at": "t"},
]
NOT_THE_ROOMS = [
    {"type": "card", "id": "c7", "kind": "answer", "text": "To a typed line.", "emitted_at": "t"},
    {"type": "card", "id": "c8", "kind": "question", "text": "To a typed line.", "ref": "a1", "emitted_at": "t"},
    {"type": "card", "id": "c9", "kind": "question", "text": "Typed twice.", "refs": ["a1", "a2"], "ref": "a2",
     "emitted_at": "t"},
    {"type": "card", "id": "c10", "kind": "question", "text": "A direct question's.", "agent": "phosphor",
     "emitted_at": "t"},
    {"type": "card", "id": "c11", "kind": "answer", "text": "Talk mode's line to say.", "agent": "gregorovich",
     "emitted_at": "t"},
    {"type": "card", "id": "c12", "kind": "remember", "text": "The ledger's.", "met": [], "promises": [],
     "emitted_at": "t"},
    *({"type": "card", "id": f"k{i}", "kind": kind, "text": "Not the room's.", "emitted_at": "t"}
      for i, kind in enumerate(("help", "feedback", "mark", "day", "notice", "afterglow", "attended", "page",
                                *protocol.NIGHT_KINDS, "a_kind_not_yet_made"))),
]


def test_the_list_is_an_allow_list_of_the_rooms_own_cards():
    """The room's listener's cards (a quick one, the writer's in its place), a look's, a person card and a talk card
    pass; anything else stays out by default: a new kind, a known kind with a field the room's never carries (a typed
    line's `ref`, a direct question's `agent`, the ledger's `met`), and an id the server refuses."""
    assert [c["id"] for c in ROOM_CARDS if server.deep_lists(c)] == [c["id"] for c in ROOM_CARDS]
    assert [c["id"] for c in NOT_THE_ROOMS if server.deep_lists(c)] == []
    assert not server.deep_lists(ROOM_CARDS[0], set(), {"c1"}) and not server.deep_lists(ROOM_CARDS[4], {"c5"})
