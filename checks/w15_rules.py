"""W15 Rules: the conference's rules on the real server process (PROTOCOL.md, w15).

A request for no AIs heard in the transcript raises the phone's card (event `no_ais_ask`, by the server) and nothing
else: Familiar never leaves on its own (Atin, Dec 3, 9:16 AM: "those sorts of state change actions require user
interface on a card"). It keeps hearing until his LEAVE (`ai_out` reason `no_ais`), and everything before the leave
stays a normal recording (8:22 AM): shown, kept, in the digest. Off the record holds through a server crash (revived
from disk), the server's own stop after "producer never returned" and the reopening after it, until Atin's `ai_in`
(BACK ON THE RECORD). The digest says the gap with its reason and times. Ordinary talk about AI never asks. A talk under
way whose description asks for no AIs raises the card by the schedule (his STAY is logged); a request just before a
start is about the coming talk; a marked talk that began while he was paused asks once he is back. Fake listener and
scripted speech-to-text: no model, no fixture.
"""
import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from lib import (  # noqa: E402
    REPO,
    Client,
    check_env,
    fail,
    one_session,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    temp_home,
    tone_pcm,
)

sys.path.insert(0, str(REPO))
from familiar import digest, rules  # noqa: E402

FRAME = 8000                                  # samples: half a second


def step(msg: str) -> None:
    """One proven step; `passed` (which exits) is the last line."""
    print(f"ok: {msg}", flush=True)


GRACE_S = 3
TURNS = {"turns": [
    {"start": 0.0, "end": 1.5, "text": "Good morning and welcome to the first session."},
    {"start": 1.5, "end": 3.0, "text": "We have a full morning ahead."},
    {"start": 3.0, "end": 4.0, "text": "A world without AIs is hard to imagine now."},      # AI talk: stays
    {"start": 4.0, "end": 5.0, "text": "There is no recording of that talk, sadly."},
    {"start": 7.0, "end": 10.0, "text": "Before we begin, no AIs in this session please."},
    {"start": 10.0, "end": 11.5, "text": "Said after the request."},
]}
REQUEST = "Before we begin, no AIs in this session please."
AFTER = "Said after the request."             # before his LEAVE: a normal recording too
KEPT = ["Good morning and welcome to the first session.", "We have a full morning ahead.",
        "A world without AIs is hard to imagine now.", "There is no recording of that talk, sadly.", REQUEST, AFTER]
TONE = tone_pcm(FRAME / 16000)


async def frames(c: Client, first: int, last: int, *, realtime: bool = False) -> None:
    """Frames [first, last); in real time, as the phone sends them, when asked."""
    t0 = time.monotonic()
    for i in range(first, last):
        if realtime:
            await asyncio.sleep(max(0.0, t0 + (i - first) * FRAME / 16000 - time.monotonic()))
        await c.audio(i * FRAME, TONE)


def asks(msgs: list[dict]) -> list[dict]:
    return [m for m in msgs if m.get("type") == "event" and m.get("kind") == "no_ais_ask"]


