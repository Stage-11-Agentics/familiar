"""(w15) The conference's rules: the phrases, the gap, the server's leave (a speaker's request heard in the room, the
phone's, the schedule's), the badge, and the digest's line for a gap. Everything before a request
stays a normal recording (Atin, Dec 3, 8:22 AM). Stub engines only: no network, no model, no fixture."""
import asyncio
import datetime as dt
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import digest, engines, protocol, rules, server
from familiar.store import Session

TONE = b"\x10\x00" * 8000          # half a second
RATE = protocol.SAMPLE_RATE


def rows(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def at(seconds: float, base: dt.datetime | None = None) -> str:
    base = base or dt.datetime(2026, 12, 4, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
    return (base + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


# --- the phrases -----------------------------------------------------------------------------------------------------

def test_every_example_reads_as_its_list_says():
    data = json.loads((rules.Path(rules.__file__).with_name("no_ais.json")).read_text())
    missed = [x for x in data["examples"]["leave"] if rules.heard(x) is None]
    false = [x for x in data["examples"]["stay"] if rules.heard(x) is not None]
    assert not missed and not false, (missed, false)


def test_a_request_split_across_lines_is_heard_once():
    w = rules.Watch()
    assert w.feed("Before we start, we ask for no") is None
    assert w.feed("AIs in the room today.") is not None
    assert w.feed("Thank you all.") is None              # the tail held the request: not heard again
    w.clear()
    assert w.feed("thank you") is None


# --- the gap ---------------------------------------------------------------------------------------------------------

def test_a_gap_runs_from_the_leave_to_his_tap_across_a_grace_stop():
    events = [{"kind": "started", "at": at(0)},
              {"kind": "ai_out", "at": at(600), "reason": "no_ais", "by": "phone", "heard": "no ais",
               "requested_at": at(597), "samples": 600 * RATE, "talk": None},
              {"kind": "stopped", "at": at(2400), "reason": "producer never returned"},
              {"kind": "reconnect", "at": at(2500)},
              {"kind": "ai_in", "at": at(3000), "samples": 600 * RATE},
              {"kind": "ai_out", "at": at(3100), "samples": 700 * RATE}]   # his own pause: no gap
    (g,) = rules.gaps(events)
    assert (g.start, g.left_at, g.end, g.by, g.back) == (at(600), at(600), at(3000), "phone", True)
    assert rules.inside([g], at(1000)) and not rules.inside([g], at(3001))
    assert not rules.inside([g], at(598))           # between the request and his LEAVE: a normal recording
    open_ = rules.gaps(events[:2])
    assert open_[0].end is None and rules.inside(open_, at(9999))
    # nothing said off the record is stored: a transcript line is never hidden, whenever it was transcribed
    assert not rules.hidden([g], {"audio_start": 590.0, "audio_end": 596.0, "emitted_at": at(605)})
    assert rules.hidden([g], {"id": "c1", "emitted_at": at(700)})


def make_session(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    s = Session.create("personal", "gregorovich", "private", "file")
    s.meta["started_at"] = at(0)
    for i, sec in enumerate((10, 50, 70, 95)):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i}", "text": f"line {sec}",
                                      "audio_start": sec - 2.0, "audio_end": float(sec), "final": True,
                                      "emitted_at": at(sec + 1)})
    s.append("events.jsonl", {"type": "event", "id": "e1", "kind": "ai_out", "at": at(100), "samples": 100 * RATE,
                              "reason": "no_ais", "by": "server", "heard": "no ais", "requested_at": at(96),
                              "talk": None})
    s.append("events.jsonl", {"type": "event", "id": "e2", "kind": "stopped", "at": at(130)})
    s.meta["stopped_at"] = at(130)
    s.write_meta()
    return s


def test_the_digest_says_the_gap_and_keeps_everything_before_it(tmp_path, monkeypatch):
    s = make_session(tmp_path, monkeypatch)
    text = "\n".join(digest.session_rows(s.path))
    assert all(f"line {sec}" in text for sec in (10, 50, 70, 95))          # a normal recording up to the request
    assert "(left: a speaker asked for no AIs, at 10:01; not back on the record before the session ended)" in text
    assert "(ai_out)" not in text                                            # said by its gap's line


def test_the_phone_bundles_the_servers_list_byte_for_byte():
    root = rules.Path(rules.__file__).resolve().parent.parent
    phone = root / "ios" / "Familiar" / "no_ais.json"
    assert phone.read_bytes() == (root / "familiar" / "no_ais.json").read_bytes()   # xcodegen bundles ios/ only


# --- the server ------------------------------------------------------------------------------------------------------

class LinesAt:
    """A speech-to-text stand-in: each line once the stored audio reaches its second."""

    def __init__(self, lines):
        self.lines = list(lines)

    def __call__(self, rate):
        return self

    async def feed(self, pcm, first):
        end = (first + len(pcm) // 2) / RATE
        out = []
        while self.lines and self.lines[0][0] <= end:
            sec, text = self.lines.pop(0)
            out.append({"text": text, "audio_start": sec - 0.5, "audio_end": sec, "final": True})
        return out

    async def finish(self):
        return []


class Late(LinesAt):
    """Speech-to-text that takes its time, as Whisper does on a backlog: the lines come 0.4 s after their audio."""

    async def feed(self, pcm, first):
        await asyncio.sleep(0.4)
        return await super().feed(pcm, first)

    async def cut(self):
        return []


class Ears(engines.FakeListener):
    """The fake listener, keeping every final line it was given."""

    got: list = []

    def __init__(self, info=None):
        super().__init__(info)
        Ears.got = []

    async def heard(self, line, now):
        if line.get("final"):
            Ears.got.append(line.get("text"))
        return await super().heard(line, now)


async def gather(ws, seconds):
    seen, deadline = [], asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < deadline:
        try:
            seen.append(await asyncio.wait_for(ws.receive_json(), 0.2))
        except asyncio.TimeoutError:
            pass
    return seen


async def through(ws, text):
    """Every message up to and with the transcript line `text` (gate time: no fixed wait for a line known to come)."""
    seen = []
    while not (seen and seen[-1].get("type") == "transcript" and seen[-1].get("text") == text):
        seen.append(await asyncio.wait_for(ws.receive_json(), 5))
    return seen


async def watched(client, sid):
    """What a viewer attaching now is sent, up to its status."""
    viewer = await client.ws_connect("/ws")
    await viewer.send_json({"type": "watch", "session_id": sid})
    history = []
    while True:
        m = await asyncio.wait_for(viewer.receive_json(), 5)
        history.append(m)
        if m.get("type") == "status":
            break
    await viewer.close()
    return history


def now_iso():
    return dt.datetime.now().astimezone().isoformat()


def no_ais_env(tmp_path, monkeypatch, **extra):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": RATE}


def test_heard_in_the_room_the_server_asks_and_leaves_only_by_his_tap(tmp_path, monkeypatch):
    """(Atin, Dec 3, 9:16 AM) The transcript hears the request: the phone is asked (`no_ais_ask`), the session stays
    on the record and keeps hearing until his LEAVE, and everything before it is a normal recording."""
    no_ais_env(tmp_path, monkeypatch)
    stt = Late([(0.5, "Welcome, everyone, to the morning session."),
                (1.5, "One thing before we start: no AIs in this session please."),
                (2.5, "said after the request")])

    async def scenario():
        hub = server.Hub(stt, Ears)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "badge", "agents": ["gregorovich", "phosphor"], "shown": True})
            await next_of(ws, "event", kind="badge")
            await ws.send_json({"type": "badge", "agents": ["someone"], "shown": True})
            await next_of(ws, "error", code="bad_message")
            for i in range(2):                                # the phone sends on: it has not heard the request
                await ws.send_bytes(protocol.pack_frame(i * 24000, TONE * 3))
            seen = []
            while True:
                msg = await asyncio.wait_for(ws.receive_json(), 5)
                seen.append(msg)
                if msg.get("type") == "event" and msg.get("kind") == "no_ais_ask":
                    break
            seen += await through(ws, "said after the request")   # what speech-to-text still held: on the record
            ask = next(m for m in seen if m.get("kind") == "no_ais_ask")
            await ws.send_json({"type": "ai_out", "reason": "no_ais", "by": ask["by"], "heard": ask["heard"],
                                "at": ask["requested_at"]})   # his LEAVE on the card
            left = await next_of(ws, "event", kind="ai_out")
            status = await next_of(ws, "status", ai_out=True)
            history = await watched(client, sid)
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, seen, ask, left, status, history

    sid, seen, ask, left, status, history = asyncio.run(scenario())
    said = ["Welcome, everyone, to the morning session.", "One thing before we start: no AIs in this session please.",
            "said after the request"]
    assert [m["text"] for m in seen if m.get("type") == "transcript"] == said
    assert not any(m.get("kind") == "ai_out" for m in seen)  # never out on its own
    assert ask["by"] == "server" and "no ais" in ask["heard"] and ask["requested_at"] and ask["talk"] is None
    assert "reason" not in ask
    assert [m["text"] for m in history if m.get("type") == "transcript"] == said   # a viewer after: the same
    assert status["ai_out_reason"] == "no_ais"
    assert not {"sealed", "struck", "no_ais_answer"} & set(status)
    s = Session.find(sid)
    assert [r["text"] for r in s.rows("transcript.jsonl")] == said    # a normal recording up to his LEAVE
    assert left["reason"] == "no_ais" and left["by"] == "server" and left["heard"] == ask["heard"]
    assert left["requested_at"] == ask["requested_at"] and left["talk"] is None
    assert not {"excluded_from", "before", "excluded_samples"} & set(left)
    kinds = [e["kind"] for e in s.rows("events.jsonl") if e["kind"] in ("no_ais_ask", "ai_out", "ai_in")]
    assert kinds == ["no_ais_ask", "ai_out", "ai_in"]
    assert "samples" in next(e for e in s.rows("events.jsonl") if e["kind"] == "ai_in")
    assert [e["agents"] for e in s.rows("events.jsonl") if e["kind"] == "badge"] == [["gregorovich", "phosphor"]]
    assert Ears.got == said                                   # the listener heard it all, on the record


