"""W14 Energy: the room's energy, a level and a word every few minutes of talk, and his more or less."""
import array
import asyncio
import json
import math
import threading
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import energy, engines, server
from familiar.protocol import pack_frame

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}
RATE = 16000


@pytest.fixture(autouse=True)
def quick_settle(monkeypatch):
    """A burst sent in-process waits out a 0.3 s settle here, not the server's 2 s."""
    monkeypatch.setattr(server, "ENERGY_SETTLE_S", 0.3)
    monkeypatch.setattr(server, "ENERGY_RATE_WINDOW_S", 1.0)
    monkeypatch.setattr(server, "ENERGY_GAP_S", 0.3)


# --- reading a model's reply ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, want", [
    ('{"level": 6, "word": "lively"}', (6.0, "lively")),
    ('Here it is: {"level": "7", "word": "Tense"} done', (7.0, "tense")),
    ('{"level": 11, "word": "lively"} {"level": 2, "word": "hushed"}', (2.0, "hushed")),
    ('{"level": 6.5, "word": "lively"}', None),
    ('{"level": 0, "word": "calm"}', None),
    ('{"level": 5, "word": "sleepy"}', None),
    ('{"level": true, "word": "calm"}', None),
    ("NOTHING", None),
    ("", None),
])
def test_parse(text, want):
    assert energy.parse(text) == want


def test_the_request_is_a_sensor_not_the_agent():
    w = energy.Window(0, 180, ((0.0, 4.0, "hello there everyone"),), {"wpm": 120, "words": 3})
    body = energy.request("claude-haiku-5-5", w, "the Harbor Conference")
    assert "system" not in body                                   # no canon, no system prompt of our own
    assert body["thinking"] == {"type": "disabled"} and body["output_config"]["effort"] == "low"
    text = body["messages"][0]["content"][0]["text"]
    assert "hello there everyone" in text and "the Harbor Conference" in text and "120 words a minute" in text
    for word in energy.WORDS:
        assert f"- {word}:" in text
    assert max(len(w) for w in energy.WORDS) <= 8                 # the phone's fixed width


# --- his scale --------------------------------------------------------------------------------------------------

def answer(scale, rid, raw, shown, feedback, by="claude-haiku-5-5", sid="s1"):
    scale.answer({"session_id": sid, "reading_id": rid, "by": by, "raw": raw, "shown": shown, "feedback": feedback})


def test_scale_learns_his_scale(tmp_path):
    path = tmp_path / "personal" / "energy" / "scale.jsonl"
    scale = energy.Scale(path)
    assert scale.offset("claude-haiku-5-5") == 0.0
    answer(scale, "en1", 5, 5, "more")                            # it said 5; he says more: the room was a 6
    assert scale.offset("claude-haiku-5-5") == 1.0
    assert scale.shown(5, "claude-haiku-5-5") == (6, 1.0)
    answer(scale, "en2", 5, 6, "less")                            # shown 6 from raw 5; less: a 5, offset 0
    assert scale.offset("claude-haiku-5-5") == 0.5
    answer(scale, "en2", 5, 6, "right")                           # his newest answer to a reading is the one counted
    assert scale.offset("claude-haiku-5-5") == 1.0
    assert scale.offset("jev") == 0.0                             # per reader
    assert energy.Scale(path).offset("claude-haiku-5-5") == 1.0  # kept across sessions and restarts
    assert scale.shown(9.6, "claude-haiku-5-5") == (10, 1.0)      # never past 10


def test_scale_is_bounded_and_counts_only_the_newest(tmp_path):
    scale = energy.Scale(tmp_path / "scale.jsonl")
    for i in range(30):
        answer(scale, f"en{i}", 1, 10, "more")                    # a run of nonsense answers
    assert scale.offset("claude-haiku-5-5") == energy.OFFSET_MAX
    for i in range(energy.SCALE_N):
        answer(scale, f"x{i}", 5, 5, "right")
    assert scale.offset("claude-haiku-5-5") == 0.0                # the newest SCALE_N answers only


# --- signals ----------------------------------------------------------------------------------------------------

def tone(seconds: float, amplitude: int) -> bytes:
    n = int(seconds * RATE)
    return array.array("h", (int(amplitude * math.sin(2 * math.pi * 220 * i / RATE)) for i in range(n))).tobytes()


