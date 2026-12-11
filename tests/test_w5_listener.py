"""Wave 5, the listener: the deciding model reads every request and the composer writes what shows; both read one
append-only conversation; ratings and a stop carry their words, the last rating of an id counting."""
import asyncio
import copy

import pytest

from familiar import canon as fcanon
from familiar import engines
from familiar import listener as fl
from hearth import canon as hcanon

CANON = "---\ncanon: 1\nupdated: 2026-11-30\n---\n\n# I · the voice\n\nv.\n\n# II · the covenant\n\nc.\n\n" \
        "# III · the knowing\n\nk.\n"
DECIDE = fcanon.ListenerConfig(model="claude-haiku-5-5", effort="medium", max_output_tokens=1000)
COMPOSE = fcanon.ListenerConfig(model="claude-opus-5-5", effort="low", max_output_tokens=1000)
USAGE = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


class Script:
    """A backend answering from a list: a string is a reply (with a thinking block of this model's), an Answer is
    returned as it is; when the list runs out, NOTHING."""

    def __init__(self, model: str, replies: list, guarded: bool = False):
        self.model, self.guarded, self.replies, self.requests = model, guarded, list(replies), []

    def call(self, request: dict) -> fl.Answer:
        self.requests.append(copy.deepcopy(request))
        reply = self.replies.pop(0) if self.replies else "NOTHING"
        if isinstance(reply, fl.Answer):
            return reply
        content = [{"type": "thinking", "thinking": f"{self.model} thought", "signature": f"sig-{self.model}"},
                   {"type": "text", "text": reply}]
        return fl.Answer(True, text=reply, content=content, usage=dict(USAGE))


def engine(decide: Script, compose: Script | None = None, compose_for: str = "all") -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                     compose_for=compose_for)


def ask(e: fl.Engine, now: float, said: str = "a note") -> list:
    """One request, started by 50 s of speech (w8: a typed line is always answered; tests/test_w8_answers.py)."""
    async def go() -> list:
        e.heard(now, now + 50.0, said, now)
        await e.poll(now)
        return e.take()
    return asyncio.run(go())


def texts(messages: list[dict]) -> list[str]:
    return [m["content"] if isinstance(m["content"], str) else "".join(b.get("text", "") for b in m["content"])
            for m in messages]


def test_the_composer_writes_what_shows_from_the_same_request():
    decide = Script("claude-haiku-5-5", ['{"kind": "comment", "text": "a draft"}', "NOTHING"])
    compose = Script("claude-opus-5-5", ['{"kind": "fact", "text": "the line that shows"}'])
    e = engine(decide, compose)
    started, reply = ask(e, 0.0)
    assert started == engines.Started(1, "interval") and reply.key == 1
    assert reply.card == {"kind": "fact", "text": "the line that shows"} and reply.held is None
    assert [(r["model"], r["step"], r["trigger"], r["ok"]) for r in reply.rows] == [
        ("claude-haiku-5-5", "decide", "interval", True), ("claude-opus-5-5", "compose", "interval", True)]
    assert all(r["usd"] > 0 and "latency_s" in r for r in reply.rows)
    first, composed = decide.requests[0], compose.requests[0]
    assert (composed["model"], composed["output_config"]) == ("claude-opus-5-5", {"effort": "low"})
    assert composed["messages"] == first["messages"] and composed["system"] == first["system"]
    # the next request replays the composer's reply, thinking included, after the same prefix: append-only
    _, second = ask(e, 200.0)
    msgs = decide.requests[1]["messages"]
    assert texts(msgs[:1]) == texts(first["messages"])
    assert msgs[1] == {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "claude-opus-5-5 thought", "signature": "sig-claude-opus-5-5"},
        {"type": "text", "text": '{"kind": "fact", "text": "the line that shows"}'}]}
    assert second.card is None and second.compose is None and len(compose.requests) == 1   # a pass is decide-only


def test_by_default_the_composer_writes_only_lines_to_speak():
    decide = Script("claude-haiku-5-5", ['{"kind": "comment", "text": "the deciding card"}',
                                         '{"kind": "say", "text": "a draft line"}'])
    compose = Script("claude-opus-5-5", ['{"kind": "say", "text": "the composed line"}'])
    e = engine(decide, compose, compose_for="proposals")
    _, card = ask(e, 0.0)
    assert card.card == {"kind": "comment", "text": "the deciding card"} and card.compose is None
    assert not compose.requests and [r["step"] for r in card.rows] == ["decide"]
    _, said = ask(e, 200.0)
    assert said.proposal == {"text": "the composed line"} and [r["step"] for r in said.rows] == ["decide", "compose"]
    assert compose.requests[0]["messages"] == decide.requests[1]["messages"]


def test_compose_for(monkeypatch):
    monkeypatch.delenv("FAMILIAR_COMPOSE_FOR", raising=False)
    assert fcanon.compose_for() == "proposals"
    monkeypatch.setenv("FAMILIAR_COMPOSE_FOR", "all")
    assert fcanon.compose_for() == "all"
    monkeypatch.setenv("FAMILIAR_COMPOSE_FOR", "cards")
    with pytest.raises(ValueError):
        fcanon.compose_for()


def test_the_composer_may_answer_nothing_and_its_turn_is_kept():
    decide = Script("claude-haiku-5-5", ['{"kind": "say", "text": "shall I?"}'])
    compose = Script("claude-opus-5-5", ["NOTHING"])
    e = engine(decide, compose)
    _, reply = ask(e, 0.0)
    assert reply.card is None and reply.proposal is None and reply.held is None and len(reply.rows) == 2
    assert e.messages[-1]["content"][-1]["text"] == "NOTHING" and e.last_card is None


