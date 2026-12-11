"""W19 Talk Angle: in a talk, every card writer leans to an insight, an adjacent idea, a counterpoint or a question over
background facts (Atin, Dec 4 morning: "I was looking for insight and additional adjacent ideas or disagreements").
FAMILIAR_TALK_ANGLE off reproduces every request as before; on, only the newest, uncached part of a talk-mode user turn
changes. Every conversation here is synthetic, and no test calls a model."""
import asyncio
import json
from dataclasses import replace

import pytest
from test_w5_listener import CANON, COMPOSE, DECIDE, Script
from test_w14_talks import CONFIG, GREG, PHOS, ByCanon, an_ask, phosphor_canon  # noqa: F401 (a fixture)
from test_w18_deep import deep_engine, hear, looked

from familiar import angle as fangle
from familiar import deep as fdeep
from familiar import gate as fgate
from familiar import jev as fjev
from familiar import listener as fl
from familiar import talks as ft
from hearth import canon as hcanon

LINES = [(0.0, "So the claim tonight is that the harmonic tables are enough."),
         (8.0, "If you have the constituents, you have the tide, at least for this harbor.")]


def switch(monkeypatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(fangle.ENV, raising=False)
    else:
        monkeypatch.setenv(fangle.ENV, value)


def text_of(content) -> str:
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


# --- the switch ---------------------------------------------------------------------------------------------------

def test_the_switch_is_off_in_code_on_in_the_deploy_and_a_bad_value_stops_serve(monkeypatch):
    assert fangle.check() is False and fangle.on() is False
    for value in ("on", "1", "true", "YES"):
        switch(monkeypatch, value)
        assert fangle.check() is True and fangle.on() is True
    for value in ("off", "0", "false", "no", ""):
        switch(monkeypatch, value)
        assert fangle.check() is False and fangle.on() is False
    switch(monkeypatch, "loud")
    with pytest.raises(ValueError, match="FAMILIAR_TALK_ANGLE"):
        ft.check()                                             # serve's start calls it: exit 2
    assert fangle.on() is False                                # a request never fails on it
    with open("scripts/deploy") as f:
        assert 'export FAMILIAR_TALK_ANGLE="${FAMILIAR_TALK_ANGLE:-on}"' in f.read()
    switch(monkeypatch, "on")
    assert fangle.applies("talk") and not fangle.applies("casual") and not fangle.applies(None)


# --- the room's listener ------------------------------------------------------------------------------------------

def listener_request(monkeypatch, value: str | None, mode: str | None) -> dict:
    switch(monkeypatch, value)
    decide = Script("claude-haiku-5-5", ['{"kind": "comment", "text": "Counterpoint: constituents are not storms."}'])
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                  config=DECIDE, backend=decide, room_text="You are at the Harbor Conference.")
    e.set_mode(mode)

    async def go():
        for t, text in LINES:
            e.heard(t, t + 7.5, text, t + 7.5)
        e.heard(16.0, 60.0, "And so the harbor is the test case.", 60.0)
        await e.poll(60.0)
        return e.take()
    replies = asyncio.run(go())
    assert replies[-1].card == {"kind": "comment", "text": "Counterpoint: constituents are not storms."}
    (request,) = decide.requests
    return request


@pytest.mark.parametrize("mode", [None, "casual", "talk"])
def test_off_reproduces_the_listeners_request_and_on_changes_nothing_outside_talk_mode(monkeypatch, mode):
    unset = listener_request(monkeypatch, None, mode)
    assert listener_request(monkeypatch, "off", mode) == unset
    if mode != "talk":
        assert listener_request(monkeypatch, "on", mode) == unset
    assert fangle.LISTENER_NOTE not in text_of(unset["messages"][-1]["content"])


def test_in_talk_mode_the_listeners_newest_turn_ends_with_the_angle_and_nothing_else_moves(monkeypatch):
    off = listener_request(monkeypatch, "off", "talk")
    on = listener_request(monkeypatch, "on", "talk")
    assert on["system"] == off["system"]                       # the canon, cached, as it was
    turn_on, turn_off = text_of(on["messages"][0]["content"]), text_of(off["messages"][0]["content"])
    assert turn_on.endswith(fangle.LISTENER_NOTE) and turn_on.startswith("[familiar: the listening frame]")
    assert turn_on.replace("\n" + fangle.LISTENER_NOTE, "") == turn_off   # only the note is added, after the clock
    for words in ("background fact", "insight", "`Adjacent:`", "`Counterpoint:`", "question for the speaker"):
        assert words in fangle.LISTENER_NOTE
    assert len(fangle.LISTENER_NOTE.split()) < 110             # it rides in every talk-mode turn
    for words in ("Silence stays the default", "a `comment`", "a `question`", "the speaker has it wrong"):
        assert words in fangle.LISTENER_NOTE                   # the rate holds, and the kinds stay the frame's


