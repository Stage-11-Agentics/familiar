"""W14 Afterglow: a conversation that breaks up (quiet on the audio clock, or End) gets at most one card; LIKE keeps
it in the day's memory, a later don't-like takes it out; the ceiling and the off switch hold; nothing of it reaches
a model while off the record."""
import asyncio
import hashlib
import json
import time
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import afterglow as A
from familiar import digest as D
from familiar import engines, server
from familiar.protocol import pack_frame
from familiar.store import Session

RATE = 16000
S = A.Settings(quiet=90, min_span=120, min_words=80, settle=10)
WORDS = "we could grow the archive like a reef where every visitor leaves one layer of"


def lines(start: float, end: float, step: float = 10.0, tag: str = "") -> list[dict]:
    out, t, n = [], start, 0
    while t + step <= end:
        n += 1
        out.append({"start": t, "end": t + step, "text": f"{tag}{n} {WORDS}"})
        t += step
    return out


# --- the reply and the card ------------------------------------------------------------------------------------

def test_read_reply():
    assert A.read_reply("NOTHING") == (None, "nothing")
    assert A.read_reply("  ") == (None, "empty")
    assert A.read_reply("I think it glowed") == (None, "not_json")
    assert A.read_reply('{"glow": "a reef of visitors", "door": ""}') == (None, "no_text")
    got, why = A.read_reply('Here: {"glow": "a reef of visitors", "door": "What is the first layer?", "who": "Wren"}')
    assert why is None and got == {"glow": "a reef of visitors", "door": "What is the first layer?", "who": "Wren"}
    long = " ".join(["word"] * 30)
    got, _ = A.read_reply(json.dumps({"glow": long, "door": long, "who": "someone unnamed from the hallway today"}))
    assert len(got["glow"].split()) == 16 and got["glow"].endswith("…")
    text = A.card_text(got["glow"], got["door"], got["who"])
    assert len(text.split()) < 40                             # a card's text, at every field's cap
    assert A.read_reply('{"glow": "g", "door": "d", "who": "unknown"}')[0]["who"] == ""
    assert A.card_text("g", "d", "") == "g · Door: d"


# --- the conversation on the audio clock ---------------------------------------------------------------------

def test_tracker_quiet_settle_and_ceiling():
    t = A.Tracker(S)
    assert not t.due(500, 500) and t.take("quiet") is None   # nothing said: nothing to close
    for x in lines(0, 130):
        t.heard(x["start"], x["end"], x["text"], "2026-12-04T15:40:00.000-08:00", wall=100.0)
    assert not t.due(130 + 89, 200)                           # 89 s of audio quiet: not yet
    assert not t.due(130 + 90, 105)                           # quiet, but the last line came 5 s ago (settling)
    assert not t.due(130 + 90, 200, stt_idle=False)           # the speech-to-text still has audio to read
    assert t.due(130 + 90, 200)
    conv = t.take("quiet")
    assert conv.short(S) is None and conv.span == 130 and conv.boundary == "quiet"
    assert t.upto == 130 and not t.lines
    t.heard(10, 20, "an old line", "x", 0.0)                  # at or before what was taken: never again
    assert not t.lines
    for x in lines(300, 400):                                 # 100 s: under the floor
        t.heard(x["start"], x["end"], x["text"], "x", 0.0)
    assert t.take("quiet").short(S) == "short"
    t.heard(500, 640, "hi there", "x", 0.0)                   # long enough, but two words
    assert t.take("end").short(S) == "few_words"


def test_cut_from_the_tape_and_people():
    transcript = [{"type": "transcript", "id": f"t{i}", "text": x["text"], "audio_start": x["start"],
                   "audio_end": x["end"], "final": True, "emitted_at": f"2026-12-04T15:{i:02d}:00.000-08:00"}
                  for i, x in enumerate(lines(0, 150) + lines(400, 460))]
    person = {"kind": "person", "person": {"slug": "wren", "name": "Wren Alvarez", "one_line": "builds reefs"},
              "heard": "introduced", "emitted_at": "2026-12-04T15:14:00.050-08:00"}   # named in the last line
    convs = A.cut(transcript, S, [person])
    assert [(c.boundary, len(c.lines), c.short(S)) for c in convs] == [("quiet", 15, None), ("end", 6, "short")]
    assert [p["name"] for p in convs[0].people] == ["Wren Alvarez"] and not convs[1].people
    frame = A.frame(convs[0], S.quiet)
    assert "Wren Alvarez (introduced, 3:14 PM): builds reefs" in frame and "about 90 seconds of quiet" in frame
    assert frame.count(WORDS) == 15