def test_audio_signals():
    quiet = tone(5, 30)
    loud = tone(5, 8000)
    half = energy.audio_signals(quiet + loud, RATE)
    assert 0.45 <= half["sounding"] <= 0.55
    assert -16 < half["loudness_db"] < -14.5                      # a sine at 8000 of 32768: -15.3 dBFS
    assert half["range_db"] > 30
    assert energy.audio_signals(b"", RATE) == {}
    assert energy.audio_signals(bytes(RATE * 2), RATE)["loudness_db"] == energy.FLOOR_DB


def test_text_signals():
    lines = ((0.0, 4.0, "So what do you think? (laughter)"), (10.0, 12.0, "Haha yes, applause please"))
    s = energy.text_signals(lines, 60.0)
    assert s == {"words": 10, "wpm": 10, "laughter": 2, "applause": 1, "questions": 1, "longest_gap_s": 6.0}
    text = energy.signals_text({**s, "loudness_db": -30.2, "vs_usual_db": -3.0, "sounding": 0.5, "range_db": 20})
    assert "10 words a minute" in text and "3 dB below this session's usual" in text and "50% of the time" in text


# --- when a reading is due ---------------------------------------------------------------------------------------

def meter(tmp_path, **cfg):
    audio = tmp_path / "audio.pcm"
    audio.write_bytes(b"")
    c = energy.Config(**{"every_s": 60, "window_s": 60, "min_words": 10, **cfg})
    return energy.Meter(energy.FakeReader(), None, energy.Scale(tmp_path / "scale.jsonl"), c, RATE, audio)


def test_due_by_session_audio_and_words(tmp_path):
    m = meter(tmp_path)
    for t in range(0, 58, 2):
        m.heard(t, t + 2, "one two three")
        assert m.due() is None                                    # under 60 s of audio
    m.heard(58, 60, "one two three")
    w = m.due()
    assert w is not None and (w.start, w.end) == (0, 60) and w.words == 90
    assert m.due() is None                                        # begun: the next is 60 s on
    m.heard(118, 120, "too few words")                            # 60 s on, but the window holds 3 words
    assert m.due() is None
    m.heard(121, 125, "and now there are many more words than ten in it")
    assert m.due() is not None


def test_spend_ceiling(tmp_path):
    m = meter(tmp_path, max_usd_hour=0.001)
    m.spent.append((1000.0, 0.002))
    for t in range(0, 62, 2):
        m.heard(t, t + 2, "one two three four")
    assert m.due(now=1000.0 + 60) is None                         # within the hour of that spend
    assert m.due(now=1000.0 + 3601) is not None


def test_fake_reading_and_offset(tmp_path):
    m = meter(tmp_path)
    for t in range(0, 60, 2):
        m.heard(t, t + 2, "one two three four")                   # 120 words a minute
    row = m.read(m.due())
    assert (row["ok"], row["level"], row["word"], row["raw_level"], row["offset"]) == (True, 6, "playful", 6.0, 0.0)
    assert row["signals"]["wpm"] == 120 and "shadow" not in row


# --- Jev's answers ----------------------------------------------------------------------------------------------

def test_jev_level_and_word():
    assert energy.jev_level({"probabilities": {"engaged": 1}}) == 5.5
    assert energy.jev_level({"probabilities": {"electric": 0.5, "lively": 0.5, "unknown": 0.9}}) == 8.88
    assert energy.jev_level({"choice": "quiet"}) == 3.25
    assert energy.jev_level({"choice": "still"}) == 1.0 and energy.jev_level({"choice": "electric"}) == 10.0
    with pytest.raises(ValueError):
        energy.jev_level({"confidence": 0.9})
    assert energy.jev_word({"choice": "warm"}) == "warm"
    assert energy.jev_word({"probabilities": {"tense": 0.2, "calm": 0.7}}) == "calm"
    with pytest.raises(ValueError):
        energy.jev_word({"choice": "sleepy"})


class StandIn:
    """A Jev driver with W13's `ask` signature."""

    def __init__(self, ok=True, answers=None):
        self.ok, self.answers, self.calls = ok, answers, []

    def ask(self, state, questions, within=2.0):
        self.calls.append((state, questions))
        from types import SimpleNamespace
        return SimpleNamespace(ok=self.ok, answers=self.answers, model="jev-stand-in", usd=0.00005, latency_s=0.2,
                               usage={"input_tokens": 1200}, reason=None if self.ok else "network")