def test_card_gap_holds_without_calling_the_composer():
    decide = Script("claude-haiku-5-5", ['{"kind": "comment", "text": "one"}', '{"kind": "comment", "text": "two"}'],
                    guarded=True)
    compose = Script("claude-opus-5-5", ['{"kind": "comment", "text": "one, composed"}'])
    e = engine(decide, compose)
    assert ask(e, 0.0)[1].card == {"kind": "comment", "text": "one, composed"}
    _, held = ask(e, 30.0)
    assert held.held == "card_gap" and held.card is None and held.compose is None and len(compose.requests) == 1


def test_a_composer_failure_shows_the_deciding_reply_and_a_refusal_shows_nothing():
    decide = Script("claude-haiku-5-5", ['{"kind": "question", "text": "ask why?"}'] * 2)
    e = engine(decide, Script("claude-opus-5-5", [fl.Answer(False, reason="network")]))
    _, reply = ask(e, 0.0)
    assert reply.card == {"kind": "question", "text": "ask why?"} and reply.compose is None
    refused = fl.Answer(False, usage={**USAGE, "output_tokens": 3}, reason="refusal")
    e = engine(Script("claude-haiku-5-5", ['{"kind": "question", "text": "ask why?"}']),
               Script("claude-opus-5-5", [refused]))
    _, reply = ask(e, 0.0)
    assert reply.card is None and reply.compose is not None and reply.compose["ok"] is False


def test_failures_end_their_request_and_carry_its_lines_forward():
    class Boom:
        model, guarded = "claude-haiku-5-5", False

        def call(self, request):
            raise RuntimeError("socket closed")

    e = engine(Boom())  # type: ignore[arg-type]
    started, reply = ask(e, 0.0, said="keep me")
    assert started.key == reply.key == 1 and reply.error and reply.request is None
    assert e.lines == [(0.0, "keep me")] and e.retry_at == 10.0
    e = engine(Script("claude-haiku-5-5", [fl.Answer(False, reason="ai_out")]))
    _, reply = ask(e, 0.0)
    assert reply.held == "off_record" and reply.error is None and e.retry_at == 0.0


def test_ratings_carry_their_words_and_the_last_one_counts():
    e = engine(Script("claude-haiku-5-5", []))
    e.react("c1", "decent", "phone")
    e.react("c2", "too_technical")
    e.react("c1", "miss", "phone")
    e.react("p3", "stop", "phone")
    e.react("c1", "keep")
    assert e.reacts == ['<atin_reacted id="c2" verdict="too_technical">Too technical</atin_reacted>',
                        '<atin_reacted id="c1" verdict="miss" via="phone">A total miss</atin_reacted>',
                        '<atin_reacted id="p3" verdict="stop" via="phone">'
                        'Stopped while it was being said</atin_reacted>',
                        '<atin_reacted id="c1" verdict="keep"/>']
    frame = fcanon.listening_frame("personal")
    assert all(words in frame for words in fcanon.FEEDBACK.values()) and "hand" not in frame


def test_compose_config(monkeypatch):
    monkeypatch.delenv("FAMILIAR_COMPOSE_MODEL", raising=False)
    monkeypatch.delenv("FAMILIAR_COMPOSE_EFFORT", raising=False)
    assert fcanon.compose_config(DECIDE) == COMPOSE
    monkeypatch.setenv("FAMILIAR_COMPOSE_EFFORT", "high")
    assert fcanon.compose_config(DECIDE).effort == "high"
    for off in ("none", "off", "claude-haiku-5-5"):
        monkeypatch.setenv("FAMILIAR_COMPOSE_MODEL", off)
        assert fcanon.compose_config(DECIDE) is None
    monkeypatch.setenv("FAMILIAR_COMPOSE_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("FAMILIAR_COMPOSE_EFFORT", "loud")
    with pytest.raises(ValueError):
        fcanon.compose_config(DECIDE)


def test_opus_is_priced():
    assert fl.est_usd("claude-opus-5-5", {"input_tokens": 1_000_000, "output_tokens": 0}) == 4.0


def test_the_composer_fails_fast_on_an_overload_and_the_decision_shows(monkeypatch):
    """Review item 8: the composer does not wait out Hearth's 2, 8, 20 s backoff; the deciding reply shows at once."""
    waited = []

    def overloaded(client, request, on_text, *, sleep, **kw):
        sleep(2)                                         # Hearth sleeps before it retries a 529
        waited.append(request["model"])
        raise AssertionError("retried")

    monkeypatch.setattr(fl.hclient, "run_turn", overloaded)
    answer = fl.LiveBackend(object(), "claude-opus-5-5", retry=False).call({"model": "claude-opus-5-5"})
    assert (answer.ok, answer.reason, waited) == (False, "overloaded", [])
    e = engine(Script("claude-haiku-5-5", ['{"kind": "say", "text": "the deciding line"}']),
               Script("claude-opus-5-5", [fl.Answer(False, reason="overloaded")]), compose_for="proposals")
    _, reply = ask(e, 0.0)
    assert reply.proposal == {"text": "the deciding line"} and reply.compose is None


def test_a_react_quotes_what_it_was_about():
    e = engine(Script("claude-haiku-5-5", []))
    about = {"kind": "person", "text": 'Marlow Prentice. Works on "tidal" sensors for the harbor and the river mouth.'}
    e.react("c5", "decent", "phone", about)
    e.react("c5", "too_basic", "phone", about)
    assert e.reacts == ['<atin_reacted id="c5" kind="person" text="Marlow Prentice. Works on \'tidal\' sensors for '
                        'the harbor and the river ..." verdict="too_basic" via="phone">Too entry level</atin_reacted>']
    assert fcanon.react_line("p2", "keep") == '<atin_reacted id="p2" verdict="keep"/>'