def test_resume_takes_up_after_upto():
    transcript = [{"text": x["text"], "audio_start": x["start"], "audio_end": x["end"], "final": True,
                   "emitted_at": "2026-12-04T15:00:00.000-08:00"} for x in lines(0, 200)]
    t = A.Tracker.resume(S, 100.0, transcript, [])
    assert [h.start for h in t.lines] == [100.0 + 10 * i for i in range(10)]


# --- the switch and the day's memory -------------------------------------------------------------------------

def test_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.delenv("FAMILIAR_AFTERGLOW", raising=False)
    assert A.switch() == (False, "env")                       # off in code
    monkeypatch.setenv("FAMILIAR_AFTERGLOW", "on")
    assert A.switch() == (True, "env")                        # on in the deploy
    (tmp_path / "settings.json").write_text(json.dumps({"other": 1}))
    A.set_switch(False)
    assert A.switch() == (False, "settings")
    assert json.loads((tmp_path / "settings.json").read_text())["other"] == 1   # other settings kept
    A.set_switch(True)
    assert A.enabled()
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "0")
    with pytest.raises(ValueError):
        A.settings()


def test_kept_latest_word_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    card = {"id": "c3", "emitted_at": "2026-12-04T15:44:00.000-08:00", "glow": "a reef", "door": "first layer?",
            "who": "Wren", "people": [], "from": "a", "to": "b"}
    other = {**card, "id": "c3", "glow": "another session's"}
    A.record("personal", "2026-12-04", "s1", card, True, "like", "phone")
    A.record("personal", "2026-12-04", "s2", other, True, "excellent", "phone")
    assert [k["glow"] for k in A.kept("personal", "2026-12-04")] == ["a reef", "another session's"]
    A.record("personal", "2026-12-04", "s1", card, False, "dislike", "phone")
    assert [k["session_id"] for k in A.kept("personal", "2026-12-04")] == ["s2"]
    assert A.is_kept("personal", "2026-12-04", "s2", other) and not A.is_kept("personal", "2026-12-04", "s1", card)
    assert A.kept("company", "2026-12-04") == [] and A.kept("personal", "2026-12-05") == []
    assert "door left open: first layer?" in A.kept_block("personal", "2026-12-04")
    assert (tmp_path / "personal" / "days" / "2026-12-04" / "kept.jsonl").exists()


def test_digest_reads_only_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    d = tmp_path / "personal" / "sessions" / "2026-12-04" / "s1"
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({"session_id": "s1", "started_at": "2026-12-04T15:00:00-08:00"}))
    glow = {"type": "card", "id": "c1", "kind": "afterglow", "text": "UNKEPT GLOW · Door: d",
            "emitted_at": "2026-12-04T15:44:00.000-08:00"}
    (d / "cards.jsonl").write_text(json.dumps(glow) + "\n")
    assert not any("UNKEPT" in r for r in D.session_rows(d))
    assert "<kept_afterglows>" not in D.user_turn("2026-12-04", [d], "personal")
    A.record("personal", "2026-12-04", "s1", {**glow, "glow": "KEPT GLOW", "door": "d", "who": "Wren"}, True, "like",
             "phone")
    turn = D.user_turn("2026-12-04", [d], "personal")
    assert "KEPT GLOW" in turn and "UNKEPT" not in turn


# --- through the server ----------------------------------------------------------------------------------------

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file", "sample_rate": RATE}


async def until(ws, seen, pred, timeout=8.0):
    async def go():
        while True:
            msg = await ws.receive_json()
            seen.append(msg)
            if pred(msg):
                return msg
    return await asyncio.wait_for(go(), timeout)


async def stream(ws, start_s: float, end_s: float) -> None:
    for s in range(int(start_s), int(end_s)):
        await ws.send_bytes(pack_frame(s * RATE, bytes(2 * RATE)))


def glow_env(tmp_path, monkeypatch, synthetic_canon, phosphor=True):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    canon = tmp_path / "phosphor.md"
    canon.write_text(synthetic_canon.read_text().replace("A test voice.", "A test Phosphor."))
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(canon if phosphor else tmp_path / "missing.md"))
    for k, v in {"FAMILIAR_AFTERGLOW": "on", "FAMILIAR_AFTERGLOW_QUIET": "5", "FAMILIAR_AFTERGLOW_SETTLE": "0"}.items():
        monkeypatch.setenv(k, v)
    return canon