def test_his_leave_carries_its_reason_and_a_revive_keeps_it_out(tmp_path, monkeypatch):
    no_ais_env(tmp_path, monkeypatch)
    asked = dt.datetime.now().astimezone() - dt.timedelta(seconds=3)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "phosphor", "canon": "private",
                                "input": "file", "sample_rate": RATE})
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(ws, "ack", samples=8000)
            await ws.send_json({"type": "ai_out", "reason": "no_ais", "by": "phone", "heard": "without ais",
                                "at": asked.isoformat()})
            event = await next_of(ws, "event", kind="ai_out")
            await ws.close()
            # The server restarts: the session is revived from disk, out, with its reason.
            hub2 = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
            live = hub2.revive(Session.find(sid))
            assert live.ai_out and live.out_reason == "no_ais"
            assert live.status_msg()["ai_out_reason"] == "no_ais"
            await live.finalize()
            return event

    event = asyncio.run(scenario())
    assert event["by"] == "phone" and event["heard"] == "without ais"
    assert dt.datetime.fromisoformat(event["requested_at"]) == asked.replace(
        microsecond=asked.microsecond // 1000 * 1000)


def test_an_unknown_reason_still_leaves(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": RATE})
            await next_of(ws, "started")
            await ws.send_json({"type": "ai_out", "reason": "lunch", "by": "nobody", "at": "tomorrow"})
            event = await next_of(ws, "event", kind="ai_out")
            status = await next_of(ws, "status", ai_out=True)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return event, status

    event, status = asyncio.run(scenario())
    assert "reason" not in event and status["ai_out_reason"] is None


def test_a_backlog_said_before_the_leave_is_published_while_out(tmp_path, monkeypatch):
    """Said before the phone's leave, transcribed while out: a normal recording, shown, kept for viewers, and heard
    by the listener once he is back."""
    no_ais_env(tmp_path, monkeypatch)
    stt = Late([(0.5, "said early"), (2.5, "said just before the leave")])

    async def scenario():
        hub = server.Hub(stt, Ears)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            for i in range(2):
                await ws.send_bytes(protocol.pack_frame(i * 24000, TONE * 3))
            await next_of(ws, "ack", samples=6 * 8000)
            await ws.send_json({"type": "ai_out", "reason": "no_ais", "by": "phone", "heard": "no ais",
                                "at": dt.datetime.now().astimezone().isoformat()})
            await next_of(ws, "event", kind="ai_out")
            seen = await through(ws, "said just before the leave")   # Whisper's backlog lands while out
            history = await watched(client, sid)
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            for _ in range(50):                               # the listener is given what was held, once back
                if len(Ears.got) >= 2:
                    break
                await asyncio.sleep(0.05)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, seen, history

    sid, seen, history = asyncio.run(scenario())
    said = ["said early", "said just before the leave"]
    shown = [m["text"] for m in seen if m.get("type") == "transcript"]
    assert all(x in shown for x in said[1:])
    assert [m["text"] for m in history if m.get("type") == "transcript"] == said
    assert [m["text"] for m in server.load_history(Session.find(sid)) if m.get("type") == "transcript"] == said
    assert Ears.got == said                                   # held while out, given once he is back


def test_his_stay_is_logged_and_changes_nothing_else(tmp_path, monkeypatch):
    """STAY on the card: event `no_ais_stay` with the request's fields; never refused (what it cannot read is left
    out); still on the record."""
    no_ais_env(tmp_path, monkeypatch)
    asked = dt.datetime.now().astimezone() - dt.timedelta(seconds=4)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "no_ais_stay", "by": "phone", "heard": " no ais in this room ",
                                "at": asked.isoformat()})
            stay = await next_of(ws, "event", kind="no_ais_stay")
            await ws.send_json({"type": "no_ais_stay", "by": "nobody", "heard": 5, "at": "tomorrow"})
            odd = await next_of(ws, "event", kind="no_ais_stay")
            seen = await gather(ws, 0.5)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, stay, odd, seen

    sid, stay, odd, seen = asyncio.run(scenario())
    assert stay["by"] == "phone" and stay["heard"] == "no ais in this room" and stay["talk"] is None
    ms = asked.replace(microsecond=asked.microsecond // 1000 * 1000)
    assert dt.datetime.fromisoformat(stay["requested_at"]) == ms
    assert odd["by"] == "tap" and "heard" not in odd and "requested_at" not in odd
    assert "reason" not in stay and not any(m.get("kind") == "ai_out" for m in seen)
    events = Session.find(sid).rows("events.jsonl")
    assert [e["kind"] for e in events if e["kind"] in ("no_ais_stay", "ai_out")] == ["no_ais_stay", "no_ais_stay"]
    assert rules.gaps(events) == []


def marked_talk(tmp_path, monkeypatch, minutes_away):
    """A talk in the people file marked without AIs, starting `minutes_away` from now; `shift` moves the schedule's
    clock (seconds) so the talk can begin while the test runs."""
    from zoneinfo import ZoneInfo

    no_ais_env(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "RULES_EVERY", 0.2)
    zone = ZoneInfo("America/Los_Angeles")
    now = dt.datetime.now(zone)
    start, end = now + dt.timedelta(minutes=minutes_away), now + dt.timedelta(minutes=minutes_away + 30)
    people = tmp_path / "people.json"
    people.write_text(json.dumps({"people": [{"name": "Wren Hollis", "slug": "wren-hollis", "talks": [{
        "date": start.date().isoformat(), "start": f"{start:%H:%M}", "end": f"{end:%H:%M}", "stage": "Stage 2",
        "title": "A circle without AIs", "description": "This session runs without AIs: AI agents, please leave."}]}]}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    real, real_talk = rules.marked_at, rules.talk_at
    shift = {"s": 0.0}
    monkeypatch.setattr(rules, "marked_at", lambda at, ppl: real(at + dt.timedelta(seconds=shift["s"]), ppl))
    monkeypatch.setattr(rules, "talk_at",
                        lambda at, ppl=None: real_talk(at + dt.timedelta(seconds=shift["s"]), ppl))
    return shift


async def event_within(ws, kind, seconds):
    try:
        return await asyncio.wait_for(next_of(ws, "event", kind=kind), seconds)
    except asyncio.TimeoutError:
        return None


def test_a_marked_talk_asks_once_he_is_back_from_his_own_pause(tmp_path, monkeypatch):
    """Paused by his own tap when the talk begins: no card while he is out; the first look after he is back asks."""
    shift = marked_talk(tmp_path, monkeypatch, 10)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": RATE})
            await next_of(ws, "started")
            await ws.send_json({"type": "ai_out"})         # his own pause, in the break before the talk
            await next_of(ws, "event", kind="ai_out")
            shift["s"] = 900.0                             # the marked talk begins while he is paused
            while_out = await event_within(ws, "no_ais_ask", 0.45)   # two looks (RULES_EVERY is 0.2 here)
            await ws.send_json({"type": "ai_in"})          # back on the record, in the talk
            await next_of(ws, "event", kind="ai_in")
            ask = await event_within(ws, "no_ais_ask", 2)
            out = await event_within(ws, "ai_out", 0.45)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return while_out, ask, out

    while_out, ask, out = asyncio.run(scenario())
    assert while_out is None
    assert ask is not None and ask["by"] == "schedule" and ask["talk"]["title"] == "A circle without AIs"
    assert out is None, "never out on its own"


def test_a_marked_talk_asks_once_and_never_leaves_by_itself(tmp_path, monkeypatch):
    """The schedule raises the card once per talk, with the talk his BACK ON THE RECORD confirms against; only his
    LEAVE takes him out, and back on the record in the same talk he is not asked again, nor after a restart."""
    shift = marked_talk(tmp_path, monkeypatch, 10)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": RATE})
            sid = (await next_of(ws, "started"))["session_id"]
            shift["s"] = 900.0                             # the marked talk is under way: the schedule asks
            ask = await next_of(ws, "event", kind="no_ais_ask")
            unasked = await event_within(ws, "ai_out", 0.45)    # two looks
            await ws.send_json({"type": "ai_out", "reason": "no_ais", "by": "schedule", "at": ask["at"]})   # LEAVE
            left = await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "ai_in"})          # back on the record, in the talk
            await next_of(ws, "event", kind="ai_in")
            again = await event_within(ws, "no_ais_ask", 0.45)  # his ai_in looks, then two more
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, ask, unasked, left, again

    sid, ask, unasked, left, again = asyncio.run(scenario())
    assert ask["by"] == "schedule" and ask["talk"]["title"] == "A circle without AIs" and ask["talk"]["until"]
    assert "heard" not in ask and "reason" not in ask
    assert unasked is None
    assert left["reason"] == "no_ais" and left["by"] == "schedule" and left["talk"]["title"] == "A circle without AIs"
    assert again is None
    asked_talks = server.rules_marks(Session.find(sid))
    assert asked_talks == {f"{ask['talk']['starts_at']} A circle without AIs"}


def test_a_request_just_before_a_start_takes_the_coming_talk(tmp_path, monkeypatch):
    """Back to back, asked 40 s before the 5:00 session: the request is about the coming talk."""
    from zoneinfo import ZoneInfo

    from familiar import people as fpeople

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))                 # no picks of his: the people file decides
    zone = ZoneInfo("America/Los_Angeles")
    day = dt.date(2026, 12, 4)

    def talk(start, end, title, stage="Stage 1"):
        return {"date": day.isoformat(), "start": start, "end": end, "stage": stage, "title": title}

    ppl = fpeople.People([
        {"name": "Ada One", "slug": "ada-one", "talks": [talk("16:15", "17:00", "The ending talk")]},
        {"name": "Bo Two", "slug": "bo-two", "talks": [talk("17:00", "17:30", "The coming talk")]},
        {"name": "Cy Three", "slug": "cy-three", "talks": [talk("17:03", "17:45", "Elsewhere", "Stage 3")]}])
    asked = dt.datetime(2026, 12, 4, 16, 59, 20, tzinfo=zone)
    assert rules.talk_at(asked, ppl).title == "The coming talk"
    assert rules.talk_at(dt.datetime(2026, 12, 4, 16, 40, tzinfo=zone), ppl).title == "The ending talk"


