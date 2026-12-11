"""W20 Mixer, the server side: four more of his settings in the phone's `prefs` (`spacing`, `writer`, `angle`,
`spoken`), each taken on its own and kept for the session, and `status` `spend`, behind FAMILIAR_MIXER (Atin, Fri
Dec 4, 1:01 PM: "Mixer, definitely mixer"). Every conversation here is synthetic, and no test calls a model."""
import asyncio
import datetime as dt
import json
import threading
from dataclasses import replace

import pytest
from test_w5_listener import CANON, COMPOSE, DECIDE, USAGE, Script, ask
from test_w5_server import START, barrier, next_of, rows
from test_w13_gate import FACT, Model, Rig
from test_w14_talks import an_ask
from test_w16_wake import serve
from test_w18_deep import deep_engine, hear, looked

from familiar import angle as fangle
from familiar import canon as fcanon
from familiar import deep as fdeep
from familiar import engines, server, store
from familiar import gate as fgate
from familiar import jev as fjev
from familiar import listener as fl
from familiar import mixer as fmixer
from familiar import talks as ft
from familiar import wake as fwake
from hearth import canon as hcanon

MIX = {"facts": 20, "insight": 50, "disagree": 30}
SAY = '{"kind": "say", "text": "Ask her what the garden taught her."}'
HAIKU = fcanon.ListenerConfig(model="claude-haiku-5-5", effort="medium", max_output_tokens=1000)


def mixer(monkeypatch, value: str | None = "on") -> None:
    if value is None:
        monkeypatch.delenv(fmixer.ENV, raising=False)
    else:
        monkeypatch.setenv(fmixer.ENV, value)


def engine(decide: Script, compose: Script | None = None, cls: type = fl.Engine, **kw) -> fl.Engine:
    return cls(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
               config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
               compose_for="proposals", **kw)


def text_of(content) -> str:
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


# --- the switch and the values ----------------------------------------------------------------------------------------

def test_the_switch_is_off_in_code_on_in_the_deploy_and_a_bad_value_stops_serve(monkeypatch):
    assert fmixer.check() is False and fmixer.on() is False
    for value in ("on", "1", "true", "YES"):
        mixer(monkeypatch, value)
        assert fmixer.check() is True and fmixer.on() is True
    mixer(monkeypatch, "loud")
    with pytest.raises(ValueError, match="FAMILIAR_MIXER"):
        fmixer.check()
    assert fmixer.on() is False
    with open("scripts/deploy") as f:
        assert 'export FAMILIAR_MIXER="${FAMILIAR_MIXER:-on}"' in f.read()


def test_each_key_takes_its_values_and_nothing_else():
    assert [fmixer.spacing(v) for v in (240, 90, 40, 45, 90.0, "90", True, None)] == [240, 90, 40] + [None] * 5
    assert [fmixer.writer(v) for v in ("opus", "haiku", "fable", None)] == ["opus", "haiku", None, None]
    assert [fmixer.spoken(v) for v in ("ask", "never", "always", None)] == ["ask", "never", None, None]
    assert fmixer.angle(MIX) == MIX
    for bad in ({**MIX, "x": 1}, {**MIX, "facts ": 0},                 # (follow-up 5) a key beyond the three
                {"facts": 20, "insight": 50, "disagree": 31}, {"facts": 50, "insight": 50}, [20, 50, 30],
                {"facts": -10, "insight": 80, "disagree": 30}, {"facts": 20.0, "insight": 50, "disagree": 30},
                {"facts": True, "insight": 69, "disagree": 30}, "20/50/30", None):
        assert fmixer.angle(bad) is None, bad
    assert fmixer.taken({"cards": "more", "spacing": 40, "writer": "gpt", "angle": MIX, "spoken": "never"}) == {
        "spacing": 40, "angle": MIX, "spoken": "never"}


# --- spacing ----------------------------------------------------------------------------------------------------------

