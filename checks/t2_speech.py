"""T2 Nothing is spoken (Atin, Sat Dec 5; before it, "Speech waits for Atin's accept"): in talk mode and in casual
mode no proposal or speak reaches anyone; a line the listener offers to say arrives as a card with `would_say`, and
nothing he does to that card makes the server speak.

On `serve --stt fake --listener fake`, with a producer and a watching viewer (the G2's route) driven from here (audio
frames, and `say` messages as listener triggers: the fake listener cards on every third trigger and offers a line to
say on every fourth that is not a third). Asserts: `started` and `status` carry `mode`, talk by default; a `mode` other
than talk/casual is `mode_invalid` at `start` (then close) and mid-session; session.json keeps the starting mode and
each switch is a `mode` event. In either mode: no `proposal` or `speak` reaches producer or viewer; each line offered is
a `comment` card with `would_say: true`, the same on both sockets and in cards.jsonl field for field, in order; each has
one request reference (`card_id`, never a `proposal_id`); proposals.jsonl stays empty and there is no `speak`,
`spoken` or `proposal_closed` event. A `keep` (from the viewer via g2, from producer and viewer at once) or a `dismiss`
on such a card is a `react` event {target_id, verdict, via} and gives no speak and no error; a react on an id never
emitted is `unknown_id`; while off the record the listener is not invoked (no request row, card, proposal or speak),
and it is again after. A second server runs the live listener against a local recording Messages endpoint whose reply
is a line to say (`{"kind": "say", ...}`): in casual and in talk it reaches the producer as an `answer` card with
`would_say` (it answers the line he typed), and a keep on it speaks nothing.

The accept, its expiry, its closes at each boundary and the `spoken` receipt are no longer proved (Atin, Dec 5: the
server sends no `proposal` and no `speak`).
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    RATE,
    Client,
    Recorder,
    check_env,
    fail,
    parse_local,
    passed,
    read_jsonl,
    run,
    server,
    temp_home,
    tone_pcm,
)

FRAME = RATE // 2
START = {"realm": "personal", "agent": "gregorovich", "input": "file", "sample_rate": 16000}
LIVE_TEXT = "Ask her what the garden taught her about patience."
LIVE_REPLY = json.dumps({"kind": "say", "text": LIVE_TEXT})
SPOKEN_KINDS = ("speak", "spoken", "proposal_closed")


def folder(home: Path, sid: str) -> Path:
    found = list((home / "personal" / "sessions").glob(f"*/{sid}"))
    if not found:
        fail(f"no session folder for {sid}")
    return found[0]


def epoch(ts: str, what: str) -> float:
    return parse_local(ts, what).timestamp()


async def rows_at_least(d: Path, n: int, timeout: float = 5.0) -> list[dict]:
    deadline = time.monotonic() + timeout
    while len(rows := read_jsonl(d / "requests.jsonl")) < n:
        if time.monotonic() > deadline:
            fail(f"requests.jsonl has {len(rows)} rows, expected {n} (one per listener trigger)")
        await asyncio.sleep(0.03)
    return rows


async def pause(c: Client, seconds: float) -> None:
    if c.followed:
        await asyncio.sleep(seconds)
    else:
        await c.drain(seconds)


async def stream(p: Client, first: int, seconds: float) -> int:
    """Send `seconds` of audio from sample `first` and wait for its ack; returns the next sample."""
    pcm = tone_pcm(seconds)
    n = len(pcm) // 2
    for i in range(0, n, FRAME):
        await p.audio(first + i, pcm[2 * i:2 * (i + FRAME)])
    await p.wait("ack", 10, samples=first + n)
    return first + n


async def barrier(*clients: Client) -> None:
    """Everything the server sent each client before this point has arrived: a react on an id never sent is
    answered `unknown_id` on the same socket, after whatever was already queued for it."""
    for c in clients:
        mark = len(c.seen)
        await c.send(type="react", id=f"barrier-{time.time_ns()}", verdict="keep", via="phone")
        await c.wait("error", 5, since=mark, code="unknown_id")


def would_say(c: Client, since: int = 0) -> list[dict]:
    return [m for m in c.seen[since:] if m.get("type") == "card" and m.get("would_say") is True]


async def offered(p: Client, d: Path, known: set[str], limit: int = 12) -> dict:
    """Trigger the listener with `say` until the server sends a `would_say` card not yet seen; returns it."""
    for _ in range(limit):
        new = [m for m in would_say(p) if m.get("id") not in known]
        if new:
            known.add(new[0]["id"])
            return new[0]
        rows = len(read_jsonl(d / "requests.jsonl"))
        await p.send(type="say", text="a note for the agent")
        await rows_at_least(d, rows + 1)
        await p.drain(0.15)
    fail(f"no card with `would_say` reached the producer after {limit} more triggers in a session on the record")
    raise AssertionError


def silent(clients: dict[str, Client], since: dict[str, int], what: str, kinds=("proposal", "speak")) -> None:
    for name, c in clients.items():
        bad = [m for m in c.seen[since.get(name, 0):] if m.get("type") in kinds]
        if bad:
            fail(f"{what}: the {name} received `{bad[0]['type']}` {bad[0].get('id') or bad[0].get('text')}")


async def reacted(p: Client, d: Path, card: dict, senders: list[tuple[Client, str]], clients: list[Client],
                  verdict: str) -> None:
    """A react on a `would_say` card, from each sender at once: a `react` event for each, and no speak or error."""
    marks = [len(c.seen) for c in clients]
    await asyncio.gather(*(c.send(type="react", id=card["id"], verdict=verdict, via=via) for c, via in senders))
    for _, via in senders:
        await p.wait("event", 2, since=marks[clients.index(p)], kind="react", target_id=card["id"], verdict=verdict,
                     via=via)
    await pause(clients[0], 1.0)
    await barrier(*clients)
    for c, mark in zip(clients, marks, strict=True):
        bad = [m for m in c.seen[mark:] if m.get("type") in ("speak", "proposal")
               or (m.get("type") == "error" and m.get("code") != "unknown_id")]
        if bad:
            fail(f"a {verdict} on the card {card['id']} was answered {bad[0]}; a card he reads is never spoken")


def ledger(d: Path, label: str, sent: list[dict]) -> int:
    """cards.jsonl, request rows and the files that held speech reconcile: the `would_say` cards sent to clients are
    their cards.jsonl rows, field for field and in order; each has one request reference; nothing was proposed,
    spoken or closed. Returns how many there are."""
    rows = [r for r in read_jsonl(d / "cards.jsonl") if r.get("would_say") is True]
    if rows != sent:
        fail(f"{label}: the `would_say` cards sent to clients and their cards.jsonl rows differ: sent "
             f"{[m.get('id') for m in sent]}, kept {[r.get('id') for r in rows]}")
    refs = [x.get("card_id") for x in read_jsonl(d / "requests.jsonl") if x.get("card_id")]
    for r in rows:
        if refs.count(r["id"]) != 1:
            fail(f"{label}: card {r['id']} is named by {refs.count(r['id'])} request rows, expected one")
    named = [x.get("proposal_id") for x in read_jsonl(d / "requests.jsonl") if x.get("proposal_id")]
    if named:
        fail(f"{label}: request rows name proposals {named}; the server makes none")
    if read_jsonl(d / "proposals.jsonl"):
        fail(f"{label}: proposals.jsonl holds {read_jsonl(d / 'proposals.jsonl')}; the server makes no proposal")
    spoke = [e for e in read_jsonl(d / "events.jsonl") if e.get("kind") in SPOKEN_KINDS]
    if spoke:
        fail(f"{label}: the session has events of speech: {spoke}")
    return len(rows)


def card_rate(d: Path, label: str) -> int:
    """Row n of requests.jsonl: a card iff n is a multiple of 3 or of 4. A multiple of 3 is the fake's own card; a
    multiple of 4 that is not of 3 is the line it offers to say, as a `comment` card with `would_say`."""
    rows = read_jsonl(d / "requests.jsonl")
    cards = {c["id"]: c for c in read_jsonl(d / "cards.jsonl")}
    offers = 0
    for n, r in enumerate(rows, 1):
        own, offer = n % 3 == 0, n % 4 == 0 and n % 3 != 0
        if bool(r.get("card_id")) != (own or offer):
            fail(f"{label}: request {n} has card_id {r.get('card_id')!r}; the card rate is every third trigger and "
                 f"every fourth that is not a third")
        if not (own or offer):
            continue
        offers += offer
        card = cards.get(r["card_id"]) or {}
        want = ("comment", f"fake proposal {offers}", True) if offer else ("comment", f"fake card {n // 3}", None)
        if (card.get("kind"), card.get("text"), card.get("would_say")) != want:
            fail(f"{label}: request {n}'s card is {card}; want (kind, text, would_say) {want}")
    return len(rows)


def modes(d: Path, start: str, switches: list[str], label: str) -> None:
    """session.json keeps the starting mode; each switch is a `mode` event."""
    if json.loads((d / "session.json").read_text()).get("mode") != start:
        fail(f"{label}: session.json mode is not the starting mode {start!r}")
    got = [e.get("mode") for e in read_jsonl(d / "events.jsonl") if e.get("kind") == "mode"]
    if got != switches:
        fail(f"{label}: mode events {got}, expected {switches}")


async def refused_mode(ws: str) -> None:
    async with Client(ws) as c:
        await c.send(type="start", mode="loud", **START)
        await c.refused("mode_invalid")


async def talk(ws: str, home: Path) -> tuple[Path, int]:
    async with Client(ws) as p, Client(ws) as v:
        await p.send(type="start", **START)                         # no mode: talk by default
        started = await p.wait("started", 10)
        if started.get("mode") != "talk":
            fail(f"`started` carries mode {started.get('mode')!r}; a start without a mode is talk")
        sid = started["session_id"]
        d = folder(home, sid)
        await v.send(type="watch", session_id=sid)
        follower = v.follow()
        await stream(p, 0, 48)                                      # fake lines; the fake listener's interval
        status = await p.wait("status", 5)
        if status.get("mode") != "talk":
            fail(f"`status` carries mode {status.get('mode')!r} in a talk session")
        known: set[str] = set()
        first = await offered(p, d, known)                          # talk mode keeps no line back
        await offered(p, d, known)
        await reacted(p, d, first, [(v, "g2")], [p, v], "keep")
        await barrier(p)
        await p.send(type="mode", mode="casual")
        await p.wait("event", 2, kind="mode", mode="casual")
        await p.send(type="stop")
        await p.wait("stopped", 10)
        await v.wait("event", 5, kind="stopped")                # the viewer's last message
        follower.cancel()
        silent({"producer": p, "viewer": v}, {}, "talk mode")
        sent = would_say(p)
        if sent != would_say(v):
            fail("talk: the `would_say` cards the producer and the viewer received differ (order or fields)")
    ledger(d, "talk", sent)
    modes(d, "talk", ["casual"], "talk")
    return d, card_rate(d, "talk")


async def casual(ws: str, home: Path) -> tuple[Path, int]:
    async with Client(ws) as p, Client(ws) as v:
        await p.send(type="start", mode="casual", **START)
        started = await p.wait("started", 10)
        if started.get("mode") != "casual":
            fail(f"`started` carries mode {started.get('mode')!r} for a casual start")
        sid = started["session_id"]
        d = folder(home, sid)
        await v.send(type="watch", session_id=sid)
        follower = v.follow()
        both = [p, v]
        sample = await stream(p, 0, 4)
        status = await p.wait("status", 5)
        if status.get("mode") != "casual":
            fail(f"`status` carries mode {status.get('mode')!r} in a casual session")
        known: set[str] = set()

        # 1. a keep from the watching socket (the G2's route), the old accept: recorded, nothing spoken
        await reacted(p, d, await offered(p, d, known), [(v, "g2")], both, "keep")
        # 2. producer and viewer keep the same card at once
        await reacted(p, d, await offered(p, d, known), [(p, "phone"), (v, "g2")], both, "keep")
        # 3. a dismiss from the watching socket
        await reacted(p, d, await offered(p, d, known), [(v, "g2")], both, "dismiss")

        # 4. talk: a line offered after the switch is a card too
        await p.send(type="mode", mode="talk")
        switched = await p.wait("event", 2, kind="mode", mode="talk")
        mark_card = len(p.seen)
        card = await offered(p, d, known)
        if card not in p.seen[mark_card:]:
            fail(f"no `would_say` card came after the switch to talk; the newest was {card}")
        sample = await stream(p, sample, 1)
        status = await p.wait("status", 3, since=p.seen.index(switched))
        if status.get("mode") != "talk":
            fail(f"`status` after the switch to talk carries mode {status.get('mode')!r}")
        mark_err = len(p.seen)
        await p.send(type="mode", mode="loud")
        await p.wait("error", 2, since=mark_err, code="mode_invalid")
        await p.send(type="mode", mode="casual")
        await p.wait("event", 2, kind="mode", mode="casual")

        # 5. off the record the listener is not invoked
        await p.send(type="ai_out")
        await p.wait("event", 2, kind="ai_out")
        await barrier(p)
        rows_out = len(read_jsonl(d / "requests.jsonl"))
        mark = {"producer": len(p.seen), "viewer": len(v.seen)}
        for _ in range(4):
            await p.send(type="say", text="a note typed while off the record")
        await p.drain(1.5)
        await barrier(p)
        silent({"producer": p, "viewer": v}, mark, "off the record", kinds=("card", "proposal", "speak"))
        if len(read_jsonl(d / "requests.jsonl")) != rows_out:
            fail("the listener was invoked off the record: request rows were written between ai_out and ai_in")
        await p.send(type="ai_in")
        await p.wait("event", 2, kind="ai_in")
        await p.send(type="say", text="a note typed back on the record")
        await rows_at_least(d, rows_out + 1, timeout=5)              # the listener runs again once back
        await offered(p, d, known)                                   # and a line it offers is a card again

        # 6. stop; a react on an id never emitted is unknown_id
        mark_err = len(p.seen)
        await p.send(type="react", id="never-emitted-7f3", verdict="keep", via="g2")
        await p.wait("error", 2, since=mark_err, code="unknown_id")
        await p.send(type="stop")
        await p.wait("stopped", 10)
        await v.wait("event", 5, kind="stopped")                # the viewer's last message
        follower.cancel()

        silent({"producer": p, "viewer": v}, {}, "casual mode")
        sent = would_say(p)
        if sent != would_say(v):
            fail("casual: the `would_say` cards the producer and the viewer received differ (order or fields)")
    events = {e.get("kind"): e for e in read_jsonl(d / "events.jsonl") if e.get("kind") in ("ai_out", "ai_in")}
    t_out, t_in = epoch(events["ai_out"]["at"], "ai_out.at"), epoch(events["ai_in"]["at"], "ai_in.at")
    if any(t_out < epoch(r["at"], "request.at") < t_in for r in read_jsonl(d / "requests.jsonl")):
        fail("a request row is dated between ai_out and ai_in")
    ledger(d, "casual", sent)
    modes(d, "casual", ["talk", "casual"], "casual")
    return d, card_rate(d, "casual")


async def live_session(ws: str, home: Path, mode: str) -> Path:
    async with Client(ws) as p:
        await p.send(type="start", mode=mode, **START)
        sid = (await p.wait("started", 10))["session_id"]
        d = folder(home, sid)
        await p.send(type="say", text=f"t2 live {mode} 9d1")
        card = await p.wait("card", 15, would_say=True)
        if (card.get("kind"), card.get("text")) != ("answer", LIVE_TEXT):
            fail(f"live {mode}: the card does not carry the model's line as an answer: {card}")
        await reacted(p, d, card, [(p, "phone")], [p], "keep")
        await p.send(type="stop")
        await p.wait("stopped", 20)
        silent({"producer": p}, {}, f"live {mode}")
        sent = would_say(p)
    if ledger(d, f"live {mode}", sent) != 1:
        fail(f"live {mode}: {len(sent)} `would_say` cards, expected the model's one line")
    refs = [r.get("card_id") for r in read_jsonl(d / "requests.jsonl") if r.get("card_id")]
    if refs != [card["id"]]:
        fail(f"live {mode}: request rows name cards {refs}, expected [{card['id']}]")
    return d


def live(env: dict, home: Path) -> None:
    """The production listener's parser: a model reply `{"kind": "say", ...}` is a line to say, shown as a card."""
    with Recorder({"t2 live casual 9d1": LIVE_REPLY, "t2 live talk 9d1": LIVE_REPLY}) as rec:
        lenv = {**env, **rec.env(home)}
        with server(lenv, "--stt", "fake", "--listener", "live") as info:
            run(live_session(info["ws"], home, "casual"))
            run(live_session(info["ws"], home, "talk"))


async def main_async(ws: str, home: Path) -> str:
    await refused_mode(ws)
    _, talk_rows = await talk(ws, home)
    _, casual_rows = await casual(ws, home)
    return f"{talk_rows} talk and {casual_rows} casual triggers"


def main() -> None:
    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stt", "fake", "--listener", "fake") as info:
            summary = run(main_async(info["ws"], home))
        live(env, home)
    passed(f"nothing is spoken ({summary}, and the live listener's line to say in both modes): no proposal or speak "
           f"in talk or casual; each line offered is a card with would_say, the same on both sockets and on disk; a "
           f"keep or dismiss on it speaks nothing, from either socket; nothing runs off the record; the card rate is "
           f"every third trigger and every fourth that is not a third")


if __name__ == "__main__":
    main()