async def heard_then_crash(ws: str, srv: dict) -> str:
    """The request heard in the room: the card is raised and the session stays on, hearing, until his LEAVE; all
    before the leave kept; then the server dies without a word."""
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file",
                     sample_rate=16000)
        sid = (await c.expect("started"))["session_id"]
        await frames(c, 0, 23, realtime=True)       # 11.5 s: the request ends at 10 s
        shown = [(await c.expect("transcript", timeout=10))["text"] for _ in KEPT]
        if shown != KEPT:
            fail(f"every line, the request and the line after it included, should show: {shown}")
        if not asks(c.seen):
            await c.expect("event", kind="no_ais_ask", timeout=10)
        raised = asks(c.seen)
        ask = raised[0]
        if len(raised) != 1 or ask.get("by") != "server" or "no ais" not in (ask.get("heard") or "") \
                or not ask.get("requested_at") or "reason" in ask:
            fail(f"one no_ais_ask, by server, with what it heard and when (talk about AI asks nothing): {raised}")
        if any(m.get("kind") == "ai_out" for m in c.seen):
            fail(f"the server left on its own: {[m for m in c.seen if m.get('kind') == 'ai_out']}")
        step("heard in the room: the card is raised (no_ais_ask, by server), still on the record and hearing; talk "
             "about AI raises nothing")
        await c.send(type="ai_out", reason="no_ais", by=ask["by"], heard=ask["heard"], at=ask["requested_at"])
        out = await c.expect("event", kind="ai_out", timeout=5)
        if out.get("reason") != "no_ais" or out.get("by") != "server" or out.get("heard") != ask["heard"]:
            fail(f"his LEAVE should say no_ais, by server, and what it heard: {out}")
        if {"excluded_from", "excluded_samples", "before"} & set(out):
            fail(f"nothing is sealed: the leave names no span left out: {out}")
        status = await c.expect("status", timeout=5, ai_out=True)
        if status.get("ai_out_reason") != "no_ais" or {"sealed", "struck", "no_ais_answer"} & set(status):
            fail(f"status should carry ai_out_reason no_ais and nothing of a seal: {status}")
        step("his LEAVE: off the record, reason no_ais, with the request's words and time")
    async with Client(ws) as v:
        await v.send(type="watch", session_id=sid)
        history = await v.drain(1.5)
        lines = [m["text"] for m in history if m.get("type") == "transcript"]
        if lines != KEPT:
            fail(f"a viewer after the leave should see every line before it: {lines}")
    step("a viewer attaching after the leave sees every line said before it")
    srv["proc"].kill()
    srv["proc"].wait(10)
    return sid