@pytest.mark.parametrize("stage", ["Stage 2", ""])
def test_a_request_mid_talk_never_takes_a_talk_coming_elsewhere(tmp_path, monkeypatch, stage):
    """Asked 12 minutes into a Stage 1 talk, with another talk starting within 5 minutes on another stage (or with no
    stage given): the request is about the talk under way."""
    from zoneinfo import ZoneInfo

    from familiar import people as fpeople

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    zone = ZoneInfo("America/Los_Angeles")
    day = dt.date(2026, 12, 4).isoformat()
    ppl = fpeople.People([
        {"name": "Ada One", "slug": "ada-one",
         "talks": [{"date": day, "start": "16:15", "end": "17:00", "stage": "Stage 1", "title": "Under way"}]},
        {"name": "Bo Two", "slug": "bo-two",
         "talks": [{"date": day, "start": "16:30", "end": "17:15", "stage": stage, "title": "Elsewhere"}]}])
    assert rules.talk_at(dt.datetime(2026, 12, 4, 16, 27, tzinfo=zone), ppl).title == "Under way"
    assert rules.talk_at(dt.datetime(2026, 12, 4, 16, 10, tzinfo=zone), ppl).title == "Under way"


# --- review of 49b7993 (R5 to R7) -------------------------------------------------------------------------------------

