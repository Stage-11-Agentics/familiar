"""V1 Two voices (the server): a session's agent is `gregorovich` (the default) or `phosphor`, each with its own canon.

Synthetic canons only: checks/fixtures/canon.md as FAMILIAR_CANON_PRIVATE (GregorOvich's) and
checks/fixtures/canon-phosphor.md as FAMILIAR_CANON_PHOSPHOR. Every server runs with HOME a fresh empty directory, so
no path under `~` can reach a real canon.

(a) Answers: `start` with agent `phosphor` is answered `started` {agent: phosphor, canon: private}, and its `status`,
`started` event and session.json say the same; with agent `gregorovich`, or no agent, the session is GregorOvich's,
as before. (b) Refusal: any other agent (an unknown name, a capitalised one, one with a trailing space, the empty
string, JSON null, a number) is answered `agent_invalid`, then the socket closes, opening no session folder.
(c) At the transport, on `serve --stt off --listener live` pointed at a local recording Messages endpoint (no network,
no model): a GregorOvich session with no agent field, a Phosphor session and a GregorOvich session naming its agent,
all open at once, each type their own line. Every request the listener sends is one session's (it carries that
session's line), has that session's agent's canon bytes as its system prompt verbatim, no `tools`, and nothing of the
other agent's canon anywhere; each session's request rows match what it sent, one for one, with `system_sha256` the
sha256 of the prompt sent (its agent's canon file). (d) The default: with FAMILIAR_CANON_PHOSPHOR unset, Phosphor's
canon is ~/.gregorovich/hearth-phosphor/canon.md (here under the temporary HOME, a variant of the synthetic canon with
its own hash), on `serve --stt fake --listener fake`: a casual Phosphor session's request rows carry that file's
sha256, and the line it offers to say is a card with `would_say`, in the session's voice (no other `agent` on it), that
a keep never speaks (Atin, Dec 5: the server sends no `proposal` and no `speak`); `replay --agent phosphor` opens a
Phosphor session whose rows carry the same hash.

Run: `uv run --frozen python checks/v1_voices.py` (Hyperion or Atlas; no MLX, no model, no network). About 20 s.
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
    write_wav,
)

PHOSPHOR_CANON = Path(__file__).parent / "fixtures" / "canon-phosphor.md"
DEFAULT_PHOSPHOR = Path(".gregorovich") / "hearth-phosphor" / "canon.md"      # under HOME
BASE = {"realm": "personal", "input": "file", "sample_rate": 16000}
BAD_AGENTS = ("glados", "Phosphor", "phosphor ", "", None, 7)
# A line of each synthetic canon that is in no other: a request that carries it carries that canon.
MARKS = {"gregorovich": "SYNTHETIC-KNOWING-SELF-3K9", "phosphor": "SYNTHETIC-PHOSPHOR-KNOWING-SELF-9J6"}
TYPED = "v1 typed line {n} for the {agent} session 7d1f"


def canons() -> dict[str, bytes]:
    return {"gregorovich": SYNTHETIC_CANON.read_bytes(), "phosphor": PHOSPHOR_CANON.read_bytes()}


def env_for(home: Path, *, phosphor: Path | None) -> dict:
    """check_env with HOME a fresh empty directory under `home`; FAMILIAR_CANON_PHOSPHOR the given file, or unset (the
    default, under that HOME)."""
    fake_home = home / "home"
    fake_home.mkdir(exist_ok=True)
    env = check_env(home, extra={"HOME": str(fake_home)})
    env.pop("FAMILIAR_CANON_PHOSPHOR", None)
    if phosphor is not None:
        env["FAMILIAR_CANON_PHOSPHOR"] = str(phosphor)
    return env


def folder(home: Path, sid: str) -> Path:
    found = [d for d in session_dirs(home) if d.name == sid]
    if not found:
        fail(f"no session folder for {sid}")
    return found[0]


async def first_reply(c: Client) -> dict:
    """The server's answer to a `start`: `started`, `error`, a close, or a timeout."""
    for _ in range(20):
        msg = await c.next(10)
        if msg is None:
            return {"type": "__timeout__"}
        if msg.get("type") in ("started", "error", "__closed__"):
            return msg
    return {"type": "__no_answer__"}