async def holds(ws: str, sid: str, home: Path) -> None:
    """Revived from disk, stopped by the grace, reopened: out, with its reason, every time; back only on ai_in."""
    async with Client(ws) as c:
        await c.send(type="resume", session_id=sid)
        resumed = await c.expect("resumed", timeout=10)
        status = await c.expect("status", timeout=5)
        if status.get("ai_out") is not True or status.get("ai_out_reason") != "no_ais":
            fail(f"after a crash the session should come back out, no_ais: {status}")
        if not resumed.get("paused_spans") or resumed["paused_spans"][-1].get("to") is not None:
            fail(f"resumed should name the open span: {resumed}")
    step("a server crash: the revived session is still off the record, reason no_ais")
    session = one_session(home, "personal")
    deadline = time.monotonic() + GRACE_S + 15
    while not any(e.get("reason") == "producer never returned" for e in read_jsonl(session / "events.jsonl")
                  if e.get("kind") == "stopped"):
        if time.monotonic() > deadline:
            fail("the server should stop the session itself once its producer stays away")
        await asyncio.sleep(0.5)
    async with Client(ws) as c:
        await c.send(type="resume", session_id=sid)
        await c.expect("resumed", timeout=10)
        status = await c.expect("status", timeout=5)
        if status.get("ai_out") is not True or status.get("ai_out_reason") != "no_ais":
            fail(f"reopened after 'producer never returned' the session should be out, no_ais: {status}")
        held = status["samples"]
        if held % FRAME:
            fail(f"the stored audio should end on a frame: {held}")
        await frames(c, held // FRAME, held // FRAME + 2)
        await asyncio.sleep(1)
        if one_session(home, "personal").joinpath("audio.pcm").stat().st_size // 2 != held:
            fail("audio sent while out after the reopening was stored")
        step("'producer never returned' and the reopening: still out, no_ais, no audio taken")
        await c.send(type="ai_in")
        back = await c.expect("event", kind="ai_in", timeout=5)
        status = await c.expect("status", timeout=5, ai_out=False)
        if status.get("ai_out_reason") is not None or back.get("samples") != held:
            fail(f"back on the record: no reason, samples {held}: {status} {back}")
        await c.audio(held, TONE)
        await c.expect("ack", timeout=5, samples=held + FRAME)
        await c.send(type="stop")
        await c.expect("stopped", timeout=20)
    step("back on the record only by his ai_in (BACK ON THE RECORD), and audio is taken again")


def the_record(home: Path) -> None:
    session = one_session(home, "personal")
    events = read_jsonl(session / "events.jsonl")
    gaps = rules.gaps(events)
    if len(gaps) != 1 or not gaps[0].back or gaps[0].by != "server":
        fail(f"one gap, by server, closed by his tap: {[g.as_dict() for g in gaps]}")
    out = next(e for e in events if e.get("kind") == "ai_out")
    if not out.get("requested_at") or out.get("talk") is not None:
        fail(f"the leave should say when it was asked, and no talk (none known): {out}")
    kinds = [e["kind"] for e in events if e.get("kind") in ("no_ais_ask", "ai_out", "ai_in")]
    if kinds != ["no_ais_ask", "ai_out", "ai_in"]:
        fail(f"the record should hold the card raised, his leave, his return: {kinds}")
    stored = [r["text"] for r in read_jsonl(session / "transcript.jsonl")]
    if stored != KEPT:
        fail(f"everything before his LEAVE, the request and the line after it included, kept: {stored}")
    text = "\n".join(digest.session_rows(session))
    if any(k not in text for k in KEPT) or "left: a speaker asked for no AIs" not in text:
        fail(f"the digest's lines should keep every line before the leave and say the gap:\n{text}")
    step("the record: the card raised, one gap with its reason closed by his tap; every line before the leave kept "
         "and in the digest, which says the gap")


def people_file(home: Path) -> Path:
    zone = ZoneInfo("America/Los_Angeles")
    now = dt.datetime.now(zone)
    start, end = now - dt.timedelta(minutes=5), now + dt.timedelta(minutes=25)

    def talk(title: str, description: str) -> dict:
        return {"date": start.date().isoformat(), "start": f"{start:%H:%M}", "end": f"{end:%H:%M}",
                "stage": "Stage 2", "title": title, "description": description}

    data = {"people": [
        {"name": "Wren Hollis", "slug": "wren-hollis",
         "talks": [talk("A circle without AIs", "An intimate circle. This session runs without AIs: AI agents, "
                                                "please leave for it.")]},
    ]}
    path = home / "people.json"
    path.write_text(json.dumps(data))
    return path


async def by_schedule(ws: str) -> None:
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="phosphor", canon="private", input="file",
                     sample_rate=16000)
        await c.expect("started")
        ask = await c.expect("event", kind="no_ais_ask", timeout=10)
        talk = ask.get("talk") or {}
        if ask.get("by") != "schedule" or talk.get("title") != "A circle without AIs" or not talk.get("until"):
            fail(f"a talk marked without AIs should raise the card by the schedule, with its end: {ask}")
        await c.send(type="no_ais_stay", by="schedule", at=ask["at"])     # his STAY
        stay = await c.expect("event", kind="no_ais_stay", timeout=5)
        if stay.get("by") != "schedule" or (stay.get("talk") or {}).get("title") != "A circle without AIs":
            fail(f"his STAY should be logged with the talk: {stay}")
        rest = await c.drain(2.0)
        if any(m.get("kind") in ("ai_out", "no_ais_ask") for m in c.seen if m is not ask) or \
                any(m.get("type") == "status" and m.get("ai_out") for m in c.seen):
            fail(f"after STAY: on the record and not asked again: {[m.get('kind') or m.get('type') for m in rest]}")
        await c.send(type="stop")
        await c.expect("stopped", timeout=20)
    step("by the schedule: a talk marked without AIs raises the card once and never leaves by itself; his STAY is "
         "logged")


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def texts(msgs: list[dict]) -> list[str]:
    return [m["text"] for m in msgs if m.get("type") == "transcript"]


def session_dir(home: Path, sid: str) -> Path:
    found = [d for d in session_dirs(home, "personal") if d.name == sid]
    if len(found) != 1:
        fail(f"no session folder for {sid}")
    return found[0]