async def closed(hub, upto: float, timeout: float = 5.0) -> None:
    """The session's conversation was closed through audio second `upto` (by its card, or by the ceiling)."""
    deadline = asyncio.get_running_loop().time() + timeout
    while next(iter(hub.live.values())).glow_tracker.upto < upto:
        assert asyncio.get_running_loop().time() < deadline, "the conversation was never closed"
        await asyncio.sleep(0.02)


def hub_for(tmp_path, turns):
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": turns}))
    return server.Hub(lambda rate: engines.ScriptStt(ref, rate), None, afterglow_factory=A.factory("fake"))


def test_quiet_then_keep_and_none_at_end(tmp_path, monkeypatch, synthetic_canon):
    canon = glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    turns = lines(0, 130, tag="a") + lines(200, 330, tag="b")

    async def scenario():
        async with TestClient(TestServer(server.build_app(hub_for(tmp_path, turns)))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await stream(ws, 0, 140)                          # the first conversation, then 10 s of quiet audio
            card = await until(ws, seen, lambda m: m["type"] == "card")
            done = await until(ws, seen, lambda m: m["type"] == "listener" and m["state"] == "done")
            for i, verdict in enumerate(("like", "dismiss")):  # kept; a swipe only clears a display
                await ws.send_json({"type": "react", "id": card["id"], "verdict": verdict, "ref": f"k{i}"})
                await until(ws, seen, lambda m, i=i: m.get("kind") == "react" and m.get("ref") == f"k{i}")
            await stream(ws, 140, 333)                        # the second conversation; End before its quiet
            await ws.send_json({"type": "stop"})
            await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
            return card, done, seen

    card, done, seen = asyncio.run(scenario())
    assert card["kind"] == "afterglow" and card["boundary"] == "quiet" and card["who"] == "someone unnamed"
    assert card["glow"].startswith("a1") and card["door"] == "fake door 1?" and card["people"] == []
    assert card["text"] == A.card_text(card["glow"], card["door"], card["who"])
    assert (done["outcome"], done["card_id"]) == ("card", card["id"])
    assert [m["id"] for m in seen if m["type"] == "card"] == [card["id"]]   # End closes the second one unwritten
    d = next((tmp_path / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "requests.jsonl").read_text().splitlines()]
    assert [(r["trigger"], r["step"], r["card_id"]) for r in rows] == [("afterglow", "afterglow", card["id"])]
    assert rows[0]["system_sha256"] == hashlib.sha256(canon.read_bytes()).hexdigest()   # Phosphor writes it
    day = card["emitted_at"][:10]
    assert [(k["id"], k["glow"]) for k in A.kept("personal", day)] == [(card["id"], card["glow"])]
    assert json.loads((d / "session.json").read_text())["afterglow_upto"] == 130.0


async def switched(hub, on: bool, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while (next(iter(hub.live.values())).glow_tracker is not None) != on:
        assert asyncio.get_running_loop().time() < deadline, "the switch was never followed"
        await asyncio.sleep(0.02)


def test_unkeep_short_and_off(tmp_path, monkeypatch, synthetic_canon):
    glow_env(tmp_path, monkeypatch, synthetic_canon, phosphor=False)    # no Phosphor canon: the session's writes
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    turns = lines(0, 130, tag="a") + lines(200, 260, tag="short") + lines(300, 430, tag="c") + lines(500, 630, tag="d")

    async def scenario():
        hub = hub_for(tmp_path, turns)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await stream(ws, 0, 140)
            card = await until(ws, seen, lambda m: m["type"] == "card")
            for i, verdict in enumerate(("excellent", "not_great", "dislike")):
                await ws.send_json({"type": "react", "id": card["id"], "verdict": verdict, "ref": f"r{i}"})
                await until(ws, seen, lambda m, i=i: m.get("kind") == "react" and m.get("ref") == f"r{i}")
            await stream(ws, 140, 280)                        # a one-minute conversation, then quiet: no card
            await closed(hub, 260)
            A.set_switch(False)                               # off: nothing tracked, whatever is said
            await switched(hub, False)
            await stream(ws, 280, 480)                        # c, then 50 s of quiet: no card
            await asyncio.sleep(0.5)
            A.set_switch(True)                                # on again: from now, so c is never taken up
            await switched(hub, True)
            await stream(ws, 480, 640)
            d = await until(ws, seen, lambda m: m["type"] == "card")
            await ws.send_json({"type": "stop"})
            await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
            return card, d, seen

    card, d, seen = asyncio.run(scenario())
    assert [m["id"] for m in seen if m["type"] == "card"] == [card["id"], d["id"]]
    assert d["glow"].startswith("d") and d["door"] == "fake door 2?" and d["from"] > card["to"]
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (folder / "requests.jsonl").read_text().splitlines()]
    assert len(rows) == 2
    assert rows[0]["system_sha256"] == hashlib.sha256(synthetic_canon.read_bytes()).hexdigest()
    day = card["emitted_at"][:10]
    assert A.kept("personal", day) == []                      # liked, then taken back by a don't-like
    kept_rows = [json.loads(x) for x in (tmp_path / "personal" / "days" / day / "kept.jsonl").read_text().splitlines()]
    assert [(r["kept"], r["verdict"]) for r in kept_rows] == [(True, "excellent"), (False, "not_great")]


def test_watch_guards_and_a_stop_mid_write(tmp_path, monkeypatch, synthetic_canon):
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 3600)          # no watch of its own: each look is this test's
    slow = A.FakeBackend.call

    def call(self, request):
        time.sleep(0.4)
        return slow(self, request)
    monkeypatch.setattr(A.FakeBackend, "call", call)

    async def scenario():
        hub = hub_for(tmp_path, lines(0, 130, tag="a"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await stream(ws, 0, 140)
            live = next(iter(hub.live.values()))
            while len(live.glow_tracker.lines) < 13 or not live.stt_q.empty():
                await asyncio.sleep(0.02)
            live.ai_out = True                                # quiet came, then he went off: none while off
            live.glow_tick()
            assert live.glow_task is None and len(live.glow_tracker.lines) == 13
            live.ai_out = False
            busy = asyncio.get_running_loop().create_future()
            live.glow_task = busy                             # one being written: never a second at once
            live.glow_tick()                                  # due: closed now, written in its turn
            assert not live.glow_tracker.lines and len(live.glow_queue) == 1 and live.glow_task is busy
            busy.cancel()
            live.glow_tick()                                  # its turn: being written
            assert live.glow_task is not busy and not live.glow_queue
            await ws.send_json({"type": "stop"})              # End while it is written: waited for, held
            await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
            return seen

    seen = asyncio.run(scenario())
    assert not [m for m in seen if m["type"] == "card"]
    done = [m for m in seen if m["type"] == "listener" and m["state"] == "done"]
    assert [(m["outcome"], m["held"]) for m in done] == [("held", "stopped")]
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    assert len((folder / "requests.jsonl").read_text().splitlines()) == 1
    assert json.loads((folder / "session.json").read_text())["spend"]["requests"] == 1   # its row is the session's
    unshown = [json.loads(x) for x in (folder / "unshown.jsonl").read_text().splitlines()]
    assert [(u["trigger"], u["reason"]) for u in unshown] == [("afterglow", "stopped")]


def test_composer_factory_refuses_bad_settings(monkeypatch):
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_AGENT", "someone")
    with pytest.raises(ValueError):
        A.factory("live")
    assert A.factory("off") is None
    monkeypatch.delenv("FAMILIAR_AFTERGLOW_AGENT")
    info = SimpleNamespace(agent="gregorovich", realm="personal", session_id="s")
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", "/nonexistent/canon.md")
    assert A.factory("fake")(info).agent == "gregorovich"


def test_revived_session_keeps_its_afterglows(tmp_path, monkeypatch, synthetic_canon):
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    s = Session.create("personal", "gregorovich", "private", "file")
    card = {"type": "card", "id": "c1", "kind": "afterglow", "text": "g · Door: d", "glow": "g", "door": "d",
            "who": "", "people": [], "emitted_at": "2026-12-04T15:44:00.000-08:00"}
    s.append("cards.jsonl", card)
    A.record("personal", A.session_day(s.path), s.session_id, card, True, "like", "phone")
    s.meta["afterglow_upto"] = 50.0
    s.write_meta()

    async def scenario():
        hub = server.Hub(None, None, afterglow_factory=A.factory("fake"))
        live = hub.revive(s)
        try:
            return live.glows, live.glow_kept, live.glow_tracker.upto
        finally:
            for t in live.tasks:
                t.cancel()

    glows, kept, upto = asyncio.run(scenario())
    assert list(glows) == ["c1"] and kept == {"c1": True} and upto == 50.0


# --- the merge review's repairs (58e47a8): each test first -----------------------------------------------------

def test_a_gap_closes_where_the_line_arrives():
    """1. A backlog (lines arriving at once after a dropout) keeps conversations apart by their audio gap: two short
    conversations 120 s apart are two closures and no call, live and when a restart takes them up again."""
    t = A.Tracker(S)
    two = lines(0, 60, tag="a") + lines(180, 240, tag="b")
    for x in two:
        t.heard(x["start"], x["end"], x["text"], "x", wall=0.0)
    closed = t.drain()
    assert [(c.boundary, c.span, c.short(S)) for c in closed] == [("quiet", 60.0, "short")]
    assert t.take("quiet").short(S) == "short" and not t.drain()
    transcript = [{"audio_start": x["start"], "audio_end": x["end"], "text": x["text"], "final": True,
                   "emitted_at": "x"} for x in two]
    r = A.Tracker.resume(S, 0.0, transcript, [])
    assert [c.span for c in r.drain()] == [60.0] and r.lines[0].start == 180.0
    assert [c.span for c in A.cut(transcript, S)] == [60.0, 60.0]


async def ws_scenario(tmp_path, turns, body, listener=None, stt=engines.ScriptStt):
    hub = server.Hub(lambda rate: stt(_ref(tmp_path, turns), rate), listener, afterglow_factory=A.factory("fake"))
    async with TestClient(TestServer(server.build_app(hub))) as client:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        seen: list[dict] = []
        await until(ws, seen, lambda m: m["type"] == "started")
        out = await body(hub, ws, seen)
        await ws.send_json({"type": "stop"})
        await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
        return out, seen


def _ref(tmp_path, turns):
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": turns}))
    return ref


def test_backlog_keeps_two_conversations_apart(tmp_path, monkeypatch, synthetic_canon):
    """1, through the server: two conversations 100 s of audio apart, streamed at once, are two cards."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)

    async def body(hub, ws, seen):
        await stream(ws, 0, 460)
        await until(ws, seen, lambda m: m["type"] == "card")
        await until(ws, seen, lambda m: m["type"] == "card" and m["glow"].startswith("b"))
        return None

    _, seen = asyncio.run(ws_scenario(tmp_path, lines(0, 130, tag="a") + lines(230, 360, tag="b"), body))
    assert [c["glow"][:2] for c in seen if c["type"] == "card"] == ["a1", "b1"]


def test_off_the_record_is_a_boundary(tmp_path, monkeypatch, synthetic_canon):
    """2. A conversation, then off the record (an hour, on the day), then another: two afterglows, never one over
    both. The first is written once back on, and no card spans the pause."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")                  # the default: only the pause breaks it up
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)

    async def body(hub, ws, seen):
        await stream(ws, 0, 160)                                    # a, then 30 s of quiet: not yet broken up
        await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("a13"))
        await ws.send_json({"type": "ai_out"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await asyncio.sleep(0.8)
        assert not [m for m in seen if m["type"] in ("card", "listener")], "nothing is asked while off"
        await ws.send_json({"type": "ai_in"})
        back = await until(ws, seen, lambda m: m.get("kind") == "ai_in")
        first = await until(ws, seen, lambda m: m["type"] == "card")
        await stream(ws, 160, 420)                                  # b, then quiet
        second = await until(ws, seen, lambda m: m["type"] == "card" and m["id"] != first["id"])
        return back, first, second

    (back, first, second), seen = asyncio.run(
        ws_scenario(tmp_path, lines(0, 130, tag="a") + lines(170, 300, tag="b"), body))
    assert (first["boundary"], first["glow"][:2]) == ("off_record", "a1")
    assert first["to"] < back["at"] and second["from"] > back["at"]
    assert (second["boundary"], second["glow"][:2]) == ("quiet", "b1")


def test_a_keep_after_midnight_reaches_its_sessions_digest_once(tmp_path, monkeypatch, synthetic_canon):
    """3. An evening session past midnight: an afterglow emitted and kept after midnight is in the digest of the day
    the session belongs to, exactly once, and no other day's."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    s = Session.create("personal", "gregorovich", "private", "file")
    day = s.path.parent.name
    after = (__import__("datetime").date.fromisoformat(day) + __import__("datetime").timedelta(days=1)).isoformat()
    card = {"type": "card", "id": "c1", "kind": "afterglow", "text": "g · Door: d", "glow": "AFTER MIDNIGHT GLOW",
            "door": "d", "who": "", "people": [], "emitted_at": f"{after}T00:20:00.000-08:00"}
    s.append("cards.jsonl", card)

    async def scenario():
        live = server.Hub(None, None, afterglow_factory=A.factory("fake")).revive(s)
        try:
            live.keep_glow("c1", "like", "phone")
        finally:
            for t in live.tasks:
                t.cancel()
    asyncio.run(scenario())
    turn = D.user_turn(day, [s.path], "personal")
    assert turn.count("AFTER MIDNIGHT GLOW") == 1
    assert D.day_sessions("personal", after) == [] and A.kept("personal", after) == []


def test_switched_on_again_then_restarted_takes_up_nothing_heard_while_off(tmp_path, monkeypatch, synthetic_canon):
    """4. What was heard while switched off never comes back, also after a revive."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    turns = lines(0, 130, tag="off")
    A.set_switch(False)

    async def body(hub, ws, seen):
        await stream(ws, 0, 140)
        await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("off13"))
        live = next(iter(hub.live.values()))
        A.set_switch(True)
        await switched(hub, True)
        assert live.glow_tracker.lines == []
        return live.session.path

    path, _ = asyncio.run(ws_scenario(tmp_path, turns, body))

    async def revived():
        live = server.Hub(None, None, afterglow_factory=A.factory("fake")).revive(Session.open(path))
        try:
            return [h.text for h in live.glow_tracker.lines], live.glow_tracker.drain()
        finally:
            for t in live.tasks:
                t.cancel()
    taken, closed = asyncio.run(revived())
    assert taken == [] and closed == []


def test_switching_off_stops_an_afterglow_being_written(tmp_path, monkeypatch, synthetic_canon):
    """5. A composition under way when afterglows are switched off shows nothing, also when switched on again before
    its reply comes."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    gate = __import__("threading").Event()
    real = A.FakeBackend.call

    def held(self, request):
        gate.wait(5)
        return real(self, request)
    monkeypatch.setattr(A.FakeBackend, "call", held)

    async def body(hub, ws, seen):
        await stream(ws, 0, 140)
        await until(ws, seen, lambda m: m["type"] == "listener" and m["state"] == "thinking")
        A.set_switch(False)
        await switched(hub, False)
        A.set_switch(True)
        await switched(hub, True)
        gate.set()
        return await until(ws, seen, lambda m: m["type"] == "listener" and m["state"] == "done")

    done, seen = asyncio.run(ws_scenario(tmp_path, lines(0, 130, tag="a"), body))
    assert not [m for m in seen if m["type"] == "card"]
    assert (done["outcome"], done["held"]) == ("held", "switched_off")
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    assert not (folder / "cards.jsonl").exists() or not (folder / "cards.jsonl").read_text().strip()


def test_a_like_on_an_afterglow_never_reaches_the_listener(tmp_path, monkeypatch, synthetic_canon):
    """6. An afterglow is not the listener's card: a LIKE on it is kept, and never a rating in its next turn."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    reacts: list[str] = []

    async def body(hub, ws, seen):
        await stream(ws, 0, 140)
        card = await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] == "afterglow")
        live = next(iter(hub.live.values()))
        put = live.lis_q.put_nowait
        live.lis_q.put_nowait = lambda item: (reacts.append(item[1][0]) if item and item[0] == "react" else None,
                                              put(item))
        await ws.send_json({"type": "react", "id": card["id"], "verdict": "like", "ref": "g"})
        await until(ws, seen, lambda m: m.get("kind") == "react" and m.get("ref") == "g")
        for text in ("one", "two", "three"):                        # the fake listener cards every third trigger
            await ws.send_json({"type": "say", "text": text})
        listener_card = await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] != "afterglow", timeout=10)
        await ws.send_json({"type": "react", "id": listener_card["id"], "verdict": "like", "ref": "l"})
        await until(ws, seen, lambda m: m.get("kind") == "react" and m.get("ref") == "l")
        return card, listener_card

    (card, listener_card), _ = asyncio.run(
        ws_scenario(tmp_path, lines(0, 130, tag="a"), body, listener=lambda info: engines.FakeListener()))
    assert reacts == [listener_card["id"]]
    assert [k["id"] for k in A.kept("personal", card["emitted_at"][:10])] == [card["id"]]