def session(monkeypatch, value: str | None, steps: list[str]) -> list[dict]:
    """One engine through `steps` (a mode for one request in it, or `reset` for a fresh conversation); its requests."""
    switch(monkeypatch, value)
    decide = Script("claude-haiku-5-5", [])
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                  config=DECIDE, backend=decide, room_text="You are at the Harbor Conference.")

    async def ask(now: float, said: str) -> None:
        e.heard(now, now + 50.0, said, now)
        await e.poll(now)
        e.take()
    for i, step in enumerate(steps):
        if step == "reset":
            e.reset("size")
        else:
            e.set_mode(step)
            asyncio.run(ask(60.0 * (i + 1), f"line {i}"))
    return decide.requests


def newest(request: dict) -> str:
    return text_of(request["messages"][-1]["content"])


def without(request: dict, *texts: str) -> str:
    """The whole request as JSON, each of `texts` (with the newline before it) taken out wherever it stands."""
    out = json.dumps(request)
    for t in texts:
        out = out.replace(json.dumps("\n" + t)[1:-1], "")
    return out


STEPS = ["talk", "casual", "casual", "talk", "casual", "reset", "casual", "casual"]


def test_after_end_each_turn_says_the_talk_is_over_until_the_conversation_resets(monkeypatch):
    """(Astra 1, the Merge Captain's review of d22ee0eb) The talk-mode note rides in the kept conversation: after
    END, each turn says the talk is over while one stands there, and stops once a fresh conversation holds none."""
    talk, after, again, talk2, after2, fresh, later = session(monkeypatch, "on", STEPS)
    assert newest(talk).endswith(fangle.LISTENER_NOTE) and fangle.LISTENER_EXIT not in json.dumps(talk)
    for r in (after, again, after2):                           # casual, with a talk note above in the conversation
        assert newest(r).endswith(fangle.LISTENER_EXIT) and fangle.LISTENER_NOTE not in newest(r)
        assert fangle.noted(r["messages"][:-1])
    assert newest(talk2).endswith(fangle.LISTENER_NOTE)        # never in talk mode, an exit line above or not
    assert fangle.LISTENER_EXIT not in newest(talk2) and fangle.LISTENER_EXIT in json.dumps(talk2)
    assert len(fresh["messages"]) == 1 and len(later["messages"]) == 3   # after the reset: no talk note, no line
    for r in (fresh, later):
        assert fangle.LISTENER_EXIT not in json.dumps(r) and fangle.LISTENER_NOTE not in json.dumps(r)
    assert "\n" + fangle.LISTENER_EXIT in newest(again)        # in the note's place, on a line of its own
    assert len(fangle.LISTENER_EXIT.split()) < 30


def test_off_the_session_is_as_before_and_on_adds_only_the_notes_and_the_exit_line(monkeypatch):
    unset = session(monkeypatch, None, STEPS)
    assert session(monkeypatch, "off", STEPS) == unset         # byte for byte, every request
    assert not any(fangle.LISTENER_NOTE in json.dumps(r) or fangle.LISTENER_EXIT in json.dumps(r) for r in unset)
    on = session(monkeypatch, "on", STEPS)
    for a, b in zip(unset, on, strict=True):
        assert a["system"] == b["system"]                      # the canon, cached, as it was
        assert without(b, fangle.LISTENER_NOTE, fangle.LISTENER_EXIT) == json.dumps(a)
    casual = ["casual", "casual", "reset", "casual"]           # a day with no talk: on is off
    assert session(monkeypatch, "on", casual) == session(monkeypatch, "off", casual)