def test_spacing_is_the_card_gap_in_place_of_the_one_cards_implies_and_absent_changes_nothing():
    e = engine(Script("claude-haiku-5-5", []))
    assert e.rules == fl.Rules() and e.spacing is None              # never sent: today's rules exactly
    e.set_cards("more")
    assert e.rules.card_gap == 40.0
    assert e.set_spacing(240) == 240 and e.rules.card_gap == 240.0
    assert (e.rules.min_speech_for_pause, e.rules.interval) == (10.0, 30.0)   # the rest of `more` holds
    assert e.set_spacing(45) == 240 and e.set_spacing("90") == 240   # a value not known changes nothing
    e.set_cards("fewer")
    assert e.rules == fl.Rules(card_gap=240.0)
    e.set_cards("normal")
    assert e.rules == fl.Rules(card_gap=240.0)
    assert e.set_spacing(40) == 40 and e.rules == fl.Rules(card_gap=40.0)
    e.set_cards("more")
    assert e.rules == replace(fl.Rules(), card_gap=40.0, min_speech_for_pause=10.0, interval=30.0)


@pytest.mark.parametrize("spacing, at, shown", [(None, 50.0, False), (40, 50.0, True), (40, 30.0, False),
                                                (240, 200.0, False), (240, 250.0, True)])
def test_a_room_card_waits_out_his_spacing(spacing, at, shown):
    decide = Script("claude-haiku-5-5", ['{"kind": "comment", "text": "one"}', '{"kind": "comment", "text": "two"}'],
                    guarded=True)
    e = engine(decide)
    if spacing is not None:
        e.set_spacing(spacing)
    assert ask(e, 0.0)[1].card == {"kind": "comment", "text": "one"}
    second = ask(e, at)[1]
    assert (second.card is not None, second.held) == (shown, None if shown else "card_gap")


def test_the_gates_open_waits_out_his_spacing_too():
    e = engine(Script("claude-haiku-5-5", [], guarded=True), Script("claude-opus-5-5", [], guarded=True),
               cls=fgate.GatedEngine)
    e._clock(0.0)
    e.last_card = 0.0
    assert e.spaced(60.0)
    e.set_spacing(40)
    assert not e.spaced(60.0) and e.spaced(30.0)
    e.set_spacing(240)
    assert e.spaced(200.0)


# --- writer -----------------------------------------------------------------------------------------------------------

def test_writer_haiku_writes_the_line_to_say_and_its_row_is_priced_as_haiku():
    decide = Script("claude-haiku-5-5", [SAY, SAY])
    opus = Script("claude-opus-5-5", ['{"kind": "say", "text": "the composed line"}'])
    haiku = Script("claude-haiku-5-5", ['{"kind": "say", "text": "the haiku line"}'])
    e = engine(decide, opus)
    e.writers = lambda name: (haiku, HAIKU) if name == "haiku" else (opus, COMPOSE)
    assert e.set_writer("gpt") is None and e.composer is opus       # a value not known changes nothing
    assert e.set_writer("haiku") == "haiku" and (e.composer, e.compose_config) == (haiku, HAIKU)
    said = ask(e, 0.0)[1]
    assert said.proposal == {"text": "the haiku line"} and not opus.requests
    assert haiku.requests[0]["model"] == "claude-haiku-5-5"
    compose = said.compose
    assert compose["model"] == "claude-haiku-5-5"
    assert compose["usd"] == round(fl.est_usd("claude-haiku-5-5", USAGE), 6)
    assert fl.est_usd("claude-haiku-5-5", USAGE) < fl.est_usd("claude-opus-5-5", USAGE)
    assert e.set_writer("opus") == "opus" and e.composer is opus
    e.writers = None                                                  # no writer can be made: nothing changes
    assert e.set_writer("haiku") == "opus" and e.composer is opus