def test_the_schedules_card_reaches_a_phone_that_was_away_when_the_talk_began(tmp_path, monkeypatch):
    """(R6, Fable's probe) The marked talk begins while the phone's link is down: the card comes when it resumes."""
    shift = marked_talk(tmp_path, monkeypatch, 10)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": RATE})
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.close()                              # a Wi-Fi handoff walking into the room
            await asyncio.sleep(0.1)
            shift["s"] = 900.0                            # the marked talk begins while the phone is away
            await asyncio.sleep(0.5)                      # several looks (RULES_EVERY is 0.2 here)
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            await next_of(ws, "resumed")
            ask = await event_within(ws, "no_ais_ask", 1.0)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, ask

    sid, ask = asyncio.run(scenario())
    assert ask is not None and ask["by"] == "schedule" and ask["talk"]["title"] == "A circle without AIs"
    assert [e["kind"] for e in Session.find(sid).rows("events.jsonl")].count("no_ais_ask") == 1


def test_a_request_heard_while_the_phone_is_away_is_asked_again_until_he_answers(tmp_path, monkeypatch):
    """(R6) The transcript hears a request after the link dropped: the ask is held and sent again when the phone
    resumes, the same event; his STAY ends it, so the next resume brings nothing."""
    no_ais_env(tmp_path, monkeypatch)
    stt = Late([(1.5, "One thing before we start: no AIs in this session please.")])

    async def resume(client, sid):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})
        await next_of(ws, "resumed")
        return ws

    async def scenario():
        hub = server.Hub(stt, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_bytes(protocol.pack_frame(0, TONE * 4))
            await next_of(ws, "ack", samples=4 * 8000)
            await ws.close()                              # gone before the transcript hears the request
            while not any(e["kind"] == "no_ais_ask" for e in Session.find(sid).rows("events.jsonl")):
                await asyncio.sleep(0.05)
            ws = await resume(client, sid)
            again = await event_within(ws, "no_ais_ask", 1.0)
            await ws.send_json({"type": "no_ais_stay", "by": again["by"], "heard": again["heard"],
                                "at": again["requested_at"]})
            await next_of(ws, "event", kind="no_ais_stay")
            await ws.close()
            ws = await resume(client, sid)
            after = await event_within(ws, "no_ais_ask", 0.3)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return sid, again, after

    sid, again, after = asyncio.run(scenario())
    (asked,) = [e for e in Session.find(sid).rows("events.jsonl") if e["kind"] == "no_ais_ask"]
    assert again == asked                                 # the same event: id, by, heard, requested_at, talk
    assert after is None


def test_a_held_ask_lasts_until_an_answer_or_its_talk_ends_or_half_an_hour_with_no_talk():
    """(R6) What a revived session still holds (`held_asks`), and until when each is asked (`ask_until`)."""
    def ask(i, **extra):
        return {"type": "event", "id": f"e{i}", "kind": "no_ais_ask", "at": at(i), "by": "server", **extra}

    events = [ask(1), {"kind": "no_ais_stay", "at": at(2)}, ask(3), {"kind": "ai_out", "at": at(4)}, ask(5),
              ask(6, by="schedule")]
    assert list(server.held_asks(events)) == ["e5", "e6"]
    assert server.ask_until(ask(1, talk={"until": at(600)}, requested_at=at(0))) == dt.datetime.fromisoformat(at(600))
    assert server.ask_until(ask(1, talk=None, requested_at=at(0))) == dt.datetime.fromisoformat(at(1800))


def test_a_request_he_answered_stay_on_the_phone_is_not_asked_again_by_the_backlog(tmp_path, monkeypatch):
    """(R7, Fable's probe) The phone's own words heard the request and he tapped STAY; the transcript reaches the
    same words later: no second card. The STAY keeps the samples stored then, and a revive reads them back."""
    no_ais_env(tmp_path, monkeypatch)
    stt = Late([(1.5, "One thing before we start: no AIs in this session please.")])

    async def scenario():
        hub = server.Hub(stt, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "no_ais_stay", "by": "phone", "heard": "no ais in this session",
                                "at": now_iso()})
            stay = await next_of(ws, "event", kind="no_ais_stay")
            await ws.send_bytes(protocol.pack_frame(0, TONE * 4))
            heard = await next_of(ws, "transcript")
            ask = await event_within(ws, "no_ais_ask", 0.3)
            await ws.close()
            live = server.Hub(engines.stt_factory("fake"), None).revive(Session.find(sid))   # the server restarts
            kept = live.stayed
            await live.finalize()
            return stay, heard, ask, kept

    stay, heard, ask, kept = asyncio.run(scenario())
    assert "no AIs" in heard["text"] and ask is None, f"asked again after his STAY: {ask}"
    assert stay["samples"] == 0 and kept == [dt.datetime.fromisoformat(stay["requested_at"])]