def test_the_frame_is_one_text_in_either_mode_so_the_cached_prefix_holds(monkeypatch):
    """The first turn's frame (cached for every later request) never says the mode: the angle is in each turn's note,
    so a switch to talk mode and back keeps the conversation's cached prefix."""
    switch(monkeypatch, "on")
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                  config=DECIDE, backend=Script("claude-haiku-5-5", []), room_text="You are here.")
    e.set_mode("talk")
    talk = asyncio.run(e._turn([(0.0, "hello")], [], [], 5.0))
    e.messages = []
    e.set_mode("casual")
    casual = asyncio.run(e._turn([(0.0, "hello")], [], [], 5.0))
    assert talk == casual + "\n" + fangle.LISTENER_NOTE


# --- the gate's writer --------------------------------------------------------------------------------------------

def gated(monkeypatch, value: str | None, mode: str | None, messages: list[dict] | None = None) -> str:
    switch(monkeypatch, value)
    e = fgate.GatedEngine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private",
                          agent="gregorovich", config=DECIDE, backend=Script("claude-haiku-5-5", []),
                          composer=Script("claude-opus-5-5", []), compose_config=COMPOSE)
    e.set_mode(mode)
    e.messages = list(messages or [])
    e.asking = fgate.Open(at=0.0, look=fjev.Look(ok=True, choice="open_question"), audio_end=12.0)
    return e._note(30.0)


def test_the_gates_writer_is_told_the_talk_is_over_while_a_talk_note_stands_in_the_conversation(monkeypatch):
    """The writer reads the room's conversation, the gate's talk line included: its note carries the exit line too,
    before the gate's own, and only where the listener's would."""
    talked = [{"role": "user", "content": f"[00:10] a line\n\n[now 00:20]\n{fangle.LISTENER_NOTE}\n\n"
                                          f"{fgate.gate_note('open_question')}\n{fangle.GATE_TALK}"},
              {"role": "assistant", "content": [{"type": "text", "text": "NOTHING"}]}]
    before = gated(monkeypatch, None, "casual", talked)
    assert gated(monkeypatch, "off", "casual", talked) == before
    on = gated(monkeypatch, "on", "casual", talked)
    assert on == before.replace("\n\n" + fgate.gate_note("open_question"),
                                f"\n{fangle.LISTENER_EXIT}\n\n{fgate.gate_note('open_question')}")
    assert fangle.GATE_TALK not in on and fangle.LISTENER_NOTE not in on
    assert gated(monkeypatch, "on", "casual", talked[:0]) == gated(monkeypatch, None, "casual")   # a fresh one
    only_gate = [{"role": "user", "content": [{"type": "text", "text": fangle.GATE_TALK}]}]
    assert fangle.LISTENER_EXIT in gated(monkeypatch, "on", "casual", only_gate)
    assert fangle.LISTENER_EXIT not in gated(monkeypatch, "on", "talk", talked)


def test_the_gate_note_gains_one_line_in_talk_mode_and_is_as_before_otherwise(monkeypatch):
    before = gated(monkeypatch, None, "talk")
    assert before.endswith(fgate.gate_note("open_question")) and fangle.GATE_TALK not in before
    assert gated(monkeypatch, "off", "talk") == before
    assert gated(monkeypatch, "on", "casual") == gated(monkeypatch, None, "casual")
    on = gated(monkeypatch, "on", "talk")
    assert on.endswith(fgate.gate_note("open_question") + "\n" + fangle.GATE_TALK)
    assert fangle.LISTENER_NOTE in on and on.index(fangle.LISTENER_NOTE) < on.index("a fast first reader")
    assert on.replace("\n" + fangle.GATE_TALK, "").replace("\n" + fangle.LISTENER_NOTE, "") == before


# --- the talk card ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("agent", ["gregorovich", "phosphor"])
def test_the_talk_cards_frame_carries_the_angle_after_its_ask_only_when_on(monkeypatch, agent):
    before = ft.frame(an_ask(), agent, "the Harbor Conference")
    switch(monkeypatch, "off")
    assert ft.frame(an_ask(), agent, "the Harbor Conference") == before
    switch(monkeypatch, "on")
    on = ft.frame(an_ask(), agent, "the Harbor Conference")
    assert f"{ft.ASKS[agent]}\n\n{fangle.TALK_CARD}\n\nIf what was heard" in on
    assert on.replace(f"\n\n{fangle.TALK_CARD}", "") == before
    for words in ("background fact", "insight", "adjacent idea", "counterpoint"):
        assert words in fangle.TALK_CARD


