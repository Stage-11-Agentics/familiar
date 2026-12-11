"""W19 Deep Dial: the deeper look's own dial (the phone's `prefs` `deep`) and the quick tier calling it (Atin, Fri
Dec 4, 9:15 AM: "some mechanism for dialing up or down the stronger cards would be useful ... Maybe Jev or Haiku
invokes Opus. That way Opus isn't on every line"). Every conversation here is synthetic, and no test calls a model."""
import asyncio
import threading
import time

import pytest
from test_w5_listener import Script
from test_w5_server import START, barrier, next_of, rows
from test_w6_research import SlowClient
from test_w16_wake import serve
from test_w18_deep import deep_engine, hear, looked, until

from familiar import deep as fdeep
from familiar import engines, server
from familiar import listener as fl


def state(speech: float, **settings) -> fdeep.State:
    st = fdeep.State(fdeep.Settings(**settings))
    st.speech = speech
    return st


def talk(e: fl.Engine, seconds: float, at: float = 0.0, step: float = 10.0) -> float:
    """`seconds` of speech in lines of `step` s from audio `at`, each heard as it ends (the engine's clock is the
    audio's here); returns where it ended."""
    t = at
    while t < at + seconds:
        e.heard(t, t + step, f"Speaker 2: the line that began at {t:.0f}.", t + step)
        t += step
    return t


# --- the dial ---------------------------------------------------------------------------------------------------------

def test_the_dial_takes_its_four_values_and_nothing_else_and_starts_at_normal():
    e, _ = deep_engine()
    assert e.deep_pref == "normal"                                        # a phone that never sends one
    for dial in ("off", "fewer", "more", "normal"):
        assert e.set_deep(dial) == dial and e.deep_pref == dial
    assert e.set_deep("loud") == "normal" and e.set_deep(None) == "normal" and e.set_deep("NORMAL") == "normal"


def test_how_many_moves_the_quick_listener_alone_and_the_dial_moves_the_look():
    e, look = deep_engine(every=240.0)                                    # the clock, as on main
    talk(e, 130.0)
    e.set_cards("more")                                                   # until w19 this halved the look's wait
    assert looked(e, 130.0) == [] and look.requests == []
    e.set_deep("more")
    started, reply = looked(e, 130.0)
    assert started.trigger == "deep" and reply.request["due"] == "interval"
    volatile = look.requests[0]["messages"][0]["content"][1]["text"]
    assert fdeep.DIAL_LINE["more"] in volatile                           # the turn says his `deep`, not his `cards`


@pytest.mark.parametrize("speech, quiet, dial, why", [
    (240.0, 0.0, "normal", "interval"),
    (239.0, 0.0, "normal", None),
    (90.0, 25.0, "normal", "lull"),
    (89.0, 30.0, "normal", None),
    (479.0, 0.0, "fewer", None),
    (480.0, 0.0, "fewer", "interval"),
    (120.0, 0.0, "more", "interval"),
    (45.0, 25.0, "more", "lull"),
    (5000.0, 600.0, "off", None),
])
def test_with_the_switch_off_the_clock_runs_as_on_main_by_the_dial_and_takes_no_nudge(speech, quiet, dial, why):
    st = state(speech)
    st.nudge("card", 1000.0)
    assert st.nudged is None and st.due(1000.0, 1000.0 - quiet, dial) == why


# --- the quick tier calls a look --------------------------------------------------------------------------------------

@pytest.mark.parametrize("dial, speech, quiet, nudged, why", [
    ("normal", 60.0, 0.0, "card", "nudge"),
    ("normal", 59.0, 0.0, "card", None),                 # a nudge needs a minute of new speech
    ("normal", 599.0, 0.0, None, None),
    ("normal", 600.0, 0.0, None, "floor"),               # ten minutes of speech and no nudge: the floor
    ("normal", 180.0, 25.0, None, "lull"),
    ("normal", 179.0, 25.0, None, None),
    ("fewer", 119.0, 0.0, "typed", None),
    ("fewer", 120.0, 0.0, "typed", "nudge"),
    ("fewer", 899.0, 600.0, None, None),                 # no look at a lull at fewer
    ("fewer", 900.0, 0.0, None, "floor"),
    ("more", 20.0, 0.0, "proposal", "nudge"),
    ("more", 180.0, 0.0, None, "floor"),
    ("more", 60.0, 25.0, None, "lull"),
    ("off", 5000.0, 600.0, "card", None),
])
def test_when_the_quick_tier_calls_a_look(dial, speech, quiet, nudged, why):
    st = state(speech, trigger=True)
    if nudged:
        st.nudge(nudged, 1000.0)
    assert st.due(1000.0, 1000.0 - quiet, dial) == why


