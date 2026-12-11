"""(w19) The writer's cache at a gate. With FAMILIAR_WRITER_CACHE on, every writer request after the first carries one
more cache breakpoint, on the user turn where the one before it put its last, so it reads the conversation up to there
from the cache and writes only what came after; off, every request is today's. Scripted models, no network."""
import asyncio
import json

import pytest
from test_w13_gate import QUICK_FACT, TALK, Rig, dossier_folder

from familiar import gate
from familiar import listener as fl

HOUR = {"type": "ephemeral", "ttl": "1h"}


def run(monkeypatch, tmp_path, on: bool, *, mode: str = "talk", research: bool = False, build=None) -> Rig:
    """The hallway talk in `both` (the deploy's): Jev opens three gates, and the deciding model's own pauses fall
    between them, in the one conversation the writer reads. Both models answer NOTHING, so no card spacing holds a
    gate back."""
    if on:
        monkeypatch.setenv(gate.WRITER_CACHE, "on")
    else:
        monkeypatch.delenv(gate.WRITER_CACHE, raising=False)
    if build is not None:
        monkeypatch.setattr(gate.GatedEngine, "_build", build)
    tmp_path.mkdir(parents=True, exist_ok=True)
    rig = Rig("both", research=dossier_folder(tmp_path) if research else None)
    rig.play(tmp_path / "session", mode=mode)
    return rig


def dumps(requests: list[dict]) -> list[str]:
    return [json.dumps(r, sort_keys=True) for r in requests]


def last_user(request: dict) -> int:
    return max(i for i, m in enumerate(request["messages"]) if m["role"] == "user")


def plain(messages: list[dict]) -> list[dict]:
    """Messages as the model reads them: no cache breakpoints, a string turn as its one text block."""
    out = []
    for m in messages:
        content = m["content"]
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else [
            {k: v for k, v in b.items() if k != "cache_control"} for b in content]
        out.append({**m, "content": blocks})
    return out


def test_with_the_switch_off_every_request_is_todays(monkeypatch, tmp_path):
    off = run(monkeypatch, tmp_path / "off", False)
    # main's GatedEngine had no `_build` of its own: the listener's is today's request
    today = run(monkeypatch, tmp_path / "today", False, build=fl.Engine._build)
    assert len(off.opus.requests) >= 3
    assert dumps(off.opus.requests) == dumps(today.opus.requests)
    assert dumps(off.haiku.requests) == dumps(today.haiku.requests)
    assert all(gate.breakpoints(r) == 2 for r in off.opus.requests)   # the canon, and the newest turn
    assert off.engine.writer_mark == []


@pytest.mark.parametrize("mode, research", [("talk", False), ("casual", True)])
def test_with_the_switch_on_each_writer_request_reads_up_to_the_one_before(monkeypatch, tmp_path, mode, research):
    # casual with research: the writer goes through the composer's loop, free to look things up (last night's path)
    rig = run(monkeypatch, tmp_path, True, mode=mode, research=research)
    wrote = rig.opus.requests
    assert len(wrote) >= 3
    assert gate.breakpoints(wrote[0]) == 2                # the first has nothing of its own to read yet
    for before, now in zip(wrote, wrote[1:], strict=False):
        at = last_user(before)                            # where the request before put its last breakpoint
        assert gate.breakpoints(now) == 3                 # the canon, that turn, and the newest turn
        assert now["messages"][at]["content"][-1]["cache_control"] == HOUR
        assert now["messages"][last_user(now)]["content"][-1]["cache_control"] == HOUR
        # the prefix it reads is the one the request before wrote, byte for byte as the model reads it
        assert now["system"] == before["system"]
        assert plain(now["messages"][:at + 1]) == plain(before["messages"][:at + 1])
        assert {k: v for k, v in now.items() if k not in ("messages", "system")} == {
            k: v for k, v in before.items() if k not in ("messages", "system")}
    # the deciding model's own turns lie between at least one pair: the reach the API's 20-block lookback lacks
    assert any(last_user(now) > last_user(before) + 2 for before, now in zip(wrote, wrote[1:], strict=False))


