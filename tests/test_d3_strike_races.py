"""(d3; Astra's review of the strike stack, items 1 and 5) What can race a strike. A request under way when a span is
struck makes no call after it, so nothing it built goes out (its composer, a direct question's two calls), and its
reply is held; a request built after it from lines read before it carries none of the span's lines; and a digest kept
while a strike runs keeps nothing of what it read from the span. Every line is made up; stub models, no network."""
import asyncio
import contextlib
import datetime as dt
import json
import threading
import time
from pathlib import Path

from test_w5_listener import Script, engine

from familiar import conversations as fconv
from familiar import listener as fl
from familiar import strike as fstrike
from familiar import wake

FERRY = (2.0, "The ferry timetable changed in the spring.")
LAMP = (30.0, "My cousin smuggled a brass lamp across the border.")
SPAN = (20.0, 80.0)                                       # the lamp's line is in it, the ferry's is not
COMMENT = '{"kind": "comment", "text": "Ask how the lamp got through."}'
FACT = '{"kind": "fact", "text": "Customs once taxed every lamp at that border."}'
ASK = wake.Direct("gregorovich", "what should I ask her next?", "Hey GregorOvich, what should I ask her next?",
                  lines=(FERRY, LAMP))


class Paused(Script):
    """A backend whose first call stays with the model until the test lets it go."""

    def __init__(self, model: str, replies: list) -> None:
        super().__init__(model, replies)
        self.asked, self.go = threading.Event(), threading.Event()

    def call(self, request: dict) -> fl.Answer:
        if not self.asked.is_set():
            self.asked.set()
            self.go.wait(5)
        return super().call(request)


def sent(*backends: Script) -> str:
    return json.dumps([r for b in backends for r in b.requests])


async def until(flag: threading.Event) -> None:
    for _ in range(500):
        if flag.is_set():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("never reached")


def heard_both(e: fl.Engine) -> None:
    e.heard(FERRY[0], 5.0, FERRY[1], 0.0)
    e.heard(LAMP[0], 80.0, LAMP[1], 0.0)                  # 53 s of speech in all: an interval's request


def test_a_request_under_way_at_a_strike_sends_its_composer_nothing_and_shows_nothing():
    """The deciding call has the lamp when the span is struck; it answers after, and its reply would go to the
    composer with the same lines (and the conversation before the strike). No call is made: the reply is held."""
    decide, compose = Paused("claude-haiku-5-5", [COMMENT]), Script("claude-opus-5-5", [FACT])
    e = engine(decide, compose)                           # the composer writes every card

    async def go() -> tuple[list, list]:
        heard_both(e)
        task = e.poll(100.0)
        await until(decide.asked)
        e.strike(*SPAN)                                   # his tap on STRIKE, while the model has it
        decide.go.set()
        await task
        first = e.take()
        e.heard(90.0, 140.0, "The harbour opened at noon.", 0.0)
        await e.poll(300.0)
        return first, e.take()
    (_, reply), (_, later) = asyncio.run(go())
    assert "brass lamp" in json.dumps(decide.requests[0])  # sent before the strike: beyond reach
    assert compose.requests == []                         # built after the strike: never sent
    assert reply.held == "struck" and reply.card is None and reply.proposal is None and reply.unshown == ()
    assert reply.request is not None and reply.request["usd"] > 0   # its numbers and spend stay
    assert "brass lamp" not in json.dumps(decide.requests[1:]) and "harbour" in json.dumps(decide.requests[1])
    assert later.held is None


def test_a_request_whose_first_call_is_built_after_a_strike_sends_nothing_and_its_other_lines_go_on():
    """The span is struck while the request reads the programme, before its first call is built from the lines it
    took: that call is never made, and the lines outside the span go to the next request, at once."""
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    reading, go_on = threading.Event(), threading.Event()
    programme = e._programme

    def slow():
        reading.set()
        go_on.wait(5)
        return programme()
    e._programme = slow

    async def go() -> tuple[list, list]:
        heard_both(e)
        task = e.poll(100.0)
        await until(reading)
        e.strike(*SPAN)
        go_on.set()
        await task
        first = e.take()
        await e.poll(101.0)
        return first, e.take()
    (_, reply), (_, later) = asyncio.run(go())
    assert reply.held == "struck" and reply.request is None
    assert len(decide.requests) == 1 and later.request is not None   # only the next request's call was made
    assert FERRY[1] in sent(decide) and "brass lamp" not in sent(decide)


def test_a_direct_question_under_way_at_a_strike_asks_neither_model(monkeypatch):
    programme = wake.programme_text
    reading, go_on = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        reading.set()
        go_on.wait(5)
        return programme(*args, **kwargs)
    monkeypatch.setattr(wake, "programme_text", slow)
    decide, compose = Script("claude-haiku-5-5", [COMMENT]), Script("claude-opus-5-5", [FACT])
    e = engine(decide, compose)

    async def go() -> list:
        e.direct(ASK)
        e.poll(0.0)
        await until(reading)
        e.strike(*SPAN)
        go_on.set()
        return await e.drain()
    _, reply = asyncio.run(go())
    assert decide.requests == [] and compose.requests == []
    assert reply.held == "struck" and reply.card is None and reply.typed == () and reply.unshown == ()