def test_jev_reader_reads_and_shadows(tmp_path):
    jev = StandIn(answers={"level": {"probabilities": {"lively": 1}}, "word": {"choice": "lively"}})
    m = meter(tmp_path)
    m.reader, m.shadow = energy.JevReader(jev), energy.FakeReader("model")
    for t in range(0, 60, 2):
        m.heard(t, t + 2, "one two three four")
    row = m.read(m.due())
    assert (row["by"], row["level"], row["word"], row["raw_level"]) == ("jev-stand-in", 8, "lively", 7.75)
    assert row["shadow"]["by"] == "model" and row["shadow"]["ok"]
    state, questions = jev.calls[0]
    assert set(questions) == {"level", "word"} and questions["level"]["question"]
    assert list(questions["level"]["options"]) == ["still", "quiet", "engaged", "lively", "electric"]
    assert "one two three four" in state["transcript"] and "words a minute" in state["signals"]
    m.reader = energy.JevReader(StandIn(ok=False))
    m.heard(120, 122, "one two three four five six seven eight nine ten eleven")
    row = m.read(m.due())
    assert not row["ok"] and row["reason"] == "network" and "level" not in row


def test_readers_by_mode(monkeypatch):
    cfg = energy.Config()
    assert energy.readers("off", cfg) == (None, None)
    assert isinstance(energy.readers("fake", cfg)[0], energy.FakeReader)
    monkeypatch.setattr(energy, "jev_driver", lambda: None)
    reader, shadow = energy.readers("live", energy.Config(by="jev"))
    assert isinstance(reader, energy.ModelReader) and shadow is None     # no Jev: the model reads
    monkeypatch.setattr(energy, "jev_driver", lambda: StandIn())
    reader, shadow = energy.readers("live", cfg)
    assert isinstance(reader, energy.ModelReader) and isinstance(shadow, energy.JevReader)
    reader, shadow = energy.readers("live", energy.Config(by="jev", shadow=False))
    assert isinstance(reader, energy.JevReader) and shadow is None


@pytest.mark.parametrize("name, value", [("FAMILIAR_ENERGY_EVERY", "0"), ("FAMILIAR_ENERGY_EVERY", "x"),
                                         ("FAMILIAR_ENERGY_MAX_USD_HOUR", "-1"), ("FAMILIAR_ENERGY_SHADOW", "maybe"),
                                         ("FAMILIAR_ENERGY_MODEL", "Bad Model")])
def test_config_refuses(name, value, monkeypatch):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        energy.config()


# --- through the server -----------------------------------------------------------------------------------------

async def next_of(ws, type_, timeout=10, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), timeout)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def script(tmp_path: Path, seconds: int) -> Path:
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [{"start": t, "end": t + 2, "text": "one two three four"}
                                         for t in range(0, seconds, 2)]}))
    return ref


async def send_audio(ws, first: int, seconds: int) -> int:
    for _ in range(seconds):
        await ws.send_bytes(pack_frame(first, bytes(RATE * 2)))
        first += RATE
    return first


def rows(home: Path, name: str) -> list[dict]:
    (d,) = sorted((home / "personal" / "sessions").glob("*/*"))
    return [json.loads(x) for x in (d / name).read_text().splitlines() if x.strip()]