async def answers(ws: str, home: Path) -> list[str]:
    """(a): phosphor opens a Phosphor session; gregorovich, named or not, a GregorOvich session as before."""
    out = []
    for agent in ("phosphor", "gregorovich", None):
        want = agent or "gregorovich"
        async with Client(ws) as c:
            await c.send(type="start", **BASE, **({"agent": agent} if agent else {}))
            started = await first_reply(c)
            if started.get("type") != "started":
                fail(f"`start` with agent {agent!r} was answered {started}; want `started` (agent {want})")
            if started.get("agent") != want or started.get("canon") != "private":
                fail(f"`start` with agent {agent!r} answered agent {started.get('agent')!r}, canon "
                     f"{started.get('canon')!r}; want agent {want!r}, canon 'private'")
            sid = started["session_id"]
            status = await c.wait("status", 5, session_id=sid)
            if status.get("agent") != want:
                fail(f"the {want} session's status says agent {status.get('agent')!r}")
            await c.send(type="stop")
            await c.wait("stopped", 10)
        d = folder(home, sid)
        meta = json.loads((d / "session.json").read_text())
        if meta.get("agent") != want or meta.get("canon") != "private":
            fail(f"the {want} session's session.json says agent {meta.get('agent')!r}, canon {meta.get('canon')!r}")
        ev = [e for e in read_jsonl(d / "events.jsonl") if e.get("kind") == "started"]
        if len(ev) != 1 or ev[0].get("agent") != want:
            fail(f"the {want} session's `started` event is {ev}; want one, with agent {want!r}")
        out.append(want)
    return out


async def refusals(ws: str, home: Path) -> int:
    """(b): any other agent is `agent_invalid`, then the socket closes; no session folder."""
    before = len(session_dirs(home))
    for agent in BAD_AGENTS:
        async with Client(ws) as c:
            await c.send(type="start", agent=agent, **BASE)
            reply = await first_reply(c)
            if reply.get("type") != "error" or reply.get("code") != "agent_invalid":
                fail(f"`start` with agent {agent!r} was answered {reply}; want error `agent_invalid`, then close")
            after = await c.next(5)
            if after is None:
                fail(f"the socket was still open 5 s after refusing agent {agent!r}; a refused start closes it")
            if after.get("type") != "__closed__":
                fail(f"after refusing agent {agent!r} the server sent {after} instead of closing")
    if len(session_dirs(home)) != before:
        fail("a start refused for its agent left a session folder")
    return len(BAD_AGENTS)


async def together(ws: str, home: Path) -> list[tuple[str, str, Path]]:
    """(c) driving: three sessions open at once, each types its own line; returns (agent, typed, folder) each."""
    plan = [("gregorovich", None), ("phosphor", "phosphor"), ("gregorovich", "gregorovich")]
    async with Client(ws) as c0, Client(ws) as c1, Client(ws) as c2:
        clients = [c0, c1, c2]
        sids = []
        for c, (want, agent) in zip(clients, plan, strict=True):
            await c.send(type="start", **BASE, **({"agent": agent} if agent else {}))
            started = await first_reply(c)
            if started.get("type") != "started" or started.get("agent") != want:
                fail(f"`start` with agent {agent!r} was answered {started}; want `started` with agent {want!r}")
            sids.append(started["session_id"])
        dirs = [folder(home, sid) for sid in sids]
        typed = [TYPED.format(n=n, agent=want) for n, (want, _) in enumerate(plan)]
        for c, line in zip(clients, typed, strict=True):
            await c.send(type="say", text=line)
        deadline = time.monotonic() + 20
        while not all(read_jsonl(d / "requests.jsonl") for d in dirs):
            if time.monotonic() > deadline:
                quiet = [plan[i][0] for i, d in enumerate(dirs) if not read_jsonl(d / "requests.jsonl")]
                fail(f"the live listener wrote no request row within 20 s of a `say` for the {quiet} session(s)")
            await asyncio.sleep(0.1)
        for c in clients:
            await c.send(type="stop")
        for c in clients:
            await c.wait("stopped", 20)
    return [(plan[i][0], typed[i], dirs[i]) for i in range(len(plan))]


