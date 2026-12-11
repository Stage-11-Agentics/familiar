"""S7 Realm and consent: no realm, no session; a company session takes no audio before consent; company
sessions write only under the company store.

Audio sent before the consent tap differs from audio sent after it, so the stored audio must be exactly the
post-consent audio (a raw session) or the clip from the consent second on (a replay). Unique markers go into the
company sessions' input label, consent note and typed text; none may appear in any file outside the company store,
the server's own log included, and the only files outside it are that log and the server's ready files.
"""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    RATE,
    Client,
    check_env,
    decode_pcm,
    fail,
    familiar,
    fixture,
    last_json,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    temp_home,
)

FRAME = 8000
CONSENT_AT = 5
MARKS = {"input": "co-input-q7v2k9", "note": "co-consent-x4m8r1", "say": "co-typed-b6n3w5"}


def block(value: int) -> bytes:
    """Half a second of one constant sample value: each frame is identifiable in the stored audio."""
    return struct.pack("<h", value) * FRAME


async def company(ws: str) -> str:
    async with Client(ws) as c:
        await c.send(type="start", realm="company", agent="gregorovich", input=f"file-{MARKS['input']}",
                     sample_rate=16000)
        sid = (await c.expect("started"))["session_id"]
        for i in range(4):
            await c.audio(i * FRAME, block(1000 + i))                # before consent: never stored
        await c.expect("error", code="consent_required", timeout=5)
        await c.send(type="consent", note=f"everyone present agreed {MARKS['note']}")
        await c.expect("event", kind="consent")
        for i in range(4):
            await c.audio(i * FRAME, block(2000 + i))                # after consent: stored, exactly
        await c.expect("ack", timeout=5, samples=4 * FRAME)
        await c.send(type="say", text=f"a note for the agent {MARKS['say']}")
        await c.expect("event", kind="say")
        await c.send(type="stop")
        await c.expect("stopped", timeout=10)
        return sid


def outside(home: Path) -> None:
    """Nothing of a company session outside the company store: only the server's log and ready files are there, and
    no marker is in any of them."""
    inside = b"".join(p.read_bytes() for p in (home / "company").rglob("*") if p.is_file())
    missing = [m for m in MARKS.values() if m.encode() not in inside]
    if missing:
        fail(f"the company store does not hold the markers {missing}, so their absence elsewhere proves nothing")
    for p in home.rglob("*"):
        if not p.is_file() or p.relative_to(home).parts[0] == "company":
            continue
        rel = str(p.relative_to(home))
        if p.name.startswith("ready-") and p.suffix == ".json":
            ready = json.loads(p.read_text())
            if set(ready) != {"url", "ws", "pid", "warm_s"}:
                fail(f"{rel} is not the server's ready file ({{url, ws, pid, warm_s}})")
            warm = ready["warm_s"]
            if isinstance(warm, bool) or not isinstance(warm, (int, float)) or warm != 0:
                fail(f"{rel}: warm_s is {warm!r}; S7 runs the fake STT, which has nothing to warm (0)")
        elif rel != "serve.log":
            fail(f"company sessions wrote outside the company store: {rel}")
        leaked = [m for m in MARKS.values() if m.encode() in p.read_bytes()]
        if leaked:
            fail(f"company content {leaked} escaped the company store into {rel}")


def main() -> None:
    clip = fixture("talk-2min.flac")
    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stt", "fake", "--listener", "fake") as info:
            cp = familiar(["replay", str(clip), "--server", info["ws"], "--speed", "8", "--input", "file",
                           "--stop-after", "5"], env, timeout=60)
            if cp.returncode != 2:
                fail(f"a replay without --realm exited {cp.returncode}, expected 2 (refused)")
            if session_dirs(home):
                fail("a session without a realm left a session folder")
            raw_sid = run(company(info["ws"]))
            cp = familiar(["replay", str(clip), "--server", info["ws"], "--speed", "8", "--realm", "company",
                           "--input", f"file-{MARKS['input']}", "--consent-at", str(CONSENT_AT)], env, timeout=120,
                          check=True)
            sid = last_json(cp.stdout)["session_id"]
        dirs = {d.name: d for d in session_dirs(home, "company")}
        if set(dirs) != {raw_sid, sid}:
            fail(f"expected the two company sessions {raw_sid} and {sid}, found {sorted(dirs)}")
        for d in dirs.values():
            if json.loads((d / "session.json").read_text()).get("realm") != "company":
                fail(f"{d.name}/session.json does not record realm company")
            if "consent" not in [e.get("kind") for e in read_jsonl(d / "events.jsonl")]:
                fail(f"{d.name}: no consent event")
        stored = (dirs[raw_sid] / "audio.pcm").read_bytes()
        if stored != b"".join(block(2000 + i) for i in range(4)):
            pre = any(block(1000 + i)[:64] in stored for i in range(4))
            fail(f"the raw company session stored {len(stored) // 2} samples that are not exactly the audio sent after "
                 f"consent{' (it holds audio sent before consent)' if pre else ''}")
        if (dirs[sid] / "audio.pcm").read_bytes() != decode_pcm(clip)[CONSENT_AT * RATE * 2:]:
            fail(f"the replayed company session's audio is not the clip from second {CONSENT_AT}, when consent came")
        outside(home)
    passed("no realm is refused; consent gates company audio (only post-consent audio is stored); company sessions "
           "write only under company/, and none of their content reaches the server's log")


if __name__ == "__main__":
    main()