def test_a_direct_question_asked_after_a_strike_carries_none_of_its_lines_from_before():
    """Its lines were read when it was said (held while he was off the record, say), the span struck before it is
    asked: both calls carry the ferry and not the lamp."""
    decide, compose = Script("claude-haiku-5-5", [COMMENT]), Script("claude-opus-5-5", [FACT])
    e = engine(decide, compose)
    e.strike(*SPAN)

    async def go() -> list:
        e.direct(ASK)
        e.poll(0.0)
        return await e.drain()
    asyncio.run(go())
    assert decide.requests and compose.requests
    assert FERRY[1] in sent(decide, compose) and "brass lamp" not in sent(decide, compose)


def test_a_more_carries_none_of_the_lines_it_was_handed_from_a_span_struck():
    backend = Script("claude-haiku-5-5", ["The timetable moved the first sailing to six."])
    e = engine(backend)
    e.strike(*SPAN)
    got = asyncio.run(e.more({"id": "c1", "kind": "fact", "text": "The ferry changed."}, [FERRY, LAMP]))
    assert got.text and FERRY[1] in sent(backend) and "brass lamp" not in sent(backend)


# --- the digest (item 5) ---------------------------------------------------------------------------------------------

T0 = dt.datetime(2026, 12, 6, 13, 0, 0).astimezone()


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def a_session(folder: Path, monkeypatch) -> dict:
    """Two lines, the lamp's in the span, and a digest that read both (its conversation rests on the lamp)."""
    monkeypatch.setenv("FAMILIAR_STRIKE", "on")
    monkeypatch.setattr(fconv, "write_markdown", lambda folder: None)
    # the digest's own reader (`views`, tested on its own): the conversation resting on the struck line goes
    monkeypatch.setattr(fconv, "views", lambda folder: [{**r, "conversations": []} for r in fconv.rows(folder)])
    (folder / "transcript.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        {"type": "transcript", "id": "t1", "text": FERRY[1], "audio_start": 2.0, "audio_end": 5.0, "final": True,
         "emitted_at": at(5)},
        {"type": "transcript", "id": "t2", "text": LAMP[1], "audio_start": 30.0, "audio_end": 34.0, "final": True,
         "emitted_at": at(35)}]))
    return {"row": "digest", "n": 1, "read": [at(5), at(35)], "card_id": "digest-s1-1", "ok": True,
            "text": "A cousin and a brass lamp.", "reply": "The cousin smuggled a brass lamp.",
            "conversations": [{"title": "A cousin and a brass lamp", "from": at(5), "to": at(35)}]}


def test_a_digest_kept_as_a_strike_lands_keeps_nothing_of_the_span(tmp_path, monkeypatch):
    """The digest checks the transcript under digest.jsonl's lock and passes (the lamp is there); the strike lands
    before it appends (the first digest: no row yet for the strike to find). The strike waits for the lock and finds
    the row once it is in: nothing of the lamp stays."""
    record = a_session(tmp_path, monkeypatch)
    check, lock = fconv.struck_under, fconv._locked
    waiting = threading.Event()
    striking = threading.Thread(target=fstrike.strike_folder, args=(tmp_path, *SPAN, T0 + dt.timedelta(seconds=20)),
                                daemon=True)

    @contextlib.contextmanager
    def strikes_lock(folder, *wait):
        waiting.set()                                     # the strike's turn at digest.jsonl's lock
        with lock(folder, *wait):
            yield

    def checked(folder, r):
        passed = check(folder, r)                         # the transcript as it stood: nothing struck yet
        monkeypatch.setattr(fconv, "_locked", strikes_lock)
        striking.start()                                  # STRIKE, between the check and the append
        deadline = time.monotonic() + 10
        while not waiting.is_set() and striking.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        return passed
    monkeypatch.setattr(fconv, "struck_under", checked)
    fconv.keep(tmp_path, fconv.Written(record, {"model": "claude-opus-5-5", "usd": 0.03, "card_id": "digest-s1-1"}))
    striking.join(10)
    assert not striking.is_alive()
    assert [r["id"] for r in rows(tmp_path / "transcript.jsonl")] == ["t1"]
    [kept] = rows(tmp_path / fconv.FILE)
    assert kept["conversations"] == [] and kept["read"] == [at(5)] and kept["strike"] is True
    assert b"lamp" not in (tmp_path / fconv.FILE).read_bytes()


def test_a_strike_with_no_digest_yet_makes_none_and_a_digest_kept_after_it_is_kept_nowhere(tmp_path, monkeypatch):
    record = a_session(tmp_path, monkeypatch)
    got = fstrike.strike_folder(tmp_path, *SPAN, T0 + dt.timedelta(seconds=20))
    assert got.lines == ["t2"] and not (tmp_path / fconv.FILE).exists()
    fconv.keep(tmp_path, fconv.Written(record, {"model": "claude-opus-5-5", "usd": 0.03, "card_id": "digest-s1-1"}))
    assert rows(tmp_path / fconv.FILE) == [] and record["struck"] is True
    assert [r["usd"] for r in rows(tmp_path / "requests.jsonl")] == [0.03]   # paid: its row stays