def stay_then_backlog(tmp_path, monkeypatch, heard_ago, **samples):
    """(R7 offline, the Merge Captain's verifiers) The phone heard the request on its own `heard_ago` seconds ago with
    its link down, and he tapped STAY. On reconnect its outbox sends `no_ais_stay` at once, ahead of the backlog (held
    behind it, a request early in a long backlog would be asked before the STAY got through), with `samples` when the
    phone says what it had recorded at the tap. The transcript reaches the request in the backlog only after it. The
    server then restarts: what the STAY put behind it is read back."""
    no_ais_env(tmp_path, monkeypatch)
    stt = Late([(1.5, "One thing before we start: no AIs in this session please.")])
    asked = (dt.datetime.now().astimezone() - dt.timedelta(seconds=heard_ago)).isoformat()

    async def scenario():
        hub = server.Hub(stt, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "no_ais_stay", "by": "phone", "heard": "no ais in this session", "at": asked,
                                **samples})
            stay = await next_of(ws, "event", kind="no_ais_stay")
            await ws.send_bytes(protocol.pack_frame(0, TONE * 4))      # the backlog, after the STAY
            await next_of(ws, "transcript")
            ask = await event_within(ws, "no_ais_ask", 0.5)
            await ws.close()
            live = server.Hub(engines.stt_factory("fake"), None).revive(Session.find(sid))   # the server restarts
            kept = live.heard_upto
            await live.finalize()
            return stay, ask, kept

    return asyncio.run(scenario())


def test_a_stay_sent_offline_puts_the_backlog_before_his_tap_behind_the_server(tmp_path, monkeypatch):
    """(R7 offline) Offline five minutes: the STAY comes before the backlog and says the phone had recorded its 2 s at
    the tap. The backlog's request, emitted minutes after the one he answered, raises no card; the event keeps the
    phone's figure and a revive reads it back."""
    stay, ask, kept = stay_then_backlog(tmp_path, monkeypatch, 300, samples=4 * 8000)
    assert ask is None, f"asked again after his STAY: by={ask['by']} requested_at={ask['requested_at']}"
    assert stay["samples"] == 4 * 8000 and kept == 4 * 8000


def test_a_stay_without_samples_marks_only_what_the_server_had_stored(tmp_path, monkeypatch):
    """The fallback, not the goal: a STAY with no `samples` (a phone from before the fix) is read as before. It marks
    the audio the server had stored when it came (none here), so the backlog's request, emitted more than a minute
    after the one he answered, is asked again."""
    stay, ask, kept = stay_then_backlog(tmp_path, monkeypatch, 300)
    assert stay["samples"] == 0 and kept == 0
    assert ask is not None and ask["by"] == "server"


def test_a_stay_takes_the_phones_samples_only_when_they_can_be_its_recording():
    """(R7 offline; the Merge Captain, 12:51 PM) The phone's figure counts when it is a whole number of samples, not
    below zero and no more than the session can have recorded: its elapsed recording time (here 10 s since the
    phone's Start) and STAY_SLACK_S, at its rate. The larger of it and what is stored. Anything else is left out and
    the STAY marks what is stored, as one with no figure does; the frame is never refused."""
    most = int((10 + server.STAY_SLACK_S) * RATE)
    assert server.stay_upto(32000, 16000, RATE, 10.0) == 32000
    assert server.stay_upto(8000, 16000, RATE, 10.0) == 16000
    assert server.stay_upto(0, 0, RATE, 0.0) == 0
    assert server.stay_upto(most, 16000, RATE, 10.0) == most
    day = int(24 * 3600 * RATE)
    for odd in (None, -1, "32000", 32000.0, True, [32000], most + 1, 16000 + day):
        assert server.stay_upto(odd, 16000, RATE, 10.0) == 16000, odd
    assert server.stay_upto(32000, 64000, RATE, 0.0) == 64000          # what is stored stands, whatever the clock


def test_a_stay_figure_past_what_the_session_can_have_recorded_is_ignored(tmp_path, monkeypatch):
    """(the Merge Captain, 12:51 PM) A figure a day past the stored audio, in a session seconds old, cannot be its
    recording: left out, so the transcript's request check stays on and the backlog's request is asked."""
    stay, ask, kept = stay_then_backlog(tmp_path, monkeypatch, 300, samples=int(24 * 3600 * RATE))
    assert stay["samples"] == 0 and kept == 0
    assert ask is not None and ask["by"] == "server"


# --- the repair's fresh review (its findings 3 and 4) ----------------------------------------------------------------