def live(home: Path) -> int:
    """(c): what the live listener sends for each agent, captured at a local recording endpoint."""
    want = canons()
    with Recorder() as rec:
        env = {**env_for(home, phosphor=PHOSPHOR_CANON), **rec.env(home)}
        with server(env, "--stt", "off", "--listener", "live") as info:
            sessions = run(together(info["ws"], home))
    owned: dict[int, list[dict]] = {i: [] for i in range(len(sessions))}
    for req in rec.requests:
        turns = json.dumps(req.get("messages"), ensure_ascii=False)
        owners = [i for i, (_, line, _) in enumerate(sessions) if line in turns]
        if len(owners) != 1:
            fail(f"a request the live listener sent carries the typed lines of {len(owners)} sessions; each request "
                 "is one session's")
        owned[owners[0]].append(req)
    for i, (agent, line, d) in enumerate(sessions):
        sent, rows = owned[i], read_jsonl(d / "requests.jsonl")
        if not sent:
            fail(f"no request carrying the {agent} session's typed line reached the recording endpoint")
        other = next(a for a in MARKS if a != agent)
        for req in sent:
            if system_text(req).encode() != want[agent]:
                hint = next((a for a, b in want.items() if b == system_text(req).encode()), None)
                fail(f"a {agent} session's request has a system prompt that is not the {agent} canon's bytes"
                     + (f" (it is the {hint} canon)" if hint else ""))
            if "tools" in req:
                fail(f"a {agent} session's request carries a `tools` key")
            if MARKS[other] in json.dumps(req, ensure_ascii=False):
                fail(f"a {agent} session's request carries text of the {other} canon")
            if line in system_text(req):
                fail(f"the {agent} session's typed line is in the system prompt, not a user turn")
        if len(rows) != len(sent):
            fail(f"{len(sent)} requests of the {agent} session reached the endpoint; its requests.jsonl holds "
                 f"{len(rows)} rows")
        for req, row in zip(sent, rows, strict=True):
            if row.get("system_sha256") != sha(system_text(req).encode()):
                fail(f"a {agent} request row's system_sha256 {str(row.get('system_sha256'))[:12]}... is not the sha256 "
                     f"of the prompt it sent ({sha(system_text(req).encode())[:12]}...)")
    return len(rec.requests)


async def casual_phosphor(ws: str, home: Path) -> tuple[Path, dict]:
    """(d) driving: a casual Phosphor session triggered with `say` until a line it would say shows, then kept."""
    async with Client(ws) as c:
        await c.send(type="start", agent="phosphor", mode="casual", **BASE)
        started = await first_reply(c)
        if started.get("type") != "started" or started.get("agent") != "phosphor":
            fail(f"`start` with agent 'phosphor' (FAMILIAR_CANON_PHOSPHOR unset) was answered {started}")
        d = folder(home, started["session_id"])
        card = None
        for n in range(12):
            rows = len(read_jsonl(d / "requests.jsonl"))
            await c.send(type="say", text=f"a note for phosphor {n}")
            deadline = time.monotonic() + 5
            while len(read_jsonl(d / "requests.jsonl")) <= rows:
                if time.monotonic() > deadline:
                    fail("the fake listener wrote no request row within 5 s of a `say` in a Phosphor session")
                await c.drain(0.05)
            await c.drain(0.15)
            card = c.find("card", would_say=True)
            if card:
                break
        if card is None:
            fail("no card with `would_say` reached the producer of a casual Phosphor session after 12 triggers")
        await c.send(type="react", id=card["id"], verdict="keep", via="phone")
        await c.wait("event", 5, kind="react", target_id=card["id"])
        await c.drain(1.0)
        await c.send(type="stop")
        await c.wait("stopped", 10)
        spoken = [m for m in c.seen if m.get("type") in ("proposal", "speak")]
        if spoken:
            fail(f"a Phosphor session was sent {spoken}; the server sends no proposal and no speak")
    return d, card