def test_a_writer_that_stands_aside_for_the_quick_card_keeps_its_anchor(monkeypatch, tmp_path):
    # (w22 D1) the writer says NOTHING and the quick card shows: the gate's turn is kept as the writer read it
    monkeypatch.setenv(gate.WRITER_CACHE, "on")
    rig = Rig("both", haiku={"fast first reader marked": QUICK_FACT})
    out = rig.play(tmp_path, talk=[(s * 3, e * 3, t) for s, e, t in TALK], mode="talk")   # past the card spacing
    wrote = rig.opus.requests
    assert out.cards and len(wrote) >= 3
    for before, now in zip(wrote, wrote[1:], strict=False):
        at = last_user(before)
        assert gate.breakpoints(now) == 3
        assert plain(now["messages"][:at + 1]) == plain(before["messages"][:at + 1])


def test_with_the_switch_on_only_the_writers_breakpoints_change(monkeypatch, tmp_path):
    off = run(monkeypatch, tmp_path / "off", False, mode="casual", research=True)
    on = run(monkeypatch, tmp_path / "on", True, mode="casual", research=True)
    # the quick call and the deciding model's own requests are today's, byte for byte
    assert dumps(on.haiku.requests) == dumps(off.haiku.requests)
    # the writer reads the same text in the same order: only where its cache breakpoints sit differs
    assert len(on.opus.requests) == len(off.opus.requests)
    for a, b in zip(on.opus.requests, off.opus.requests, strict=True):
        assert plain(a["messages"]) == plain(b["messages"]) and a["system"] == b["system"]
    assert on.engine.messages == off.engine.messages      # and the conversation it leaves is the same


def test_a_turn_rewritten_since_or_a_call_that_never_reached_the_model_leaves_no_anchor(monkeypatch):
    monkeypatch.setenv(gate.WRITER_CACHE, "on")
    engine = Rig("both").engine
    talk = [{"role": "user", "content": "[00:21] a"}, {"role": "assistant", "content": [{"type": "text", "text": "x"}]},
            {"role": "user", "content": "[00:40] b"}]
    first = [dict(m) for m in talk]

    async def answered():
        return fl.Answer(True, text="NOTHING"), [{"usd": 0.0}], []

    async def unreached():
        return fl.Answer(False, reason="network"), [], []

    asyncio.run(engine._cached(talk[:1], unreached()))
    assert engine.writer_mark == [] and engine.writing is False
    asyncio.run(engine._cached(talk[:1], answered()))
    assert engine.writer_mark == talk[:1]
    engine.writing = True
    anchored = engine._build(talk, engine.writer_config, "decide")
    assert gate.breakpoints(anchored) == 3 and anchored["messages"][0]["content"][-1]["cache_control"] == HOUR
    assert talk == first                                  # the engine's conversation is never written to
    # a turn rewritten since (a line claimed, a name taken back) or a fresh conversation: today's request
    assert gate.breakpoints(engine._build([dict(talk[0]), *talk[1:]], engine.writer_config, "decide")) == 2
    # the quick call is never anchored, nor anything outside the writer's call
    assert gate.breakpoints(engine._build(talk, engine.quick_config, "decide")) == 2
    engine.writing = False
    assert gate.breakpoints(engine._build(talk, engine.writer_config, "decide")) == 2


def test_anchored_adds_one_breakpoint_on_a_user_turn_and_never_a_fifth():
    request = {"system": [{"type": "text", "text": "canon", "cache_control": HOUR}],
               "messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "x"},
                            {"role": "user", "content": [{"type": "text", "text": "b", "cache_control": HOUR}]}]}
    out = gate.anchored(request, 0)
    assert out["messages"][0] == {"role": "user", "content": [{"type": "text", "text": "a", "cache_control": HOUR}]}
    assert request["messages"][0] == {"role": "user", "content": "a"} and gate.breakpoints(out) == 3
    assert gate.anchored(request, 1) is request and gate.anchored(request, 9) is request
    assert gate.anchored(request, None) is request
    assert gate.anchored(request, 2) is request           # already one there
    full = {**request, "system": [*request["system"], {"type": "text", "text": "s", "cache_control": HOUR},
                                  {"type": "text", "text": "t", "cache_control": HOUR}]}
    assert gate.anchored(full, 0) is full                 # the API takes four at most