def test_a_schedule_card_his_own_pause_cleared_unanswered_is_raised_again_when_he_is_back(tmp_path, monkeypatch):
    """(finding 3) The card reached the phone and he paused by his own tap without answering it (a phone off the
    record drops it): back on the record in the same talk, it is raised again."""
    shift = marked_talk(tmp_path, monkeypatch, 10)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": RATE})
            await next_of(ws, "started")
            shift["s"] = 900.0                             # the marked talk is under way: the schedule asks
            ask = await next_of(ws, "event", kind="no_ais_ask")
            await ws.send_json({"type": "ai_out"})         # his own pause, the card unanswered
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "ai_in"})          # back on the record, in the talk
            await next_of(ws, "event", kind="ai_in")
            again = await event_within(ws, "no_ais_ask", 1.0)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return ask, again

    ask, again = asyncio.run(scenario())
    assert again is not None and again["by"] == "schedule" and again["id"] != ask["id"]
    assert again["talk"]["title"] == "A circle without AIs"


def test_a_revived_session_counts_a_talk_asked_only_when_he_answered_or_its_card_is_held():
    """(finding 3) What `rules_marks` reads back: an ask his own pause cleared was never answered."""
    class Rows:
        def __init__(self, *events):
            self.events = list(events)

        def rows(self, name):
            return self.events

    ask = {"kind": "no_ais_ask", "by": "schedule", "talk": {"starts_at": at(0), "title": "T", "until": at(1800)}}
    key = f"{at(0)} T"
    assert server.rules_marks(Rows(ask, {"kind": "ai_out"})) == set()
    assert server.rules_marks(Rows(ask, {"kind": "no_ais_stay"})) == {key}
    assert server.rules_marks(Rows(ask, {"kind": "ai_out", "reason": "no_ais"})) == {key}
    assert server.rules_marks(Rows(ask)) == {key}                            # still held
    assert server.rules_marks(Rows(ask, {"kind": "ai_out"}, {"kind": "ai_in"}, ask, {"kind": "no_ais_stay"})) == {key}