def test_the_writers_are_opus_at_the_composers_effort_and_haiku_at_the_listeners(monkeypatch):
    monkeypatch.delenv("FAMILIAR_COMPOSE_EFFORT", raising=False)
    client = object()
    backend = fl.LiveBackend(client, "claude-haiku-5-5")
    composer = fl.LiveBackend(client, "claude-opus-5-5", retry=False)
    make = fl.writer_backends(backend, composer, COMPOSE, DECIDE)
    hb, hc = make("haiku")
    assert (hb.model, hb.client, hb.retry, hb is backend) == ("claude-haiku-5-5", client, False, False)
    assert hc == fcanon.ListenerConfig(model="claude-haiku-5-5", effort=DECIDE.effort,
                                       max_output_tokens=DECIDE.max_output_tokens)
    assert make("haiku")[0] is hb                                     # made once
    assert make("opus") == (composer, COMPOSE)                        # FAMILIAR_COMPOSE_MODEL's own, as made
    ob, oc = fl.writer_backends(backend, None, None, DECIDE)("opus")   # the composer was off: one is made
    assert (ob.model, oc.model, oc.effort) == ("claude-opus-5-5", "claude-opus-5-5", fcanon.COMPOSE_EFFORT)
    backend.set_out(True)
    e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []))
    e.backend, e.writers = backend, fl.writer_backends(backend, None, None, DECIDE)
    e.set_writer("haiku")
    assert e.composer.out.is_set()                                    # off the record now: the new writer too


def test_the_gates_writer_follows_his_writer_and_its_cache_mark_starts_again():
    opus, haiku = Script("claude-opus-5-5", []), Script("claude-haiku-5-5", [])
    e = engine(Script("claude-haiku-5-5", []), opus, cls=fgate.GatedEngine)
    e.writers = lambda name: (haiku, HAIKU) if name == "haiku" else (opus, COMPOSE)
    e.writer_mark = [{"role": "user", "content": "kept"}]
    assert e.writer is opus and e.set_writer("haiku") == "haiku"
    assert (e.writer, e.writer_config, e.writer_mark) == (haiku, HAIKU, [])
    assert e.writer is not e.backend                                  # the quick card and the writer, as before


# --- angle ------------------------------------------------------------------------------------------------------------

def test_the_mix_rides_after_each_talk_mode_text_and_only_there(monkeypatch):
    monkeypatch.setenv(fangle.ENV, "on")
    e = engine(Script("claude-haiku-5-5", []))
    e.set_mode("talk")
    plain = e._note(30.0)
    assert plain.endswith(fangle.LISTENER_NOTE)
    assert e.set_angle({"facts": 1}) is None and e._note(30.0) == plain   # not taken: as before
    assert e.set_angle(MIX) == MIX
    mixed = e._note(30.0)
    assert mixed == plain + f"\n[familiar: {fangle.mix_text(MIX)}]"
    for words in ("facts 20", "insight 50", "disagreement 30", "the mix holds"):
        assert words in mixed
    e.set_mode("casual")
    assert fangle.mix_text(MIX) not in e._note(30.0)                  # talk mode alone
    monkeypatch.setenv(fangle.ENV, "off")
    e.set_mode("talk")
    assert fangle.mix_text(MIX) not in e._note(30.0)                  # no talk angle: no mix either


def test_the_mix_is_in_the_newest_turn_never_the_canon_and_the_exit_line_is_unchanged(monkeypatch):
    monkeypatch.setenv(fangle.ENV, "on")

    def requests(mix):
        decide = Script("claude-haiku-5-5", [])
        e = engine(decide)
        if mix:
            e.set_angle(mix)
        for i, mode in enumerate(("talk", "casual")):
            e.set_mode(mode)
            ask(e, 60.0 * (i + 1), f"line {i}")
        return decide.requests
    (talk, after), (talk0, after0) = requests(MIX), requests(None)
    assert talk["system"] == talk0["system"] and after["system"] == after0["system"]   # the canon, as it was
    assert text_of(talk["messages"][-1]["content"]).endswith(f"[familiar: {fangle.mix_text(MIX)}]")
    assert text_of(after["messages"][-1]["content"]).endswith(fangle.LISTENER_EXIT)   # the talk is over, as before
    assert text_of(after["messages"][-1]["content"]) == text_of(after0["messages"][-1]["content"])


