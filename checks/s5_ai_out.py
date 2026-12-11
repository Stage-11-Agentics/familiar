"""S5 AI out: while out, the server takes no audio and makes no model request; the gap is logged in local time."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    Client,
    check_env,
    decode_pcm,
    fail,
    familiar,
    fixture,
    last_json,
    one_session,
    parse_local,
    passed,
    read_jsonl,
    run,
    server,
    sha,
    temp_home,
)

FRAME = 8000  # samples, half a second


async def raw_out(ws: str) -> str:
    """Audio sent while out must be discarded, unstored and unheard, and `ai_out` must bite within a second."""
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file",
                     sample_rate=16000)
        sid = (await c.expect("started"))["session_id"]
        tone = b"\x10\x00" * FRAME
        for i in range(4):
            await c.audio(i * FRAME, tone)
        await c.expect("ack", timeout=5, samples=4 * FRAME)
        t0 = time.monotonic()
        await c.send(type="ai_out")
        await c.expect("event", kind="ai_out", timeout=1)
        if time.monotonic() - t0 > 1.0:
            fail("ai_out took over a second to take effect")
        for i in range(4, 10):
            await c.audio(i * FRAME, tone)
            await asyncio.sleep(0.5)
        await c.send(type="ai_in")
        await c.expect("event", kind="ai_in")
        await c.audio(4 * FRAME, tone)
        await c.expect("ack", timeout=5, samples=5 * FRAME)
        await c.send(type="stop")
        await c.expect("stopped", timeout=10)
        return sid


def main() -> None:
    clip = fixture("talk-2min.flac")
    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stt", "fake", "--listener", "fake") as info:
            run(raw_out(info["ws"]))
            raw = one_session(home, "personal")
            size = (raw / "audio.pcm").stat().st_size
            if size != 5 * FRAME * 2:
                fail(f"audio sent while out was stored: audio.pcm is {size} bytes, expected {5 * FRAME * 2}")
            cp = familiar(["replay", str(clip), "--server", info["ws"], "--speed", "2", "--realm", "personal",
                           "--canon", "private", "--input", "file", "--pause-at", "40", "--resume-at", "70"],
                          env, timeout=180, check=True)
        sid = last_json(cp.stdout)["session_id"]
        d = next(p for p in (home / "personal" / "sessions").glob(f"*/{sid}"))
        events = read_jsonl(d / "events.jsonl")
        out = [e for e in events if e.get("kind") == "ai_out"]
        back = [e for e in events if e.get("kind") == "ai_in"]
        if len(out) != 1 or len(back) != 1:
            fail(f"expected one ai_out and one ai_in event, got {len(out)} and {len(back)}")
        t_out, t_in = parse_local(out[0]["at"], "ai_out.at"), parse_local(back[0]["at"], "ai_in.at")
        if not (t_in - t_out).total_seconds() >= 10:
            fail(f"the gap from ai_out to ai_in is {(t_in - t_out).total_seconds():.1f} s, expected about 15")
        requests = read_jsonl(d / "requests.jsonl")
        if not requests:
            fail("the fake listener recorded no requests at all, so the gap proves nothing")
        inside = [r for r in requests if t_out < parse_local(r["at"], "request.at") < t_in]
        if inside:
            fail(f"{len(inside)} model request(s) were made while out")
        expected = decode_pcm(clip, 0, 40) + decode_pcm(clip, 70, None)
        if sha((d / "audio.pcm").read_bytes()) != sha(expected):
            fail("stored audio is not the clip minus the paused span")
    passed("ai_out stops audio and requests within a second; the gap is logged with local times")


if __name__ == "__main__":
    main()