def test_a_nudge_waits_out_the_gap_then_lapses_and_the_retry_and_ceiling_still_hold():
    st = state(300.0, trigger=True)
    st.last_start = 950.0                                                 # normal's gap: 240 s
    st.nudge("card", 1100.0)
    assert st.due(1189.0, 1189.0) is None and st.due(1190.0, 1190.0) == "nudge"
    st = state(300.0, trigger=True)
    st.last_start = 950.0
    st.nudge("card", 1000.0)                                              # two minutes on, the moment has passed
    assert st.due(1121.0, 1121.0) is None and st.nudged is None and st.due(1190.0, 1190.0) is None
    st = state(300.0, trigger=True)
    st.last_start = 950.0
    st.nudge("typed")                                                     # no clock yet: the next look at it reads it
    assert st.due(1100.0, 1100.0) is None and st.nudged == ("typed", 1100.0) and st.due(1190.0, 1190.0) == "nudge"
    st = state(300.0, trigger=True)
    st.nudge("card", 1000.0)
    st.retry_at = 1010.0
    assert st.due(1000.0, 1000.0) is None and st.due(1010.0, 1010.0) == "nudge"
    st = state(300.0, trigger=True)
    st.nudge("card", 1000.0)
    st.spent = [(time.monotonic(), 2.0)]
    assert st.due(1000.0, 1000.0) is None


def test_a_burst_of_nudges_still_keeps_the_gap_and_the_ceiling():
    def run(**settings) -> list[float]:
        e, _ = deep_engine(look=Script("claude-opus-5-5", []), trigger=True, **settings)
        began: list[float] = []

        async def go():
            for t in range(0, 900, 5):                                    # a line and a nudge every 5 s, 15 min
                e.heard(t, t + 5, f"Speaker 2: line {t}.", t + 5)
                e.deep_nudge("card")
                e._poll_deep(t + 5)
                if e.deep_task is not None:
                    await e.deep_task
                began.extend(float(t + 5) for x in e.take() if isinstance(x, engines.Started))
        asyncio.run(go())
        return began

    began = run()
    assert began == [60.0, 300.0, 540.0, 780.0]                           # a minute of speech, then every 240 s
    assert run(max_usd_hour=0.0001) == [60.0]                             # the first look met the ceiling


def test_a_typed_line_nudges_and_nothing_nudges_while_the_dial_or_the_switch_is_off():
    e, _ = deep_engine(trigger=True)
    e.say("what did she mean by that?")
    assert e.deep.nudged == ("typed", None)
    e.set_deep("off")
    assert e.deep.nudged is None
    e.deep_nudge("card")
    e.say("and now?")
    assert e.deep.nudged is None
    e, _ = deep_engine()                                                  # FAMILIAR_DEEP_TRIGGER off
    e.say("what did she mean by that?")
    e.deep_nudge("card")
    assert e.deep.nudged is None


def test_a_look_says_why_it_came_on_its_row():
    e, look = deep_engine(look=Script("claude-opus-5-5", ["NOTHING", "NOTHING"]), trigger=True)
    end = talk(e, 60.0)
    e.deep_nudge("card")
    (_, nudged) = looked(e, end)
    assert (nudged.request["due"], nudged.request["nudge"]) == ("nudge", "card")
    end = talk(e, 600.0, at=end)
    (_, floor) = looked(e, end)
    assert floor.request["due"] == "floor" and "nudge" not in floor.request
    assert len(look.requests) == 2


# --- off --------------------------------------------------------------------------------------------------------------

def test_off_closes_a_look_under_way_unshown_and_none_begins_until_it_is_on_again():
    e, _ = deep_engine(look=fl.DeepBackend(SlowClient(), "claude-opus-5-5"))
    hear(e)

    async def close() -> tuple[float, list]:
        e._poll_deep(30.0)
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        e.set_deep("off")
        await asyncio.wait_for(e.deep_task, 5)
        return time.monotonic() - t0, e.take()

    took, out = asyncio.run(close())
    (reply,) = [r for r in out if isinstance(r, engines.Reply)]
    assert (reply.card, reply.held, reply.unshown[0]["reason"]) == (None, "deep_off", "deep_off") and took < 1.0
    hear(e, at=30.0)
    assert looked(e, 60.0) == []                                          # off: no look begins
    e.set_deep("normal")

    async def again() -> bool:
        e._poll_deep(61.0)
        begun = e.deep_task is not None and not e.deep_task.done()
        e.set_deep("off")
        await asyncio.wait_for(e.deep_task, 5)
        return begun
    assert asyncio.run(again())                                           # on again: the backend is not left closed