def test_the_gate_the_deeper_look_and_the_talk_card_carry_the_mix_in_talk_mode(monkeypatch):
    monkeypatch.setenv(fangle.ENV, "on")
    e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []), cls=fgate.GatedEngine)
    e.set_mode("talk")
    e.asking = fgate.Open(at=0.0, look=fjev.Look(ok=True, choice="open_question"), audio_end=12.0)
    assert e._note(30.0).endswith(fangle.GATE_TALK)
    e.set_angle(MIX)
    assert e._note(30.0).endswith(fangle.GATE_TALK_MIX) and fangle.mix_text(MIX) in e._note(30.0)
    assert fdeep.ask("talk", MIX) == f"{fangle.DEEP_ASK}\n[familiar: {fangle.mix_text(MIX)}]"
    assert fdeep.ask("casual", MIX) == fdeep.ASK and fdeep.ask("talk") == fangle.DEEP_ASK
    d, look = deep_engine(mode="talk")
    d.set_angle(MIX)
    hear(d)
    looked(d, 30.0)
    assert look.requests[0]["messages"][0]["content"][1]["text"].endswith(fangle.mix_text(MIX) + "]")
    for chatham in (False, True):
        ask_ = replace(an_ask(), chatham=chatham)
        plain = ft.frame(ask_, "gregorovich", "the Harbor Conference")
        mixed = ft.frame(replace(ask_, mix=MIX), "gregorovich", "the Harbor Conference")
        assert mixed == plain.replace(fangle.talk_card(chatham), f"{fangle.talk_card(chatham)} {fangle.mix_text(MIX)}")
        assert ft.CHATHAM_WORDS in mixed if chatham else True
    assert "at this event" not in fangle.mix_text(MIX) and "person" not in fangle.mix_text(MIX)   # Chatham-safe


# --- spoken -----------------------------------------------------------------------------------------------------------

def test_spoken_never_still_asks_the_composer_for_a_line_since_the_server_shows_it_as_a_card():
    # (Dec 5) Nothing is spoken, so neither `never` nor talk mode keeps a line back: it is a card he reads.
    decide = Script("claude-haiku-5-5", [SAY, SAY])
    compose = Script("claude-opus-5-5", ['{"kind": "say", "text": "the composed line"}'])
    e = engine(decide, compose)
    e.set_mode("casual")
    assert e.set_spoken("loud") == "ask" and e.speaks
    assert e.set_spoken("never") == "never" and e.speaks and e.mode == "casual"
    said = ask(e, 0.0)[1]
    assert said.proposal == {"text": "the composed line"} and len(compose.requests) == 1


@pytest.mark.parametrize("spoken", ["ask", "never"])
def test_a_direct_question_is_answered_with_its_line_in_either_spoken_setting(spoken):
    e = engine(Script("claude-haiku-5-5", [SAY]))
    e.set_mode("casual")
    e.set_spoken(spoken)

    async def go():
        e.direct(fwake.Direct("gregorovich", "what should I say to her?", "Hey Grigorovich, what should I say?"))
        e.poll(0.0)
        return await e.drain()
    reply = next(r for r in asyncio.run(go()) if isinstance(r, engines.Reply))
    assert reply.card is None                                          # the server shows the line as a card
    assert reply.proposal["text"] == "Ask her what the garden taught her."


def test_the_gated_listener_lets_a_say_open_go_in_every_mode_and_with_spoken_never():
    e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []), cls=fgate.GatedEngine)
    gl = fgate.GatedListener(e, None)
    gl.set_mode("casual")
    assert gl.speaks()
    assert gl.set_spoken("never") == "never" and gl.speaks() and e.spoken_pref == "never"
    gl.set_mode("talk")
    assert gl.speaks() and e.speaks


def test_owed_speech_ends_at_spoken_never():
    events = [{"kind": "speak", "proposal_id": "p1", "delivered": False, "at": "t1"},
              {"kind": "prefs", "cards": "more"},
              {"kind": "speak", "proposal_id": "p2", "delivered": False, "at": "t2"}]
    assert server.owed_speech(events) == [("p1", "t1"), ("p2", "t2")]
    assert server.owed_speech(events + [{"kind": "prefs", "spoken": "never"}]) == []
    assert server.owed_speech(events[:1] + [{"kind": "prefs", "spoken": "never"}] + events[2:]) == [("p2", "t2")]


# --- at the server ----------------------------------------------------------------------------------------------------

class Held(fl.SessionListener):
    """A listener whose engine is real (so the server's prefs reach it) and whose replies are handed over only when
    the test releases them."""

    def __init__(self):
        e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []))
        e.writers = lambda name: (Script(fmixer.MODELS[name], []),
                                  fcanon.ListenerConfig(model=fmixer.MODELS[name], effort="low",
                                                        max_output_tokens=1000))
        super().__init__(e)
        self.items: list = []

    def _step(self, now: float) -> list:
        out, self.items = self.items, []
        return out


