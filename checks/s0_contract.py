"""S0 Seams: the session protocol (PROTOCOL.md) holds against `familiar serve --stub`."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import Client, check_env, fail, one_session, parse_local, passed, read_jsonl, run, server, temp_home

HALF_SECOND = b"\x00\x00" * 8000
KINDS = {"comment", "question", "fact", "remember"}


async def refusals(ws: str) -> None:
    for start, code in (({}, "realm_required"), ({"realm": "work"}, "realm_invalid"),
                        ({"realm": "company", "canon": "public"}, "canon_refused")):
        async with Client(ws) as c:
            msg = {"agent": "gregorovich", "input": "file", "sample_rate": 16000, **start}
            await c.send(type="start", **msg)
            await c.refused(code)
    async with Client(ws) as c:
        await c.send(type="resume", session_id="no-such-session")
        await c.expect("error", code="unknown_session")
    async with Client(ws) as c:
        await c.ws.send_str("not json")
        await c.expect("error", code="bad_message")


async def session(ws: str) -> tuple[str, int]:
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file",
                     sample_rate=16000)
        started = await c.expect("started")
        sid = started["session_id"]
        if started.get("next_sample") != 0:
            fail(f"started.next_sample is {started.get('next_sample')}, expected 0")
        for i in range(12):
            await c.audio(i * 8000, HALF_SECOND)
        await c.expect("ack", timeout=5, samples=96000)
        await c.audio(0, HALF_SECOND)                       # already held: trimmed, never stored twice
        await c.audio(200000, HALF_SECOND)                  # past next_sample: the server asks for the gap
        need = await c.expect("need")
        if need.get("from_sample") != 96000:
            fail(f"need.from_sample is {need.get('from_sample')}, expected 96000")
        lines = [m for m in c.seen if m.get("type") == "transcript"]
        while len(lines) < 2:
            lines.append(await c.expect("transcript", timeout=5))
        for m in lines:
            for k in ("id", "text", "audio_start", "audio_end", "final", "emitted_at"):
                if k not in m:
                    fail(f"transcript message lacks `{k}`: {m}")
            parse_local(m["emitted_at"], "transcript.emitted_at")
        for i in range(3):
            await c.send(type="say", text=f"note {i}")
        card = await c.expect("card", timeout=10)
        if card.get("kind") not in KINDS or not card.get("text") or "emitted_at" not in card:
            fail(f"card is not valid: {card}")
        await c.send(type="ai_out")
        await c.expect("event", kind="ai_out")
        await c.send(type="ai_in")
        await c.expect("event", kind="ai_in")
        if not any(m.get("type") == "status" for m in c.seen):
            await c.expect("status", timeout=5)
        # drop the socket without stop
    async with Client(ws) as c:
        await c.send(type="resume", session_id=sid)
        resumed = await c.expect("resumed")
        if resumed.get("next_sample") != 96000:
            fail(f"resumed.next_sample is {resumed.get('next_sample')}, expected 96000")
        await c.audio(96000, HALF_SECOND)
        await c.expect("ack", timeout=5, samples=104000)
        async with Client(ws) as viewer:
            await viewer.send(type="watch", session_id=sid)
            first = await viewer.expect("transcript", timeout=5)
            await viewer.send(type="rendered", id=first["id"])
            await viewer.expect("card", timeout=5)
            await c.send(type="stop")
            await c.expect("stopped", timeout=10, session_id=sid)
        return sid, 104000


def main() -> None:
    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stub") as info:
            ws = info["ws"]
            run(refusals(ws))
            sid, samples = run(session(ws))
        d = one_session(home, "personal")
        meta = json.loads((d / "session.json").read_text())
        for k in ("session_id", "realm", "agent", "canon", "input", "sample_rate", "started_at", "stopped_at"):
            if k not in meta:
                fail(f"session.json lacks `{k}`")
        if meta["session_id"] != sid or meta["realm"] != "personal":
            fail(f"session.json does not match the session: {meta}")
        parse_local(meta["started_at"], "session.started_at")
        size = (d / "audio.pcm").stat().st_size if (d / "audio.pcm").exists() else -1
        if size != samples * 2:
            fail(f"audio.pcm holds {size} bytes, expected {samples * 2}")
        kinds = [e.get("kind") for e in read_jsonl(d / "events.jsonl")]
        for k in ("started", "say", "ai_out", "ai_in", "stopped"):
            if k not in kinds:
                fail(f"events.jsonl lacks `{k}`: {kinds}")
        for e in read_jsonl(d / "events.jsonl"):
            parse_local(e.get("at"), f"event {e.get('kind')}.at")
        if len(read_jsonl(d / "transcript.jsonl")) < 2 or not read_jsonl(d / "cards.jsonl"):
            fail("transcript.jsonl or cards.jsonl is empty")
        if not read_jsonl(d / "renders.jsonl"):
            fail("renders.jsonl has no row for the viewer's `rendered`")
        if not (d / "requests.jsonl").exists():
            fail("requests.jsonl is missing (the fake listener records each trigger)")
    passed("the protocol holds against the stub: refusals, audio and acks, gaps, transcript, cards, events, "
           "resume, watch, render, stop, the session folder")


if __name__ == "__main__":
    main()
