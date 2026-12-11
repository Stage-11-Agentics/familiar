"""T1 One canon: every session and request uses the private canon, byte for byte; any other canon is refused.

On the synthetic canon: (a) `familiar request --realm personal|company --transcript` prints a request whose system
prompt is the canon file's bytes, verbatim, and has no `tools` key; (b) `start` with any canon but `private` (an
explicit JSON null included) is refused with `canon_refused` and the socket closes, opening no session; `replay
--canon public` exits 2; `start` with no canon or with `private` opens in both realms (company after consent) and
answers `canon: private`; (c) a replayed session per realm on `serve --stt fake --listener fake` writes request rows
whose `system_sha256` is the canon file's sha256, and on `--listener live` pointed at a local recording Messages
endpoint (no network, no model) every request sent carries the canon's bytes as its system prompt, the typed text in
a user turn, and its row the sha256 of what was sent; (d) `familiar canon public`, `request --canon public` and
`listen --canon public` exit 2; (e) FAMILIAR_CANON_PUBLIC naming another well-formed canon changes nothing.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    SYNTHETIC_CANON,
    Client,
    Recorder,
    check_env,
    fail,
    familiar,
    last_json,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    sha,
    system_text,
    temp_home,
    tone_pcm,
    write_wav,
)

REF = {"turns": [{"start": 0.0, "end": 4.0, "text": "So the question is how agents should share a room."},
                 {"start": 4.5, "end": 9.0, "text": "And whether the room should remember any of it."}]}
START = {"agent": "gregorovich", "input": "file", "sample_rate": 16000}
HALF_SECOND = 8000
TYPED = "t1 typed note {realm} 4c7e"


def decoy(home: Path) -> Path:
    """A well-formed canon that is not the private one: voice and covenant only, as the public canon was."""
    text = SYNTHETIC_CANON.read_text()
    path = home / "decoy-public.md"
    path.write_text(text[:text.index("# III · the knowing")]
                    + "# III · the knowing\n\n*(a decoy: the public canon, which no longer exists)*\n")
    return path


def requests(env: dict, ref: Path) -> dict[str, str]:
    """(a): the request for each realm; returns its stdout per realm."""
    out = {}
    for realm in ("personal", "company"):
        cp = familiar(["request", "--realm", realm, "--transcript", str(ref)], env, timeout=60)
        if cp.returncode != 0:
            fail(f"`familiar request --realm {realm} --transcript ...` exited {cp.returncode}: "
                 f"{(cp.stderr or cp.stdout).strip()[-300:]}")
        req = json.loads(cp.stdout)
        if system_text(req).encode() != SYNTHETIC_CANON.read_bytes():
            fail(f"{realm}: the request's system prompt is not the canon file's bytes, verbatim")
        if "tools" in req:
            fail(f"{realm}: a listener request carries a `tools` key (Hearth: never)")
        out[realm] = cp.stdout
    return out


def refusals(env: dict, ref: Path, home: Path) -> None:
    """(d): no command reaches another canon, even with a well-formed FAMILIAR_CANON_PUBLIC set."""
    draft = home / "public-draft.md"
    cp = familiar(["canon", "public", "--out", str(draft)], env, timeout=60)
    if cp.returncode != 2 or draft.exists():
        fail(f"`familiar canon public --out ...` exited {cp.returncode} (wrote a draft: {draft.exists()}), expected 2")
    for realm in ("personal", "company"):
        cp = familiar(["request", "--realm", realm, "--canon", "public", "--transcript", str(ref)], env, timeout=60)
        if cp.returncode != 2:
            fail(f"`familiar request --realm {realm} --canon public` exited {cp.returncode}, expected 2")
    out = home / "listen-public"
    cp = familiar(["listen", str(ref), "--out", str(out), "--realm", "personal", "--listener", "fake",
                   "--canon", "public"], env, timeout=60)
    if cp.returncode != 2:
        fail(f"`familiar listen ... --canon public` exited {cp.returncode}, expected 2")


async def first_reply(c: Client) -> dict:
    """The server's answer to a `start`: `started` or `error`."""
    for _ in range(20):
        msg = await c.next(10)
        if msg is None or msg.get("type") in ("started", "error", "__closed__"):
            return msg or {"type": "__timeout__"}
    return {"type": "__no_answer__"}


async def starts(ws: str, home: Path) -> None:
    """(b) over the socket."""
    before = len(session_dirs(home))
    for realm in ("personal", "company"):
        for canon in ("public", "guest", None):                    # None: an explicit JSON null, not an omission
            async with Client(ws) as c:
                await c.send(type="start", realm=realm, canon=canon, **START)
                await c.refused("canon_refused")
    if len(session_dirs(home)) != before:
        fail("a start refused for its canon left a session folder")
    for realm in ("personal", "company"):
        for canon in (None, "private"):
            async with Client(ws) as c:
                await c.send(type="start", realm=realm, **({"canon": canon} if canon else {}), **START)
                started = await first_reply(c)
                if started.get("type") != "started":
                    fail(f"`start` {realm} with canon {canon!r} was answered {started}, expected started")
                if started.get("canon") != "private":
                    fail(f"`start` {realm} with canon {canon!r} answered canon {started.get('canon')!r}, not private")
                if realm == "company":
                    await c.send(type="consent", note="everyone present agreed")
                    await c.expect("event", kind="consent")
                await c.audio(0, tone_pcm(0.5))
                await c.expect("ack", timeout=5, samples=HALF_SECOND)
                await c.send(type="stop")
                await c.expect("stopped", timeout=10)