def test_off_while_a_look_reads_the_programme_makes_no_request(monkeypatch):
    e, look = deep_engine()
    hear(e)
    reading, go = threading.Event(), threading.Event()
    real = fl.fprogramme.for_turn

    def slow(*args, **kwargs):
        reading.set()
        go.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(fl.fprogramme, "for_turn", slow)

    async def run() -> list:
        e._poll_deep(30.0)
        await until(reading.is_set)
        e.set_deep("off")
        go.set()
        await e.deep_task
        return e.take()

    out = asyncio.run(run())
    assert look.requests == [] and [r.held for r in out if isinstance(r, engines.Reply)] == ["deep_off"]


# --- at the server ----------------------------------------------------------------------------------------------------

def test_deep_is_kept_logged_revived_and_apart_from_cards(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GRACE", 0.2)
    made: list[fl.Engine] = []

    def factory(info):
        e, _ = deep_engine()
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "prefs", "cards": "more"})           # today's phone, 0.8 (10): no `deep`
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await barrier(ws, seen)
        live = hub.live[sid]
        assert (made[0].cards_pref, made[0].deep_pref, live.deep_dial) == ("more", "normal", "normal")
        assert "deep" not in live.meta
        await ws.send_json({"type": "prefs", "cards": "more", "deep": "loud"})   # an unknown `deep`: ignored
        await ws.send_json({"type": "prefs", "cards": "fewer", "deep": "off"})
        await barrier(ws, seen)
        assert (made[0].cards_pref, made[0].deep_pref, live.meta["deep"]) == ("fewer", "off", "off")
        await ws.send_json({"type": "prefs", "deep": "more"})            # `deep` alone: `cards` stays
        await ws.send_json({"type": "prefs", "deep": "more"})            # the same again: no second event
        await barrier(ws, seen)
        assert (made[0].cards_pref, made[0].deep_pref) == ("fewer", "more")
        assert [m for m in seen if m["type"] == "error" and "barrier" not in m["message"]] == []
        await ws.close()
        for _ in range(100):                                              # the grace runs out: finalized
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})        # revived from its files
        await next_of(ws, "resumed")
        assert made[-1] is not made[0] and (made[-1].cards_pref, made[-1].deep_pref) == ("fewer", "more")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    prefs = [{k: e[k] for k in ("cards", "deep") if k in e} for e in rows(tmp_path, "events.jsonl")
             if e["kind"] == "prefs"]
    assert prefs == [{"cards": "more"}, {"cards": "fewer", "deep": "off"}, {"deep": "more"}]


class Scripted(fl.SessionListener):
    """Hands the server prepared requests at its first step, and keeps the nudges it is given."""

    def __init__(self, items: list):
        e, _ = deep_engine(trigger=True)
        super().__init__(e)
        self.items, self.nudges = items, []

    def deep_nudge(self, reason: str) -> None:
        self.nudges.append(reason)

    def _step(self, now: float) -> list:
        out, self.items = self.items, []
        return out


def test_the_rooms_own_card_or_line_to_say_nudges_and_a_gate_or_a_typed_answer_never_does(tmp_path, monkeypatch):
    """Jev's gate opening is no nudge: its writer is Opus already. A typed line nudges as it is typed (above), so its
    answer does not again."""
    def card(text: str) -> dict:
        return {"kind": "fact", "text": text}

    items = [engines.Started(1, "gate"), engines.Reply(None, card("A gate's card."), key=1),
             engines.Started(2, "pause"), engines.Reply(None, card("A card of a look at a pause."), key=2),
             engines.Started(3, "interval"), engines.Reply(None, proposal={"text": "Say this aloud."}, key=3),
             engines.Started(4, "say"), engines.Reply(None, {"kind": "answer", "text": "An answer."}, key=4,
                                                      typed=("what was that?",)),
             engines.Started(5, "pause"), engines.Reply(None, key=5, reason="nothing")]
    made: list[Scripted] = []

    def factory(info):
        made.append(Scripted(list(items)))
        return made[-1]

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list = []
        await until(lambda: len(made[0].nudges) >= 2)                    # (Dec 5) the line is a card, in talk mode too
        await asyncio.sleep(0.2)
        await barrier(ws, seen)
        assert len([m for m in seen if m["type"] == "card"]) == 4
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    assert made[0].nudges == ["card", "card"]


def test_the_deploy_turns_the_trigger_on_and_a_bad_value_stops_serve(monkeypatch):
    with open("scripts/deploy") as f:
        assert 'export FAMILIAR_DEEP_TRIGGER="${FAMILIAR_DEEP_TRIGGER:-on}"' in f.read()
    monkeypatch.setenv("FAMILIAR_DEEP", "on")
    monkeypatch.delenv("FAMILIAR_DEEP_TRIGGER", raising=False)
    assert fdeep.settings().trigger is False                              # off in code
    monkeypatch.setenv("FAMILIAR_DEEP_TRIGGER", "on")
    assert fdeep.settings().trigger is True
    monkeypatch.setenv("FAMILIAR_DEEP_TRIGGER", "sometimes")
    with pytest.raises(ValueError):
        fdeep.check()