def test_an_ask_raised_while_the_phone_attaches_reaches_it_once(tmp_path, monkeypatch):
    """(finding 4) An ask raised between the producer's attach and its catch-up, or while the catch-up is sending,
    reaches the phone once; one it never got is still sent."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    class Phone:
        def __init__(self, gate=None):
            self.got, self.gate = [], gate

        async def send(self, msg):
            if self.gate is not None and msg.get("type") == "card":
                await self.gate.wait()                    # the catch-up is still sending a held card
            self.got.append(msg.get("id"))
            return True

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        phone = Phone()
        live.attached(phone)                              # the producer is set; its catch-up has not run yet
        await live.ask(live.no_ais_detail("server", "no ais in this session", None))
        await live.catch_up(phone)
        first = list(live.asks)
        live.held_cards["c1"] = {"type": "card", "id": "c1", "kind": "answer", "text": "Yes.", "emitted_at": now_iso()}
        slow = Phone(asyncio.Event())
        live.attached(slow)                               # a new link
        catching = asyncio.create_task(live.catch_up(slow))
        await asyncio.sleep(0.01)
        asking = asyncio.create_task(live.ask(live.no_ais_detail("server", "no robots in here", None)))
        await asyncio.sleep(0.01)
        slow.gate.set()
        await asyncio.gather(catching, asking)
        return phone.got, slow.got, first, list(live.asks)

    got, slow, first, held = asyncio.run(asyncio.wait_for(scenario(), 5))
    assert [i for i in got if i in first] == first                       # once, not again by the catch-up
    assert [i for i in slow if i in held] == held                         # the held one replayed, the new one once


# --- the Captain's fixes (Dec 3, 1:59 PM; the Merge Captain's verdicts at 39c3a573) -----------------------------------

SECRET = "SECRET no AIs in this session please"


async def panel_of(client, sid):
    """A viewer (the web panel) on session `sid`, its catch-up read."""
    panel = await client.ws_connect("/ws")
    await panel.send_json({"type": "watch", "session_id": sid})
    await next_of(panel, "status")
    return panel


def test_a_request_made_off_the_record_keeps_no_words(tmp_path, monkeypatch, capsys):
    """(fix 2, privacy) The phone was away when a viewer paused the session, heard a request inside that pause and he
    answered its card: the answer's `heard` (the request phrase) is never kept, logged or echoed when its `at` lies
    in a span the server knows was off the record (a viewer's pause closed or still open, his own pause). The frame is
    honoured all the same: the STAY is logged and the LEAVE goes out with its reason, when it was asked and its talk.
    An answer to a request made on the record keeps its words, as before."""
    no_ais_env(tmp_path, monkeypatch)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            panel = await panel_of(client, sid)
            await panel.send_json({"type": "ai_out"})         # the viewer's pause, unheard by the phone
            paused = dt.datetime.fromisoformat((await next_of(phone, "event", kind="ai_out"))["at"])
            before = (paused - dt.timedelta(seconds=5)).isoformat()        # on the record: kept
            await asyncio.sleep(0.3)
            inside = (paused + dt.timedelta(seconds=0.15)).isoformat()     # the request, said inside it
            await panel.send_json({"type": "ai_in"})
            await next_of(phone, "event", kind="ai_in")
            # The phone is back: its answers to the local card, made offline, go now. The span is closed.
            await phone.send_json({"type": "no_ais_stay", "by": "phone", "heard": SECRET, "at": inside})
            stay = await next_of(phone, "event", kind="no_ais_stay")
            await phone.send_json({"type": "no_ais_stay", "by": "phone", "heard": "said on the record", "at": before})
            kept = await next_of(phone, "event", kind="no_ais_stay")
            await phone.send_json({"type": "ai_out", "reason": "no_ais", "by": "phone", "heard": SECRET,
                                   "at": inside})
            leave = await next_of(phone, "event", kind="ai_out")
            await phone.send_json({"type": "ai_in"})
            await next_of(phone, "event", kind="ai_in")
            # A viewer's pause still open: a STAY whose request was made inside it.
            await panel.send_json({"type": "ai_out"})
            await next_of(phone, "event", kind="ai_out")
            await phone.send_json({"type": "no_ais_stay", "by": "phone", "heard": SECRET, "at": now_iso()})
            open_stay = await next_of(phone, "event", kind="no_ais_stay")
            await panel.send_json({"type": "ai_in"})
            await next_of(phone, "event", kind="ai_in")
            seen = await gather(panel, 0.3)
            await panel.close()
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return sid, stay, kept, leave, open_stay, seen

    sid, stay, kept, leave, open_stay, seen = asyncio.run(scenario())
    for event in (stay, leave, open_stay):
        assert "heard" not in event, event
        assert event["by"] == "phone" and event["requested_at"]
    assert stay["kind"] == "no_ais_stay" and "talk" in stay
    assert leave["reason"] == "no_ais"                        # still his LEAVE, with its reason
    assert kept["heard"] == "said on the record"              # a request made on the record keeps its words
    s = Session.find(sid)
    assert SECRET not in json.dumps(s.rows("events.jsonl"))
    assert not any(SECRET in json.dumps(m) for m in seen)
    out = capsys.readouterr()
    assert SECRET not in out.err and SECRET not in out.out


def test_a_viewers_ai_in_never_ends_his_no_ais_leave(tmp_path, monkeypatch):
    """(fix 5) Coming back from his LEAVE on a no-AIs card is his tap only: a viewer's `ai_in` while the session is out
    for `no_ais` changes nothing (no event, still out with the reason); his own `ai_in` brings it back. A viewer's
    `ai_in` still ends a plain pause, as before."""
    no_ais_env(tmp_path, monkeypatch)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            live = hub.live[sid]
            panel = await panel_of(client, sid)
            await phone.send_json({"type": "ai_out", "reason": "no_ais", "by": "server", "heard": "no ais",
                                   "at": now_iso()})
            await next_of(phone, "event", kind="ai_out")
            await panel.send_json({"type": "ai_in"})
            after_viewer = await gather(phone, 0.4)
            still = (live.ai_out, live.out_reason)
            assert still == (True, "no_ais"), "a viewer's ai_in ended his no-AIs leave"
            await phone.send_json({"type": "ai_in"})
            await next_of(phone, "event", kind="ai_in")
            back = (live.ai_out, live.out_reason)
            await panel.send_json({"type": "ai_out"})         # a viewer's plain pause: its ai_in ends it
            await next_of(phone, "event", kind="ai_out")
            await panel.send_json({"type": "ai_in"})
            await next_of(phone, "event", kind="ai_in")
            plain = live.ai_out
            await panel.close()
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return sid, after_viewer, still, back, plain

    sid, after_viewer, still, back, plain = asyncio.run(scenario())
    assert not any(m.get("kind") == "ai_in" for m in after_viewer), after_viewer
    assert still == (True, "no_ais")
    assert back == (False, None)
    assert plain is False
    kinds = [e["kind"] for e in Session.find(sid).rows("events.jsonl") if e["kind"] in ("ai_out", "ai_in")]
    assert kinds == ["ai_out", "ai_in", "ai_out", "ai_in"]


# --- the Merge Captain's verification of 09eea77a (3:24 PM): items 3, 2 and 4 -----------------------------------------

def test_his_leave_during_a_viewers_plain_pause_keeps_its_reason(tmp_path, monkeypatch):
    """(item 3, privacy) A viewer's plain pause is already in place when his LEAVE on the no-AIs card lands: the session
    takes the reason (`out_reason` no_ais) and records his LEAVE as an `ai_out` event of its own, so the viewer's
    `ai_in` is then ignored (fix 5), a revive keeps the reason, and the gap runs from his LEAVE to his BACK. A
    viewer's `ai_out` with the reason changes nothing."""
    no_ais_env(tmp_path, monkeypatch)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            live = hub.live[sid]
            panel = await panel_of(client, sid)
            await panel.send_json({"type": "ai_out"})         # the viewer's plain pause
            paused = dt.datetime.fromisoformat((await next_of(phone, "event", kind="ai_out"))["at"])
            await panel.send_json({"type": "ai_out", "reason": "no_ais"})   # a viewer's reason: not his LEAVE
            await gather(phone, 0.2)
            viewers = live.out_reason
            asked = (paused - dt.timedelta(seconds=5)).isoformat()          # the request, made on the record
            await phone.send_json({"type": "ai_out", "reason": "no_ais", "by": "phone", "heard": "no ais here",
                                   "at": asked})                            # his LEAVE, a moment later
            seen = await gather(phone, 0.3)
            leave = next((m for m in seen if m.get("kind") == "ai_out"), None)
            assert leave is not None, "his LEAVE during a viewer's plain pause was swallowed: no reason, no event"
            status = [m for m in seen if m.get("type") == "status"][-1]
            await panel.send_json({"type": "ai_in"})          # the viewer comes back: ignored
            after_viewer = await gather(phone, 0.3)
            still = (live.ai_out, live.out_reason)
            assert still == (True, "no_ais"), "the viewer's ai_in ended his LEAVE"
            revived = server.out_reason(Session.find(sid))
            await phone.send_json({"type": "ai_in"})          # his BACK
            await next_of(phone, "event", kind="ai_in")
            await panel.close()
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return sid, viewers, leave, status, after_viewer, revived

    sid, viewers, leave, status, after_viewer, revived = asyncio.run(scenario())
    assert viewers is None
    assert leave["reason"] == "no_ais" and leave["by"] == "phone" and leave["heard"] == "no ais here"
    assert leave["requested_at"] and "talk" in leave
    assert status["ai_out"] is True and status["ai_out_reason"] == "no_ais"
    assert not any(m.get("kind") == "ai_in" for m in after_viewer)
    assert revived == "no_ais"
    events = Session.find(sid).rows("events.jsonl")
    assert [e["kind"] for e in events if e["kind"] in ("ai_out", "ai_in")] == ["ai_out", "ai_out", "ai_in"]
    found = rules.gaps(events)
    assert len(found) == 1 and found[0].left_at == leave["at"] and found[0].by == "phone" and found[0].back


@pytest.mark.parametrize("away", ["linked again", "after the grace stop"])
def test_his_kept_leave_from_offline_takes_the_reason_over_a_viewers_plain_pause(tmp_path, monkeypatch, away):
    """(the Pixel seat's hole, Dec 3 evening) The phone is offline; a viewer pauses the session plainly; the phone's
    own Schedule card is answered LEAVE and kept. On the phone's return (the same server, or after the grace stop and
    the reopening, read back from disk) the kept LEAVE takes the reason: the viewer's Back On is then refused. A
    second copy of the LEAVE changes nothing, and a plain pause over it never drops the reason."""
    no_ais_env(tmp_path, monkeypatch)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            await phone.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(phone, "ack", samples=8000)
            await phone.close()                               # offline
            panel = await panel_of(client, sid)
            await panel.send_json({"type": "ai_out"})         # the viewer's plain pause, the phone away
            await next_of(panel, "event", kind="ai_out")
            tapped = now_iso()                                # his LEAVE on the phone's own Schedule card, kept
            if away == "after the grace stop":
                await hub.live[sid].finalize(server.GRACE_REASON)
            await panel.close()
            phone = await client.ws_connect("/ws")
            await phone.send_json({"type": "resume", "session_id": sid})
            await next_of(phone, "resumed")
            status = await next_of(phone, "status")
            plain = (status["ai_out"], status["ai_out_reason"])
            live = hub.live[sid]
            panel = await panel_of(client, sid)
            await phone.send_json({"type": "ai_out", "reason": "no_ais", "by": "schedule", "at": tapped})
            seen = await gather(phone, 0.3)
            leave = next((m for m in seen if m.get("kind") == "ai_out"), None)
            assert leave is not None, "his kept LEAVE over a viewer's plain pause was swallowed"
            upgraded = [m for m in seen if m.get("type") == "status"][-1]["ai_out_reason"]
            await panel.send_json({"type": "ai_in"})          # the viewer's Back On: refused
            after_viewer = await gather(phone, 0.3)
            refused = (live.ai_out, live.out_reason)
            await phone.send_json({"type": "ai_out", "reason": "no_ais", "by": "schedule", "at": tapped})
            await phone.send_json({"type": "ai_out"})         # a second copy, then a plain pause: nothing changes
            again = await gather(phone, 0.3)
            kept = (live.ai_out, live.out_reason)
            await phone.send_json({"type": "ai_in"})          # his BACK
            await next_of(phone, "event", kind="ai_in")
            await panel.close()
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return sid, plain, leave, upgraded, after_viewer, refused, again, kept

    sid, plain, leave, upgraded, after_viewer, refused, again, kept = asyncio.run(scenario())
    assert plain == (True, None)
    assert leave["reason"] == "no_ais" and leave["by"] == "schedule" and "talk" in leave
    assert upgraded == "no_ais"
    assert not any(m.get("kind") == "ai_in" for m in after_viewer), after_viewer
    assert refused == (True, "no_ais")
    assert not any(m.get("kind") in ("ai_out", "ai_in") for m in again), again
    assert kept == (True, "no_ais")
    events = Session.find(sid).rows("events.jsonl")
    assert [e["kind"] for e in events if e["kind"] in ("ai_out", "ai_in")] == ["ai_out", "ai_out", "ai_in"]
    (gap,) = rules.gaps(events)
    assert gap.left_at == leave["at"] and gap.by == "schedule" and gap.back


def test_an_answer_whose_time_cannot_be_used_keeps_no_words(tmp_path, monkeypatch):
    """(item 2) An `at` sent but not usable (unreadable, with no offset, or more than a minute ahead) is no request
    time the server can check: the words are dropped rather than checked against now. With no `at` at all they are
    checked against now, as before (kept on the record)."""
    no_ais_env(tmp_path, monkeypatch)
    ahead = (dt.datetime.now().astimezone() + dt.timedelta(minutes=5)).isoformat()

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            await next_of(phone, "started")
            stays = []
            for at in ("not a time", "2026-12-04T10:00:00", ahead, None):
                msg = {"type": "no_ais_stay", "by": "phone", "heard": SECRET} | ({"at": at} if at else {})
                await phone.send_json(msg)
                stays.append(await next_of(phone, "event", kind="no_ais_stay"))
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return stays

    *unusable, missing = asyncio.run(scenario())
    assert all("heard" not in s for s in unusable), unusable
    assert missing["heard"] == SECRET


def test_a_stay_after_a_back_that_arrived_late_keeps_the_phones_figure(tmp_path, monkeypatch):
    """(item 4) He left 140 s ago, tapped BACK offline 100 s ago and it reached the server 10 s ago: the phone has
    recorded 160 s of a session begun 200 s ago. The bound is the wall time since its Start and the slack, never less
    the server's view of the time off, so the phone's true figure stands."""
    no_ais_env(tmp_path, monkeypatch)

    async def scenario():
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            await next_of(phone, "started")
            live = next(iter(hub.live.values()))
            now = dt.datetime.now().astimezone()
            live.meta["started_at"] = (now - dt.timedelta(seconds=200)).isoformat()
            live.session.append("events.jsonl", {"kind": "ai_out", "at": (now - dt.timedelta(seconds=140)).isoformat(),
                                                 "samples": 0})
            live.session.append("events.jsonl", {"kind": "ai_in", "at": (now - dt.timedelta(seconds=10)).isoformat(),
                                                 "samples": 0})
            await phone.send_json({"type": "no_ais_stay", "by": "phone", "heard": "no ais",
                                   "at": (now - dt.timedelta(seconds=30)).isoformat(), "samples": 160 * RATE})
            stay = await next_of(phone, "event", kind="no_ais_stay")
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return stay

    assert asyncio.run(scenario())["samples"] == 160 * RATE


def test_a_line_he_typed_in_a_viewers_pause_is_still_held_after_his_leave_inside_it(tmp_path, monkeypatch):
    """(the Merge Captain's verification of b3d09204, v7) A line typed during a viewer's plain pause is held for his
    return. His LEAVE inside that pause writes a second `ai_out` (item A); the held lines empty only at the first
    `ai_out` of a stretch off the record, so a revive still holds the line typed before his LEAVE."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    s = Session.create("personal", "gregorovich", "private", "file")
    for e in ({"kind": "ai_out", "at": "2026-12-04T10:00:00-08:00", "samples": 0},
              {"kind": "say", "at": "2026-12-04T10:00:05-08:00", "text": "remind me about Ada", "id": "s1"},
              {"kind": "ai_out", "at": "2026-12-04T10:00:08-08:00", "samples": 0, "reason": "no_ais"}):
        s.append("events.jsonl", e)
    assert [e["text"] for e in server.held_says(s)] == ["remind me about Ada"]
    s.append("events.jsonl", {"kind": "ai_in", "at": "2026-12-04T10:30:00-08:00", "samples": 0})
    s.append("events.jsonl", {"kind": "ai_out", "at": "2026-12-04T10:31:00-08:00", "samples": 0})
    assert server.held_says(s) == [], "a new stretch off the record holds nothing from the last one"