def test_server_readings_feedback_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 400)
    cfg = energy.Config(every_s=30, window_s=30, min_words=5)

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=cfg)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            assert (await next_of(ws, "status"))["energy"] == "on"
            n = await send_audio(ws, 0, 31)
            first = await next_of(ws, "energy")
            assert (first["id"], first["level"], first["word"], first["offset"]) == ("en1", 6, "playful", 0.0)
            assert first["audio_end"] == 30.0 and first["by"] == "fake"

            for bad in ({"id": "en1", "feedback": "much"}, {"feedback": "more"},
                        {"id": "en1", "feedback": "more", "ref": "bad ref"}):
                await ws.send_json({"type": "energy_feedback", **bad})
                assert (await next_of(ws, "error"))["code"] == "bad_message"
            await ws.send_json({"type": "energy_feedback", "id": "en9", "feedback": "more", "ref": "f0"})
            assert (await next_of(ws, "error")) == {"type": "error", "code": "unknown_id", "ref": "f0",
                                                    "message": "no energy reading 'en9' was sent in this session"}
            await ws.send_json({"type": "energy_feedback", "id": "en1", "feedback": "more", "ref": "f1"})
            ack = await next_of(ws, "event", kind="energy_feedback")
            assert (ack["reading_id"], ack["feedback"], ack["ref"]) == ("en1", "more", "f1")
            await ws.send_json({"type": "energy_feedback", "id": "en1", "feedback": "more", "ref": "f1"})
            assert (await next_of(ws, "event", kind="energy_feedback")) == ack   # the same event, not recorded twice

            n = await send_audio(ws, n, 30)
            second = await next_of(ws, "energy")
            assert (second["level"], second["raw_level"], second["offset"]) == (7, 6.0, 1.0)  # his scale

            await ws.send_json({"type": "energy_switch", "on": False})
            assert (await next_of(ws, "event", kind="energy_switch"))["on"] is False
            assert (await next_of(ws, "status"))["energy"] == "off"
            n = await send_audio(ws, n, 70)
            await next_of(ws, "transcript", audio_end=130.0)       # every line said while off is heard first
            await ws.send_json({"type": "energy_switch", "on": True})
            await next_of(ws, "event", kind="energy_switch", on=True)
            n = await send_audio(ws, n, 2)
            third = await next_of(ws, "energy")
            assert third["audio_end"] == 132.0                     # no reading begun while off; the first after
            #                                                        reads the last 30 s, as any reading does
            assert hub.live[sid].meta["energy"] is True

            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            live = hub.live[sid]
            live.meter.heard(200, 230, "one two three four five six seven eight")
            live.energy_heard({"audio_start": 230, "audio_end": 232, "text": "and more words here"})
            assert live.energy_task is None                        # no reading begun off the record
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    got = rows(tmp_path, "energy.jsonl")
    assert [r["id"] for r in got] == ["en1", "en2", "en3"] and all(r["shown"] for r in got)
    events = rows(tmp_path, "events.jsonl")
    assert [e["kind"] for e in events].count("energy_feedback") == 1
    assert not rows(tmp_path, "cards.jsonl")                       # a reading is never a card
    scale = [json.loads(x) for x in (tmp_path / "personal" / "energy" / "scale.jsonl").read_text().splitlines()]
    assert scale == [{**scale[0], "session_id": scale[0]["session_id"], "reading_id": "en1", "by": "fake", "raw": 6.0,
                      "shown": 6, "feedback": "more"}]
    (d,) = sorted((tmp_path / "personal" / "sessions").glob("*/*"))
    meta = json.loads((d / "session.json").read_text())
    assert meta["energy_spend"] == {"usd": 0.0, "readings": 3, "shown": 3}
    history = server.load_history(server.Session.open(d))
    assert [m["id"] for m in history if m["type"] == "energy"] == ["en1", "en2", "en3"]


def test_server_off_and_start_without_energy(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 100)

    async def scenario(hub, start) -> list[dict]:
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(start)
            await next_of(ws, "started")
            status = await next_of(ws, "status")
            await send_audio(ws, 0, 40)
            await asyncio.sleep(0.3)
            await ws.send_json({"type": "stop"})
            seen = []
            while (m := await asyncio.wait_for(ws.receive_json(), 5))["type"] != "stopped":
                seen.append(m)
            return [status, *seen]

    cfg = energy.Config(every_s=10, window_s=10, min_words=1)
    off = asyncio.run(scenario(server.Hub(lambda r: engines.ScriptStt(ref, r), None), START))
    assert off[0]["energy"] == "unavailable" and not [m for m in off if m["type"] == "energy"]
    hub = server.Hub(lambda r: engines.ScriptStt(ref, r), None, energy="fake", energy_cfg=cfg)
    quiet = asyncio.run(scenario(hub, {**START, "energy": False}))
    assert quiet[0]["energy"] == "off" and not [m for m in quiet if m["type"] == "energy"]
    with pytest.raises(ValueError):
        server.Hub(None, None, energy="loud")


def test_start_refuses_a_non_boolean_energy(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> dict:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "energy": "yes"})
            return await next_of(ws, "error")

    assert asyncio.run(scenario())["code"] == "bad_message"


# --- after review --------------------------------------------------------------------------------------------------

class Calls:
    """A Messages backend that counts its calls."""

    def __init__(self):
        self.calls, self.out = 0, False

    def set_out(self, out):
        self.out = out

    def call(self, body, within=None):
        self.calls += 1
        raise AssertionError("no call is made off the record")