def sessions(env: dict, ws: str, clip: Path, short: Path, home: Path) -> int:
    """(b) for replay, and (c): a replayed session per realm; every request row carries the canon's sha256."""
    cp = familiar(["replay", str(short), "--server", ws, "--speed", "20", "--realm", "personal", "--canon", "public",
                   "--input", "file"], env, timeout=60)
    if cp.returncode != 2:
        fail(f"`replay --canon public` exited {cp.returncode}, expected 2 (refused)")
    want = sha(SYNTHETIC_CANON.read_bytes())
    runs = {"personal": ["--realm", "personal", "--canon", "private"],
            "company": ["--realm", "company", "--consent-at", "0"]}
    rows = 0
    for realm, flags in runs.items():
        cp = familiar(["replay", str(clip), "--server", ws, "--speed", "25", "--input", "file", *flags], env,
                      timeout=120)
        if cp.returncode != 0:
            fail(f"`replay {' '.join(flags)}` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-300:]}")
        sid = last_json(cp.stdout)["session_id"]
        found = [d for d in session_dirs(home, realm) if d.name == sid]
        if not found:
            fail(f"no {realm} session folder for {sid}")
        d = found[0]
        if json.loads((d / "session.json").read_text()).get("canon") != "private":
            fail(f"{realm}: session.json does not record canon private")
        got = read_jsonl(d / "requests.jsonl")
        if not got:
            fail(f"{realm}: the fake listener recorded no request rows, so system_sha256 proves nothing")
        wrong = [r.get("system_sha256") for r in got if r.get("system_sha256") != want]
        if wrong:
            fail(f"{realm}: {len(wrong)} of {len(got)} request rows lack the canon's sha256 as system_sha256 "
                 f"(first: {wrong[0]!r}, want {want[:12]}...)")
        rows += len(got)
    return rows


async def live_session(ws: str, home: Path, realm: str) -> Path:
    async with Client(ws) as c:
        await c.send(type="start", realm=realm, **START)
        sid = (await c.wait("started", 10))["session_id"]
        if realm == "company":
            await c.send(type="consent", note="everyone present agreed")
            await c.wait("event", 5, kind="consent")
        await c.send(type="say", text=TYPED.format(realm=realm))
        d = next((x for x in session_dirs(home, realm) if x.name == sid), None)
        if d is None:
            fail(f"no {realm} session folder for {sid}")
        deadline = time.monotonic() + 15
        while not read_jsonl(d / "requests.jsonl"):
            if time.monotonic() > deadline:
                fail(f"{realm}: the live listener wrote no request row within 15 s of a `say`")
            await asyncio.sleep(0.1)
        await c.send(type="stop")
        await c.wait("stopped", 20)
    return d


def live(env: dict, home: Path) -> int:
    """(c) at the transport: what the live listener actually sends, captured by a local recording endpoint."""
    canon = SYNTHETIC_CANON.read_bytes()
    total = 0
    with Recorder() as rec:
        lenv = {**env, **rec.env(home)}
        with server(lenv, "--stt", "fake", "--listener", "live") as info:
            for realm in ("personal", "company"):
                first = len(rec.requests)
                d = run(live_session(info["ws"], home, realm))
                sent, rows = rec.requests[first:], read_jsonl(d / "requests.jsonl")
                if not sent:
                    fail(f"{realm}: the live listener sent no request to the recording endpoint")
                for req in sent:
                    if system_text(req).encode() != canon:
                        fail(f"{realm}: a request the live listener sent does not carry the canon's bytes as its "
                             f"system prompt")
                    if "tools" in req:
                        fail(f"{realm}: a request the live listener sent carries a `tools` key")
                typed = TYPED.format(realm=realm)
                turns = json.dumps(sent[0].get("messages"), ensure_ascii=False)
                if typed not in turns or typed in system_text(sent[0]):
                    fail(f"{realm}: the typed text is not in the first request's user turn")
                if len(rows) != len(sent):
                    fail(f"{realm}: {len(sent)} requests reached the endpoint; requests.jsonl holds {len(rows)} rows")
                for req, row in zip(sent, rows, strict=True):
                    if row.get("system_sha256") != sha(system_text(req).encode()):
                        fail(f"{realm}: a live request row's system_sha256 {row.get('system_sha256')!r} is not the "
                             f"sha256 of the system prompt it sent")
                total += len(sent)
    return total


def main() -> None:
    with temp_home() as home:
        ref = home / "ref.json"
        ref.write_text(json.dumps(REF))
        env = check_env(home)
        plain = requests(env, ref)
        env = check_env(home, extra={"FAMILIAR_CANON_PUBLIC": str(decoy(home))})
        if requests(env, ref) != plain:
            fail("FAMILIAR_CANON_PUBLIC changed the printed request")
        refusals(env, ref, home)
        clip, short = write_wav(home / "tone-100s.wav", 100), write_wav(home / "tone-4s.wav", 4)
        with server(env, "--stt", "fake", "--listener", "fake") as info:
            run(starts(info["ws"], home))
            rows = sessions(env, info["ws"], clip, short, home)
        sent = live(env, home)
    passed(f"one canon: requests carry the canon's bytes in both realms; public, other and null canons refused at "
           f"start, replay, request, listen and `canon public`; {rows} fake and {sent} live request rows carry the "
           f"sha256 of the system prompt sent; FAMILIAR_CANON_PUBLIC changes nothing")


if __name__ == "__main__":
    main()