def test_the_four_are_taken_kept_logged_and_revived(tmp_path, monkeypatch, capsys):
    mixer(monkeypatch)
    monkeypatch.setattr(server, "GRACE", 0.2)
    made: list[Held] = []

    def factory(info):
        made.append(Held())
        return made[-1]

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "prefs", "cards": "more", "spacing": 240})   # before the start: kept on the link
        await ws.send_json({**START, "mode": "casual"})
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await barrier(ws, seen)
        e, live = made[0].engine, hub.live[sid]
        assert (e.cards_pref, e.spacing, e.rules.card_gap) == ("more", 240, 240.0)
        await ws.send_json({"type": "prefs", "spacing": 45, "writer": "haiku", "angle": {**MIX, "disagree": 31},
                            "spoken": "never"})                       # each on its own: the bad ones are ignored
        await ws.send_json({"type": "prefs", "angle": MIX, "writer": "haiku"})   # the writer again: no event
        await ws.send_json({"type": "prefs", "angle": {**MIX, "x": 1}})           # (follow-up 5) a fourth key: ignored
        await barrier(ws, seen)
        assert (e.spacing, e.writer_pref, e.composer.model, e.mix, e.spoken_pref) == (
            240, "haiku", "claude-haiku-5-5", MIX, "never")
        assert {k: live.meta[k] for k in fmixer.KEYS} == {"spacing": 240, "writer": "haiku", "angle": MIX,
                                                          "spoken": "never"}
        assert live.mode == "casual" and [m for m in seen if m["type"] == "error" and "barrier" not in
                                           m["message"]] == []
        status = [m for m in seen if m["type"] == "status"][-1]
        assert set(status["spend"]) == {"usd", "usd_per_hour"} and status["mode"] == "casual"
        await ws.close()
        for _ in range(100):                                          # the grace runs out: finalized
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})    # revived from its files
        await next_of(ws, "resumed")
        r = made[-1].engine
        assert made[-1] is not made[0]
        assert (r.spacing, r.rules.card_gap, r.writer_pref, r.mix, r.spoken_pref) == (240, 240.0, "haiku", MIX,
                                                                                       "never")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    prefs = [{k: v for k, v in e.items() if k in ("cards", *fmixer.KEYS)} for e in rows(tmp_path, "events.jsonl")
             if e["kind"] == "prefs"]
    assert prefs == [{"cards": "more", "spacing": 240}, {"writer": "haiku", "spoken": "never"}, {"angle": MIX}]
    logged = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    ignored = [x for x in logged if x.get("event") == "prefs_ignored"]
    assert [(x["reason"], next(k for k in ("spacing", "angle") if k in x)) for x in ignored] == [
        ("unknown", "spacing"), ("unknown", "angle"), ("unknown", "angle")]


def test_with_the_switch_off_the_four_are_ignored_the_rest_taken_and_status_has_no_spend(tmp_path, monkeypatch,
                                                                                       capsys):
    """Today's server (62022da2) takes `cards` and `deep` from a Mixer phone's `prefs` and answers nothing: so does
    this one with the switch off, and it logs each of the four it ignores."""
    mixer(monkeypatch, None)
    made: list[Held] = []

    def factory(info):
        made.append(Held())
        return made[-1]

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "mode": "casual"})
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await ws.send_json({"type": "prefs", "cards": "fewer", "deep": "off", "spacing": 40, "writer": "haiku",
                            "angle": MIX, "spoken": "never"})
        await ws.send_json({"type": "prefs", "spacing": 40})        # the four alone: nothing taken
        await barrier(ws, seen)
        e, live = made[0].engine, hub.live[sid]
        assert (e.cards_pref, e.deep_pref) == ("fewer", "off")
        assert (e.spacing, e.writer_pref, e.mix, e.spoken_pref, e.composer.model) == (
            None, None, None, "ask", "claude-opus-5-5")
        assert e.rules == fl.Rules(card_gap=240.0)                     # `fewer`'s, as today
        assert not set(fmixer.KEYS) & set(live.meta) and live.mixer == {}
        assert [m for m in seen if m["type"] == "error" and "barrier" not in m["message"]] == []
        status = [m for m in seen if m["type"] == "status"][-1]
        assert "spend" not in status and "spend" not in server.disk_status(live.session)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    ignored = [json.loads(x) for x in capsys.readouterr().err.splitlines() if '"prefs_ignored"' in x]
    assert [(x["reason"], next(k for k in fmixer.KEYS if k in x)) for x in ignored[:4]] == [
        ("mixer_off", k) for k in fmixer.KEYS]
    assert ignored[4]["reason"] == "unknown" and ignored[4]["spacing"] == "40"
    assert [e for e in rows(tmp_path, "events.jsonl") if e["kind"] == "prefs"] and all(
        not set(fmixer.KEYS) & set(e) for e in rows(tmp_path, "events.jsonl") if e["kind"] == "prefs")