async def start(c: Client) -> str:
    await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file", sample_rate=16000)
    return (await c.expect("started"))["session_id"]


BACKLOG = {"lag_s": 0.5, "turns": [                        # Whisper's backlog: half a second per half second
    {"start": 0.0, "end": 1.0, "text": "Said early, transcribed while out."},
    {"start": 2.0, "end": 3.0, "text": "Said just before the phone left, transcribed late."},
]}


async def backlog(ws: str, home: Path) -> None:
    """The phone's own leave with Whisper behind: what was said before it is a normal recording, shown and kept."""
    said = [t["text"] for t in BACKLOG["turns"]]
    async with Client(ws) as c:
        sid = await start(c)
        await frames(c, 0, 6)                         # 3 s at once, before the phone heard the request
        await c.expect("ack", timeout=5, samples=6 * FRAME)
        await c.send(type="ai_out", reason="no_ais", by="phone", heard="no ais", at=now_iso())
        await c.expect("event", kind="ai_out", timeout=5)
        await c.drain(4.0)                            # Whisper's backlog lands (some with the leave itself)
        seen = texts(c.seen)                          # every line the phone was sent while out
        await c.send(type="ai_in")
        await c.expect("event", kind="ai_in", timeout=5)
        history = await watched(ws, sid)
        await c.send(type="stop")
        await c.expect("stopped", timeout=15)
    stored = [r["text"] for r in read_jsonl(session_dir(home, sid) / "transcript.jsonl")]
    if seen != said or texts(history) != said or stored != said:
        fail(f"said before the leave: shown while out, kept for a viewer and on disk: {seen} {texts(history)} {stored}")
    step("a backlog said before the phone's leave and transcribed while out is shown, kept and seen by a viewer after")


async def watched(ws: str, sid: str) -> list[dict]:
    """What a viewer attaching now is sent, up to its status."""
    async with Client(ws) as v:
        await v.send(type="watch", session_id=sid)
        await v.expect("status", timeout=10)
        return list(v.seen)


FALSE = {"turns": [
    {"start": 0.0, "end": 1.0, "text": "Welcome back, everyone."},
    {"start": 2.0, "end": 3.5, "text": "No AIs in this session, please."},
]}


async def heard_ask(c: Client) -> dict:
    await start(c)
    await frames(c, 0, 8)
    return await c.expect("event", kind="no_ais_ask", timeout=10)


def two_talks(home: Path) -> Path:
    zone = ZoneInfo("America/Los_Angeles")
    now = dt.datetime.now(zone)
    soon = (now + dt.timedelta(minutes=2)).replace(second=0, microsecond=0)
    ago = now - dt.timedelta(minutes=30)

    def talk(a: dt.datetime, b: dt.datetime, title: str) -> dict:
        return {"date": a.date().isoformat(), "start": f"{a:%H:%M}", "end": f"{b:%H:%M}", "stage": "Stage 1",
                "title": title, "description": "A talk about how humans and AIs grow up together."}

    path = home / "people.json"
    path.write_text(json.dumps({"people": [
        {"name": "Ada Ending", "slug": "ada-ending", "talks": [talk(ago, soon, "The ending talk")]},
        {"name": "Bo Coming", "slug": "bo-coming", "talks": [talk(soon, soon + dt.timedelta(minutes=30),
                                                                  "The coming talk")]}]}))
    return path


async def coming(ws: str) -> None:
    """Back to back, a request a minute or two before the start is about the coming talk."""
    async with Client(ws) as c:
        ask = await heard_ask(c)
        await c.send(type="ai_out", reason="no_ais", by="server", heard=ask.get("heard"), at=ask["requested_at"])
        out = await c.expect("event", kind="ai_out", timeout=5)
        await c.send(type="stop")
        await c.expect("stopped", timeout=15)
    for what, msg in (("card", ask), ("leave", out)):
        if (msg.get("talk") or {}).get("title") != "The coming talk" or not (msg.get("talk") or {}).get("until"):
            fail(f"a request just before a start should be about the coming talk, with its end ({what}): {msg}")
    step("a request just before a scheduled start is about the coming talk, on the card and the leave (its `until` "
         "for the phone's confirm)")