def default_canon(home: Path) -> tuple[int, int]:
    """(d): FAMILIAR_CANON_PHOSPHOR unset: the default under HOME is Phosphor's canon."""
    env = env_for(home, phosphor=None)
    default = Path(env["HOME"]) / DEFAULT_PHOSPHOR
    default.parent.mkdir(parents=True, exist_ok=True)
    default.write_text(PHOSPHOR_CANON.read_text()
                       + "- SYNTHETIC-PHOSPHOR-DEFAULT-PATH-2B8: this copy sits at the default path.\n")
    want = sha(default.read_bytes())
    clip = write_wav(home / "tone-100s.wav", 100)
    with server(env, "--stt", "fake", "--listener", "fake") as info:
        d, card = run(casual_phosphor(info["ws"], home))
        cp = familiar(["replay", str(clip), "--server", info["ws"], "--speed", "25", "--realm", "personal",
                       "--agent", "phosphor", "--input", "file"], env, timeout=90)
    if card.get("kind") != "comment" or card.get("agent", "phosphor") != "phosphor":
        fail(f"a Phosphor session's line to say is {card}; want a `comment` card in no voice but its own")
    rows = [r for r in read_jsonl(d / "cards.jsonl") if r.get("id") == card["id"]]
    if rows != [card]:
        fail(f"cards.jsonl's row for {card['id']} is {rows[:1]}; want the card as sent")
    if cp.returncode != 0:
        fail(f"`replay --agent phosphor` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-300:]}")
    replayed = folder(home, last_json(cp.stdout)["session_id"])
    if json.loads((replayed / "session.json").read_text()).get("agent") != "phosphor":
        fail("`replay --agent phosphor` opened a session whose session.json does not say agent phosphor")
    counted = []
    for what, sd in (("casual Phosphor session", d), ("`replay --agent phosphor` session", replayed)):
        got = read_jsonl(sd / "requests.jsonl")
        if not got:
            fail(f"the {what} has no request rows, so system_sha256 proves nothing")
        wrong = [r.get("system_sha256") for r in got if r.get("system_sha256") != want]
        if wrong:
            hint = {sha(b): a for a, b in canons().items()}.get(wrong[0])
            fail(f"with FAMILIAR_CANON_PHOSPHOR unset, {len(wrong)} of {len(got)} rows of the {what} lack the sha256 "
                 f"of ~/{DEFAULT_PHOSPHOR} ({want[:12]}...); first {str(wrong[0])[:12]}..."
                 + (f", the synthetic {hint} canon's" if hint else ""))
        counted.append(len(got))
    return counted[0], counted[1]


def main() -> None:
    t0 = time.monotonic()
    with temp_home("familiar-v1-") as home:
        env = env_for(home, phosphor=PHOSPHOR_CANON)
        with server(env, "--stt", "off", "--listener", "fake") as info:
            opened = run(answers(info["ws"], home))
            refused = run(refusals(info["ws"], home))
    with temp_home("familiar-v1-live-") as home:
        sent = live(home)
    with temp_home("familiar-v1-default-") as home:
        casual_rows, replay_rows = default_canon(home)
    passed(f"two voices: start opens {', '.join(opened)} (the last with no agent); {refused} other agents refused "
           f"agent_invalid with a close; {sent} live requests from three concurrent sessions each carry their agent's "
           f"canon bytes, rows matching; with FAMILIAR_CANON_PHOSPHOR unset the default path's canon hashes "
           f"{casual_rows} casual and {replay_rows} replay rows, its line to say a card with would_say, unspoken "
           f"({time.monotonic() - t0:.0f} s)")


if __name__ == "__main__":
    main()