def test_spoken_never_closes_lines_unsent_answers_a_typed_one_on_a_card_and_keeps_the_mode(tmp_path, monkeypatch):
    mixer(monkeypatch)
    made: list[Held] = []

    def factory(info):
        made.append(Held())
        return made[-1]

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "mode": "casual"})
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        made[0].items = [engines.Started(1, "pause"), engines.Reply(None, proposal={"text": "Say this."}, key=1)]
        offered = await next_of(ws, "card", seen)                     # `ask`: a card he reads (Dec 5)
        await ws.send_json({"type": "prefs", "spoken": "never"})
        await next_of(ws, "event", seen, kind="prefs", spoken="never")
        made[0].items = [engines.Started(2, "interval"), engines.Reply(None, proposal={"text": "And this."}, key=2),
                         engines.Started(3, "say"),
                         engines.Reply(None, proposal={"text": "Tell her the orchard is old."}, key=3,
                                       typed=("what should I say?",))]
        await next_of(ws, "card", seen, text="And this.")             # `never` keeps nothing back either
        card = await next_of(ws, "card", seen, text="Tell her the orchard is old.")
        await barrier(ws, seen)
        assert (offered["kind"], offered["text"], offered["would_say"]) == ("comment", "Say this.", True)
        assert (card["kind"], card["would_say"]) == ("answer", True)
        assert not [m for m in seen if m["type"] in ("proposal", "speak")]
        assert hub.live[sid].mode == "casual"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    assert not [e for e in rows(tmp_path, "events.jsonl") if e["kind"] in ("proposal_closed", "speak")]
    assert [e["mode"] for e in rows(tmp_path, "events.jsonl") if e["kind"] == "mode"] == []


def test_status_spend_is_the_whole_sessions_over_its_wall_time_and_a_revive_counts_it_once(tmp_path, monkeypatch):
    """Astra 2: a revive restores the spend before it into the live session once; `status` `spend` added it again
    ($0.75 showed $1.50, then $1.60 after another $0.10)."""
    mixer(monkeypatch)
    session = store.Session.create("personal", "gregorovich", "private", "file", home=tmp_path, mode="casual")
    session.meta["started_at"] = (dt.datetime.now().astimezone() - dt.timedelta(minutes=30)).isoformat()
    session.write_meta()
    for usd in (0.25, 0.5):                                             # spent before a restart
        session.append(store.REQUESTS, {"usd": usd})

    async def revived() -> list[dict]:
        live = server.Hub(None, None).revive(session)                   # the keeper brought the server back
        try:
            seen = [live.status_msg()]
            live.take_decision(engines.Decision({}, ({"model": "claude-haiku-5-5", "usd": 0.1},)))   # spent after
            return seen + [live.status_msg()]
        finally:
            for t in live.tasks:
                t.cancel()
    before, after = asyncio.run(revived())
    assert before["spend"]["usd"] == before["spend_usd"] == 0.75 and 1.45 < before["spend"]["usd_per_hour"] < 1.55
    assert after["spend"]["usd"] == after["spend_usd"] == 0.85 and 1.65 < after["spend"]["usd_per_hour"] < 1.75
    assert round(sum(float(r["usd"]) for r in session.rows(store.REQUESTS)), 6) == 0.85   # the session's true spend
    shown = server.disk_status(session)["spend"]
    assert shown["usd"] == 0.85 and 1.65 < shown["usd_per_hour"] < 1.75
    fresh = server.Live(server.Hub(None, None), store.Session.create("personal", "gregorovich", "private", "file",
                                                                       home=tmp_path / "new", mode="casual"),
                        consented=True)
    assert fresh.status_msg()["spend"]["usd"] == 0.0                    # a new session starts at nothing