def test_nothing_is_asked_off_the_record(tmp_path):
    backend = Calls()
    model = energy.ModelReader("claude-haiku-5-5", backend=backend)
    m = meter(tmp_path)
    m.reader, m.shadow = model, energy.FakeReader("shadow")
    for t in range(0, 60, 2):
        m.heard(t, t + 2, "one two three four")
    w = m.due()
    m.set_out(True)
    row = m.read(w)
    assert (row["ok"], row["reason"], row["usd"]) == (False, "ai_out", 0.0) and "shadow" not in row
    assert model.read(w).reason == "ai_out" and backend.calls == 0 and backend.out


def test_jev_level_refuses_what_is_not_finite():
    assert energy.jev_level({"probabilities": {"still": float("inf"), "electric": 1}}) == 10.0
    for bad in ({"probabilities": {"still": float("nan")}}, {"probabilities": {"still": float("inf")}},
                {"choice": "sleepy"}):
        with pytest.raises(ValueError):
            energy.jev_level(bad)


def test_scale_passes_over_a_line_it_cannot_read(tmp_path):
    path = tmp_path / "scale.jsonl"
    path.write_text('{"by": "fake", "session_id": "s", "reading_id": "en1", "raw": 5, "shown": 5, '
                    '"feedback": "more"}\n{not json\n[1, 2]\n')
    assert energy.Scale(path).offset("fake") == 1.0


def test_config_refuses_a_model_with_no_price(monkeypatch):
    monkeypatch.setenv("FAMILIAR_ENERGY_MODEL", "claude-unpriced-0")
    with pytest.raises(ValueError, match="no known price"):
        energy.config()
    monkeypatch.setenv("FAMILIAR_ENERGY_MODEL", "jev")
    assert energy.config().by == "jev"


def test_the_hour_spent_holds_across_a_restart(tmp_path):
    from datetime import datetime, timedelta
    now = datetime.now().astimezone()
    m = meter(tmp_path, max_usd_hour=0.05)
    m.resume([{"id": "en1", "at": (now - timedelta(minutes=10)).isoformat(), "usd": 0.06, "audio_end": 30}], [])
    assert m.over_ceiling() and m.usd == 0.06
    m = meter(tmp_path, max_usd_hour=0.05)
    m.resume([{"id": "en1", "at": (now - timedelta(hours=2)).isoformat(), "usd": 0.06, "audio_end": 30}], [])
    assert not m.over_ceiling()


def test_the_scale_is_kept_by_reader_not_by_model_version(tmp_path):
    jev = StandIn(answers={"level": {"probabilities": {"engaged": 1}}, "word": {"choice": "calm"}})
    m = meter(tmp_path)
    m.reader = energy.JevReader(jev)
    answer(m.scale, "en0", 5.5, 6, "more", by="jev")
    for t in range(0, 60, 2):
        m.heard(t, t + 2, "one two three four")
    row = m.read(m.due())
    assert (row["by"], row["reader"], row["offset"]) == ("jev-stand-in", "jev", 1.5)


# --- after the merge review (familiar-merge, Dec 3) ----------------------------------------------------------------

class Held:
    """The fake reader, holding each answer until `release` (a reading under way, deterministically)."""

    def __init__(self, monkeypatch):
        self.gate, self.began = threading.Event(), threading.Event()
        real = energy.FakeReader.read

        def read(reader, window, **kw):
            self.began.set()
            self.gate.wait(10)
            return real(reader, window, **kw)
        monkeypatch.setattr(energy.FakeReader, "read", read)

    async def started(self):
        await asyncio.get_running_loop().run_in_executor(None, self.began.wait, 10)

    def release(self):
        self.gate.set()


async def until_rows(home: Path, n: int, name: str = "energy.jsonl") -> list[dict]:
    for _ in range(400):
        try:
            got = rows(home, name)
        except (ValueError, FileNotFoundError):
            got = []
        if len(got) >= n:
            return got
        await asyncio.sleep(0.02)
    raise AssertionError(f"{name} never had {n} rows")


async def hello_until_status(client, hello: dict) -> list[dict]:
    ws = await client.ws_connect("/ws")
    await ws.send_json(hello)
    seen = []
    while (m := await asyncio.wait_for(ws.receive_json(), 5))["type"] != "status":
        seen.append(m)
    await ws.close()
    return seen


ENERGY_CFG = energy.Config(every_s=30, window_s=30, min_words=5)