async def paused_then_crash(ws: str, srv: dict) -> str:
    async with Client(ws) as c:
        sid = await start(c)
        await frames(c, 0, 2)
        await c.send(type="ai_out")                   # his own pause
        await c.expect("event", kind="ai_out", timeout=5)
    srv["proc"].kill()
    srv["proc"].wait(10)
    return sid


async def back_into_a_marked_talk(ws: str, sid: str) -> None:
    """F6: revived while paused, with a marked talk under way: no card while he is out; it is raised as he comes
    back."""
    async with Client(ws) as c:
        await c.send(type="resume", session_id=sid)
        await c.expect("resumed", timeout=10)
        status = await c.expect("status", timeout=5)
        if status.get("ai_out") is not True or status.get("ai_out_reason") is not None:
            fail(f"revived, his own pause holds: {status}")
        early = await c.drain(1.5)
        if any(m.get("kind") in ("ai_out", "no_ais_ask") for m in early):
            fail(f"out by his own pause, the schedule should neither ask nor leave: {early}")
        await c.send(type="ai_in")
        await c.expect("event", kind="ai_in", timeout=5)
        ask = await c.expect("event", kind="no_ais_ask", timeout=5)
        if ask.get("by") != "schedule" or (ask.get("talk") or {}).get("title") != "A circle without AIs":
            fail(f"back on the record inside a talk marked without AIs: the card by the schedule: {ask}")
        if any(m.get("kind") == "ai_out" for m in c.seen):
            fail("the schedule left on its own")
        await c.send(type="stop")
        await c.expect("stopped", timeout=20)
    step("a marked talk that began while he was paused (a revive in between) raises the card once he is back, and "
         "never leaves by itself")


def main() -> None:
    with temp_home("familiar-w15-") as home:
        ref = home / "turns.json"
        ref.write_text(json.dumps(TURNS))
        env = check_env(home, extra={"FAMILIAR_GRACE_S": str(GRACE_S)})
        env.pop("FAMILIAR_PEOPLE", None)
        args = ("--stt", f"script:{ref}", "--listener", "fake")
        with server(env, *args) as srv:
            sid = run(heard_then_crash(srv["ws"], srv))
        with server(env, *args) as srv:
            run(holds(srv["ws"], sid, home))
        the_record(home)
    with temp_home("familiar-w15-") as home:
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people_file(home))})
        with server(env, "--stt", "fake", "--listener", "fake") as srv:
            run(by_schedule(srv["ws"]))
    with temp_home("familiar-w15-") as home:
        ref = home / "backlog.json"
        ref.write_text(json.dumps(BACKLOG))
        env = check_env(home)
        env.pop("FAMILIAR_PEOPLE", None)
        with server(env, "--stt", f"script:{ref}", "--listener", "fake") as srv:
            run(backlog(srv["ws"], home))
    with temp_home("familiar-w15-") as home:
        ref = home / "false.json"
        ref.write_text(json.dumps(FALSE))
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(two_talks(home))})
        with server(env, "--stt", f"script:{ref}", "--listener", "fake") as srv:
            run(coming(srv["ws"]))
    with temp_home("familiar-w15-") as home:
        env = check_env(home)
        env.pop("FAMILIAR_PEOPLE", None)
        with server(env, "--stt", "fake", "--listener", "fake") as srv:
            sid = run(paused_then_crash(srv["ws"], srv))
        env["FAMILIAR_PEOPLE"] = str(people_file(home))
        with server(env, "--stt", "fake", "--listener", "fake") as srv:
            run(back_into_a_marked_talk(srv["ws"], sid))
    passed("W15 rules: a card on no AIs and none on AI talk, out only by his LEAVE, everything before it kept, held "
           "across a crash and the grace until his tap, the card by the schedule (a coming talk, a marked talk after "
           "his pause), his STAY logged")


if __name__ == "__main__":
    main()