@pytest.mark.parametrize("agent", ["gregorovich", "phosphor"])
def test_a_chatham_talks_card_is_not_invited_to_name_a_talk_or_person_at_the_event(monkeypatch, agent):
    """(T5, the Merge Captain's review of d22ee0eb) A card told to name no one is not asked for another talk or
    person at this event as its adjacent idea; every other word of the angle is the same."""
    chatham = replace(an_ask(), chatham=True)
    before = ft.frame(chatham, agent, "the Harbor Conference")
    assert ft.CHATHAM_WORDS in before
    switch(monkeypatch, "on")
    on = ft.frame(chatham, agent, "the Harbor Conference")
    assert f"{ft.ASKS[agent]}\n\n{fangle.TALK_CARD_CHATHAM}\n\nIf what was heard" in on
    assert on.replace(f"\n\n{fangle.TALK_CARD_CHATHAM}", "") == before
    assert "at this event" not in fangle.TALK_CARD_CHATHAM and "at this event" in fangle.TALK_CARD
    assert fangle.TALK_CARD_CHATHAM.replace(fangle.ADJACENT_CHATHAM, fangle.ADJACENT) == fangle.TALK_CARD
    for words in ("background fact", "insight", "adjacent idea (a related idea from another field or another "
                  "thinker)", "counterpoint"):
        assert words in fangle.TALK_CARD_CHATHAM
    assert fangle.talk_card(False) == fangle.TALK_CARD and fangle.talk_card(True) == fangle.TALK_CARD_CHATHAM
    assert fangle.TALK_CARD in ft.frame(an_ask(), agent, "the Harbor Conference")   # an open talk: as it was


def test_the_talk_cards_requests_keep_their_canons_and_their_cache(monkeypatch, synthetic_canon):
    def requests(value):
        switch(monkeypatch, value)
        backend = ByCanon({"A test voice.": GREG, "A second test voice.": PHOS})
        asyncio.run(ft.Writer(backend, CONFIG, "the Harbor Conference").write(an_ask(), 15))
        return sorted(backend.requests, key=lambda r: text_of(r["system"]))
    off, on = requests("off"), requests("on")
    for a, b in zip(off, on, strict=True):
        assert a["system"] == b["system"]                      # the canon verbatim, its breakpoint as it was
        assert all("cache_control" not in blk for m in b["messages"] if isinstance(m["content"], list)
                   for blk in m["content"])
        assert text_of(b["messages"][0]["content"]).replace(f"\n\n{fangle.TALK_CARD}", "") == \
            text_of(a["messages"][0]["content"])


# --- the deeper look ----------------------------------------------------------------------------------------------

def deep_request(monkeypatch, value: str | None, mode: str | None) -> dict:
    switch(monkeypatch, value)
    e, look = deep_engine(mode=mode)
    hear(e)
    looked(e, 30.0)
    (request,) = look.requests
    return request


@pytest.mark.parametrize("mode", [None, "casual", "talk"])
def test_off_reproduces_the_looks_request_and_on_changes_nothing_outside_talk_mode(monkeypatch, mode):
    unset = deep_request(monkeypatch, None, mode)
    assert deep_request(monkeypatch, "off", mode) == unset
    assert text_of(unset["messages"][0]["content"][1]["text"]).endswith(fdeep.ASK)
    if mode != "talk":
        assert deep_request(monkeypatch, "on", mode) == unset


def test_in_talk_mode_the_looks_ask_leans_to_the_angles_and_its_cached_block_is_unchanged(monkeypatch):
    off = deep_request(monkeypatch, "off", "talk")
    on = deep_request(monkeypatch, "on", "talk")
    assert on["system"] == off["system"]
    (stable_on, volatile_on), (stable_off, volatile_off) = on["messages"][0]["content"], off["messages"][0]["content"]
    assert stable_on == stable_off and stable_on["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "cache_control" not in volatile_on
    assert volatile_on["text"].endswith(fangle.DEEP_ASK)
    assert volatile_on["text"][:-len(fangle.DEEP_ASK)] == volatile_off["text"][:-len(fdeep.ASK)]
    assert fdeep.ask("talk") == fangle.DEEP_ASK and fdeep.ask("casual") == fdeep.ASK
    for words in ("background fact", "insight", "`Adjacent:`", "`Counterpoint:`", "facet `point`", "facet `question`"):
        assert words in fangle.DEEP_ASK                        # the facets stay the frame's
    assert fdeep.read('{"facet": "point", "text": "Counterpoint: the surge record covers one coast."}')[0] == (
        "point", "comment", "Counterpoint: the surge record covers one coast.")