def test_a_returning_phone_gets_the_newest_reading_and_its_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 400)

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "start_id": "s1"})
            sid = (await next_of(ws, "started"))["session_id"]
            n = await send_audio(ws, 0, 31)
            await next_of(ws, "energy", id="en1")
            await send_audio(ws, n, 30)
            await next_of(ws, "energy", id="en2")
            await ws.send_json({"type": "energy_feedback", "id": "en2", "feedback": "more", "ref": "f1"})
            await next_of(ws, "event", kind="energy_feedback")
            await ws.close()
            for hello in ({"type": "resume", "session_id": sid}, {**START, "start_id": "s1"}):
                seen = await hello_until_status(client, hello)
                assert [m["id"] for m in seen if m["type"] == "energy"] == ["en2"], hello   # the newest only
                answer = [m for m in seen if m.get("kind") == "energy_feedback"]
                assert [(m["reading_id"], m["ref"]) for m in answer] == [("en2", "f1")], hello

    asyncio.run(scenario())


def test_a_reading_finished_while_the_phone_was_away_reaches_it(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 400)
    held = Held(monkeypatch)

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await send_audio(ws, 0, 31)
            await held.started()
            await ws.close()
            held.release()
            assert (await until_rows(tmp_path, 1))[0]["shown"]
            seen = await hello_until_status(client, {"type": "resume", "session_id": sid})
            assert [m["id"] for m in seen if m["type"] == "energy"] == ["en1"]

    asyncio.run(scenario())


@pytest.mark.parametrize("away, back, why", [({"type": "ai_out"}, {"type": "ai_in"}, "off_record"),
                                             ({"type": "energy_switch", "on": False},
                                              {"type": "energy_switch", "on": True}, "off")])
def test_a_reading_under_way_when_he_leaves_stays_held_after_a_quick_return(tmp_path, monkeypatch, away, back, why):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 400)
    held = Held(monkeypatch)

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            n = await send_audio(ws, 0, 31)
            await held.started()
            await ws.send_json(away)
            await next_of(ws, "event", kind=away["type"])
            await ws.send_json(back)
            await next_of(ws, "event", kind=back["type"])
            held.release()
            first = (await until_rows(tmp_path, 1))[0]
            assert (first["shown"], first["held"]) == (False, why)
            await send_audio(ws, n, 31)                       # an uninterrupted reading still shows
            assert (await next_of(ws, "energy"))["id"] == "en2"
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())


def test_a_backlog_is_not_read_as_the_room_now(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 1500)

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=energy.Config())
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await send_audio(ws, 0, 1500)                     # 25 minutes sent at once, as after a dropout
            await next_of(ws, "transcript", timeout=30, audio_end=1498.0)
            await until_rows(tmp_path, 1)                     # once the backlog is in, the newest window
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", timeout=30)

    asyncio.run(scenario())
    got = rows(tmp_path, "energy.jsonl")
    assert [r["audio_end"] for r in got] == [1500.0]


# --- with W12 Help on main: his words to the app are never the room's ----------------------------------------------

def test_a_line_claimed_for_the_app_leaves_every_later_window_and_only_it(tmp_path):
    m = meter(tmp_path, every_s=10, window_s=60, min_words=1)
    m.heard(0, 5, "How do I end the session?", "t1")      # a room voice
    m.heard(5, 8, "How do I end the session?", "t2")      # his, claimed by the label after it
    m.heard(8, 12, "one two three four", "t3")
    m.forget(["t2"])
    assert [t for _s, _e, t in m.due().lines] == ["How do I end the session?", "one two three four"]
    m.heard(12, 30, "five six", "t4")                       # a later line still pushes the oldest out
    m.forget(["t1"])
    assert [t for _s, _e, t in m.due().lines] == ["one two three four", "five six"]


def test_his_words_to_the_app_are_not_the_rooms_energy(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [{"start": t, "end": t + 2, "text": "Mark that: ask her about the vagus paper."}
                                         for t in range(0, 70, 2)]}))

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await send_audio(ws, 0, 61)
            await next_of(ws, "transcript", audio_end=60.0)
            await asyncio.sleep(0.6)                          # past the settle: a reading would have begun
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert rows(tmp_path, "marks.jsonl")                      # his words, to the app
    (d,) = sorted((tmp_path / "personal" / "sessions").glob("*/*"))
    assert not (d / "energy.jsonl").exists()