# --- a writer switch under a call (the Merge Captain's verifiers) -----------------------------------------------------

class Failing:
    """An Opus composer whose first call stays under way until the test lets it end with a network error (an app
    answer then tries once more); off the record it refuses every call, as LiveBackend does."""

    guarded = True

    def __init__(self):
        self.model, self.out, self.began, self.go = "claude-opus-5-5", threading.Event(), threading.Event(), \
            threading.Event()
        self.reached: list[dict] = []
        self.refused = 0

    def set_out(self, out: bool) -> None:
        self.out.set() if out else self.out.clear()

    def call(self, request: dict) -> fl.Answer:
        if self.out.is_set():
            self.refused += 1
            return fl.Answer(False, reason="ai_out")
        self.reached.append(request)
        if len(self.reached) == 1:
            self.began.set()
            self.go.wait(5)
            return fl.Answer(False, reason="network")
        return fl.Answer(True, text=SAY, content=[{"type": "text", "text": SAY}], usage=dict(USAGE))


@pytest.mark.parametrize("out", [{"type": "ai_out"},
                                 {"type": "ai_out", "reason": "no_ais", "by": "phone", "heard": "no AIs here"}],
                         ids=["off_the_record", "no_ais_leave"])
def test_no_call_starts_off_the_record_on_a_writer_his_switch_replaced(tmp_path, monkeypatch, out):
    """Astra 1: his writer goes to Haiku while Opus writes an app answer, then he goes off the record (or LEAVEs on a
    no-AIs card) and the Opus call fails: its retry must never reach a model."""
    mixer(monkeypatch)
    opus, haiku = Failing(), Script("claude-haiku-5-5", [])

    def factory(info):
        e = engine(Script("claude-haiku-5-5", []), opus)
        e.writers = lambda name: (haiku, HAIKU) if name == "haiku" else (opus, COMPOSE)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json({**START, "mode": "casual"})
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await ws.send_json({"type": "say", "text": "App question: how do I end?"})   # Opus answers it
        assert await asyncio.to_thread(opus.began.wait, 5)
        await ws.send_json({"type": "prefs", "writer": "haiku"})
        await ws.send_json(out)
        await next_of(ws, "event", seen, kind="ai_out")
        assert hub.live[sid].listener.engine.composer is haiku
        opus.go.set()                                                     # it fails: the app answer tries again
        for _ in range(250):
            if opus.refused or len(opus.reached) > 1:
                break
            await asyncio.sleep(0.02)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    assert (len(opus.reached), opus.refused, haiku.requests) == (1, 1, [])


def test_a_writer_switch_under_a_gate_call_keeps_its_model_on_the_row_and_no_mark(monkeypatch, tmp_path):
    """Follow-up 3: the answer Opus wrote is labelled Opus, and the old call's cache mark is not the new writer's."""
    monkeypatch.setenv(fgate.WRITER_CACHE, "on")
    rig = Rig("both", opus={"can't remember": FACT})
    haiku = Model("claude-haiku-5-5")
    rig.engine.writers = lambda name: (haiku, HAIKU) if name == "haiku" else (rig.opus, COMPOSE)
    first = rig.opus.call

    def switched(request):
        if not rig.opus.requests:
            rig.engine.set_writer("haiku")                                # his switch lands while Opus writes
        return first(request)
    rig.opus.call = switched
    out = rig.play(tmp_path)
    wrote = out.of(trigger="gate", step=fgate.WRITE)
    assert (wrote[0]["model"], wrote[0]["choice"]) == ("claude-opus-5-5", "fact") and len(rig.opus.requests) == 1
    assert {w["model"] for w in wrote[1:]} == {"claude-haiku-5-5"} and haiku.requests
    assert fgate.breakpoints(haiku.requests[0]) == 2                     # not anchored on the Opus call's mark