class LagStt(engines.ScriptStt):
    """Whisper's shape: a line comes out about 12 s of audio after it ends; what it holds comes out at the cut, after
    a moment of transcription."""

    def __init__(self, ref, rate):
        super().__init__(ref, rate)
        self.held = []

    async def feed(self, pcm, first):
        self.held += await super().feed(pcm, first)
        now = self.samples / self.rate
        ready = [x for x in self.held if x["audio_end"] <= now - 12]
        self.held = [x for x in self.held if x["audio_end"] > now - 12]
        return ready

    async def cut(self):
        more = await super().cut()
        await asyncio.sleep(1.0)
        out, self.held = self.held + more, []
        return out


def test_a_quick_off_and_on_keeps_the_words_the_stt_held(tmp_path, monkeypatch, synthetic_canon):
    """2b (the merge verification). Off and back on within a second, while the speech-to-text still holds the
    conversation's last lines: they come out after ai_in and belong to the conversation that closed at the pause."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    asked: list[str] = []
    real = A.FakeBackend.call

    def call(self, request):
        content = request["messages"][-1]["content"]
        asked.append(content if isinstance(content, str) else "".join(b.get("text", "") for b in content))
        return real(self, request)
    monkeypatch.setattr(A.FakeBackend, "call", call)

    async def body(hub, ws, seen):
        await stream(ws, 0, 150)
        await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("a13"))
        await ws.send_json({"type": "ai_out"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await ws.send_json({"type": "ai_in"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_in")
        await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("a15"), timeout=5)
        return await until(ws, seen, lambda m: m["type"] == "card", timeout=10)

    card, _ = asyncio.run(ws_scenario(tmp_path, lines(0, 150, tag="a"), body, stt=LagStt))
    assert (card["boundary"], card["glow"][:2]) == ("off_record", "a1")
    assert len(asked) == 1 and "a14 " in asked[0] and "a15 " in asked[0]


def test_a_revive_while_off_keeps_the_boundary(tmp_path, monkeypatch, synthetic_canon):
    """2a (the merge verification). Off the record, the server restarts (a keeper restart, or a grace close the app
    resumes), back on, another conversation: two conversations, as without the restart."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)

    async def before_the_restart():
        hub = server.Hub(lambda rate: engines.ScriptStt(_ref(tmp_path, lines(0, 130, tag="a")), rate), None,
                         afterglow_factory=A.factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await stream(ws, 0, 160)
            await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("a13"))
            await ws.send_json({"type": "ai_out"})
            await until(ws, seen, lambda m: m.get("kind") == "ai_out")
            live = next(iter(hub.live.values()))
            for t in live.tasks:                          # the server goes away, off the record
                t.cancel()
            if live.stt_task:
                live.stt_task.cancel()
            return live.session.path

    async def revived(path):
        live = server.Hub(None, None, afterglow_factory=A.factory("fake")).revive(Session.open(path))
        try:
            assert live.ai_out
            await live.come_in()
            closed = [(c.boundary, c.lines[0].text[:2]) for c, _ in live.glow_queue]
            if live.glow_task is not None:
                closed.insert(0, ("off_record", "a1"))      # taken from the queue at once: being written
            for x in lines(170, 300, tag="b"):
                await live.emit_line({"text": x["text"], "audio_start": x["start"], "audio_end": x["end"],
                                      "final": True})
            return closed, [h.text[:1] for h in live.glow_tracker.lines]
        finally:
            for t in live.tasks:
                t.cancel()

    closed, under_way = asyncio.run(revived(asyncio.run(before_the_restart())))
    assert closed == [("off_record", "a1")] and set(under_way) == {"b"}