def test_a_room_line_with_his_words_to_the_app_is_still_the_rooms(tmp_path, monkeypatch):
    """The verifier's probe (familiar-merge, energy-a62843b): a room voice asks "How do I end?" at 10 s, Atin asks
    the same at 20 s and labels it "App question." at 22 s; only his two lines leave the window."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    special = {10: "How do I end?", 20: "How do I end?", 22: "App question."}
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [{"start": e - 2, "end": e, "text": special.get(e, "one two three four")}
                                         for e in range(2, 70, 2)]}))

    async def scenario() -> None:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await send_audio(ws, 0, 31)
            await next_of(ws, "energy")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    # to 30 s, 15 lines of 4 words: his two (20, 22 s) are out, the room's 13 (its "How do I end?" too) are in
    assert rows(tmp_path, "energy.jsonl")[0]["signals"]["words"] == 13 * 4


@pytest.mark.parametrize("upload_x", [5, 100])
def test_a_backlog_after_a_dropout_mid_session_is_measured_from_its_first_frame(upload_x):
    """The verifier's simulation (familiar-merge, energy-a62843b): a minute live, 25 minutes offline, then the
    backlog uploaded at `upload_x` real time. It is a backlog from its first seconds, not once 15 s have come."""
    b = energy.Backlog(RATE)
    t, n = 0.0, 0
    for _ in range(300):                                  # a minute live, a frame each 0.2 s
        b.arrived(t, n, n + RATE // 5)
        t, n = t + 0.2, n + RATE // 5
        assert not b.catching_up(t)
    t += 1500                                             # 25 minutes offline: the phone keeps recording
    for i in range(50):                                   # the backlog, a frame each 0.2 s / upload_x
        b.arrived(t, n, n + RATE // 5)
        t, n = t + 0.2 / upload_x, n + RATE // 5
        if t - 1500 - 60 >= 1.0:
            assert b.catching_up(t), (upload_x, i)
    assert not b.catching_up(t + b.settle_s + 0.01)       # none for the settle: the backlog is in


def test_steady_audio_is_not_a_backlog_and_a_hiccup_passes_within_the_window():
    b = energy.Backlog(RATE)
    t, n, seen = 0.0, 0, []
    for i in range(300):
        if i == 100:
            t += 3.0                                      # a 3 s hiccup, then its 3 s at once
            b.arrived(t, n, n + 3 * RATE)
            n += 3 * RATE
        b.arrived(t, n, n + RATE // 5)
        t, n = t + 0.2, n + RATE // 5
        seen.append((t, b.catching_up(t)))
    late = [at for at, up in seen if up]
    assert not [at for at, up in seen[:100] if up]        # steady: never
    assert not late or max(late) - min(late) < b.window_s  # the hiccup's flush: over within the rate window


def test_a_reading_whose_window_falls_behind_the_stored_audio_is_held(tmp_path, monkeypatch):
    """A reading under way when a backlog arrives (its window is no longer the room now) is held `behind`; once the
    backlog is in, the newest window is read and shown."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    ref = script(tmp_path, 400)
    held = Held(monkeypatch)

    async def scenario() -> dict:
        hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, energy="fake", energy_cfg=ENERGY_CFG)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            n = await send_audio(ws, 0, 31)
            await held.started()                          # reading the window to 30 s
            await send_audio(ws, n, 60)                   # a minute of backlog arrives meanwhile
            await next_of(ws, "transcript", audio_end=90.0)
            held.release()
            shown = await next_of(ws, "energy")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return shown

    shown = asyncio.run(scenario())
    got = rows(tmp_path, "energy.jsonl")
    assert (got[0]["audio_end"], got[0]["shown"], got[0]["held"]) == (30.0, False, "behind")
    assert (shown["id"], shown["audio_end"]) == (got[1]["id"], 90.0)


def test_a_line_given_back_late_takes_its_place_by_its_audio(tmp_path):
    """(w14 Day) A line "My day." took and the read gave back to the room comes after later lines."""
    m = meter(tmp_path, every_s=10, window_s=60, min_words=1)
    m.heard(0, 4, "first line", "t1")
    m.heard(8, 12, "third line", "t3")
    m.heard(4, 8, "second line", "t2")                    # given back, late
    assert [t for _s, _e, t in m.due().lines] == ["first line", "second line", "third line"]
    m.forget(["t2"])
    assert list(m.line_ids) == ["t1", "t3"]