def test_his_words_to_the_app_are_never_the_afterglows(tmp_path, monkeypatch, synthetic_canon):
    """W12 beside W14: a line he says to the app ("... App question.") in the middle of a conversation is left out of
    the afterglow's conversation, as it is kept from the agent listening to the room."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")                  # its 10 s, left out, is no break-up
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    asked: list[str] = []
    real = A.FakeBackend.call

    def call(self, request):
        content = request["messages"][-1]["content"]
        asked.append(content if isinstance(content, str) else "".join(b.get("text", "") for b in content))
        return real(self, request)
    monkeypatch.setattr(A.FakeBackend, "call", call)
    turns = lines(0, 70, tag="a") + [{"start": 70, "end": 80, "text": "How do I end a session? App question."}] \
        + lines(80, 150, tag="b")

    async def body(hub, ws, seen):
        await stream(ws, 0, 250)
        return await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] == "afterglow", timeout=10)

    asyncio.run(ws_scenario(tmp_path, turns, body))
    assert len(asked) == 1 and "a7 " in asked[0] and "b1 " in asked[0] and "How do I end" not in asked[0]


def test_a_revive_takes_up_no_line_a_label_claimed(tmp_path, monkeypatch, synthetic_canon):
    """W12 beside W14, across a restart: "How do I end a session?" then "App question." mid-conversation, then the
    server restarts before the conversation breaks up: the revived conversation under way holds neither line."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")
    monkeypatch.setattr(server, "TICK_EVERY", 0.1)
    question = "How do I end a session?"
    turns = lines(0, 70, tag="a") + [{"start": 70, "end": 75, "text": question},
                                     {"start": 75, "end": 78, "text": "App question."}] + lines(80, 150, tag="b")

    async def before_the_restart():
        hub = server.Hub(lambda rate: engines.ScriptStt(_ref(tmp_path, turns), rate), None,
                         afterglow_factory=A.factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await stream(ws, 0, 150)
            await until(ws, seen, lambda m: m["type"] == "transcript" and m["text"].startswith("b7"))
            live = next(iter(hub.live.values()))
            live_lines = [h.text for h in live.glow_tracker.lines]
            for t in live.tasks:                          # the server goes away mid-conversation
                t.cancel()
            if live.stt_task:
                live.stt_task.cancel()
            return live.session.path, live_lines

    async def revived(path):
        live = server.Hub(None, None, afterglow_factory=A.factory("fake")).revive(Session.open(path))
        try:
            return [h.text for h in live.glow_tracker.lines]
        finally:
            for t in live.tasks:
                t.cancel()

    path, live_lines = asyncio.run(before_the_restart())
    taken_up = asyncio.run(revived(path))
    assert question not in live_lines and "App question." not in live_lines
    assert question not in taken_up and "App question." not in taken_up
    assert taken_up[0].startswith("a1 ") and taken_up[-1].startswith("b7 ")


def test_a_line_given_back_is_the_afterglows_on_revive_until_a_label_claims_it(tmp_path, monkeypatch, synthetic_canon):
    """W14 Day beside the afterglow: a line his words to the app took, then given back to the room ("My day." found it
    was not his), is the afterglow's on a revive; one a label then claims is left out again."""
    glow_env(tmp_path, monkeypatch, synthetic_canon)
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")
    s = Session.create("personal", "gregorovich", "private", "file")
    rows = [{"type": "transcript", "id": f"t{i}", "text": x["text"], "audio_start": x["start"], "audio_end": x["end"],
             "final": True, "emitted_at": f"2026-12-04T15:00:{i:02d}.000-08:00"}
            for i, x in enumerate(lines(0, 80, tag="a"))]
    for r in rows:
        s.append("transcript.jsonl", r)
    s.append_audio(bytes(2 * 16000 * 90))
    taken = rows[3]

    async def revive_and(step):
        live = server.Hub(None, None, afterglow_factory=A.factory("fake")).revive(Session.open(s.path))
        try:
            await step(live)
            return [h.text[:3] for h in live.glow_tracker.lines]
        finally:
            for t in live.tasks:
                t.cancel()

    async def take(live):
        live.glow_left_out([{"id": taken["id"], "at": taken["emitted_at"], "text": taken["text"]}])  # his: the desk
        live.withheld[taken["id"]] = (taken, {"text": taken["text"]})

    async def give_back(live):
        live.withheld[taken["id"]] = (taken, {"text": taken["text"]})
        await live.give_back(taken["id"])

    async def nothing(live):
        return None

    async def claim(live):
        live.forget([{"id": taken["id"], "at": taken["emitted_at"], "text": taken["text"]}])

    assert "a4 " not in asyncio.run(revive_and(take))
    assert "a4 " not in asyncio.run(revive_and(nothing))
    asyncio.run(revive_and(give_back))
    assert "a4 " in asyncio.run(revive_and(nothing)), "given back: the afterglow's again after a restart"
    asyncio.run(revive_and(claim))
    assert "a4 " not in asyncio.run(revive_and(nothing)), "claimed by a label: left out again"
