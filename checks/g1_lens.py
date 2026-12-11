"""G1 The lens: an Even Hub plugin in `g2/` watches Atin's live session and shows each card and person card on the G2 as
a pager over the session's feed (g2 pager): the newest card shows and stays, a swipe pages to older and newer cards, a
click keeps a card (`via` g2) and the card stays marked KEPT; a line the agent would have said is such a card (Atin, Dec
5: nothing is spoken); off the record shows that it is off; the lens is never blank (idle LISTENING or NO SESSION); a
dropped link or a server crash costs nothing and shows nothing twice; the lens never speaks.

Copies `g2/` (without node_modules and dist) to a temporary directory, runs `npm ci` (within 30 s) and `npm run build`,
which must yield `dist/lens.mjs` and the plugin's entrypoint. Starts `serve --stt script:<ref> --listener fake` with a
people file (synthetic people) behind a TCP proxy the check can sever, runs the lens core in Node
(`checks/g2/driver.mjs`) on `latest` through that proxy with a recording bridge, and drives a casual-session producer
from here: audio brings the script's introductions, and each `say` is one fake-listener trigger (a card on every third,
a line to say, as a card with `would_say`, on every fourth that is not a third), so every item arrives when the check
means it to. Asserts, against
the reference layout (pretext's glyph widths): the lens starts on idle NO SESSION and shows idle LISTENING once the
session is live; person cards and cards appear within 1 s of emission with the specified body, cut and footer (kind
and place in the feed, `COMMENT · 2/2`; *(w6)* under each person's name, when and where they speak: Mara's talk is in
two days, Tobias's was two days ago); a click keeps a card, which stays marked KEPT, and a second click sends nothing;
a double click sends nothing; swipe_down pages to the older card and swipe_up to the newer, holding at the ends and
sending nothing; a new card moves the lens to it from wherever it was paged; a card stays with no dwell; a line to say
shows as a card in the feed, with no accept hint; a click sends `react` keep via g2 from the lens's own socket, the card
stays marked KEPT and nothing is spoken; a swipe on it pages like on any card and sends nothing; talk mode shows such
cards as casual does; a dropped link and a server crash are each followed by `watch latest` within 5 s, on the same
session, with the lens's place kept; after a drop during which a line to say and a card came, the lens draws the newest
and nothing else (a replay is applied once, by type and id, and drawn once); off the record shows the off view within
1 s, and nothing appears or is redrawn while off, across a dropped link, until back on, when the feed returns; a stop
shows idle NO SESSION; a new session under `latest` starts fresh (its ids and the feed's numbers begin again). Over the
whole run the lens never clears, no proposal or accepted view is ever shown, the server sends no `proposal` or `speak`,
no draw repeats the one before it, every drawn line fits the lens, and the lens sends only `watch` and `react` (via g2),
the session's react events being exactly the lens's reacts. The accept view, its expiry and its dismissal are no longer
proved (Atin, Dec 5: the server sends no `proposal` and no `speak`).
"""
import asyncio
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    REPO,
    TALK_ZONE,
    Client,
    card_talks,
    check_env,
    fail,
    parse_local,
    passed,
    read_jsonl,
    server,
    talk_line,
    temp_home,
    tone_pcm,
)

G2 = REPO / "g2"
DRIVER = Path(__file__).resolve().parent / "g2" / "driver.mjs"
NPM_BUDGET_S = 30.0
BUILD_BUDGET_S = 90.0
STAYS_S = 2.0                 # a card shown with nothing new must stay at least this long (no dwell: it stays)
SHOW_S = 1.0                  # emission (or the event) to the lens's draw
RECONNECT_S = 5.0             # link back (or server ready) to the lens's next `watch`
BODY_LINES = 7
OFF_VIEW = {"kind": "off", "id": None, "body": "OFF THE RECORD", "footer": "NOTHING IS RECORDED"}
IDLE_LIVE = {"kind": "idle", "id": None, "body": "", "footer": "FAMILIAR · LISTENING"}
IDLE_NONE = {"kind": "idle", "id": None, "body": "", "footer": "FAMILIAR · NO SESSION"}
EXACT = re.compile(r"^\d+\.\d+\.\d+$")
START = {"realm": "personal", "agent": "gregorovich", "input": "file", "sample_rate": 16000, "mode": "casual"}
URL = "https://example.org/notes/wearables/glanceable-interfaces-for-conversation/draft-seven-final"


def person(slug: str, name: str, one_line: str, opener: str, talk: tuple | None = None) -> dict:
    """A synthetic person; `talk` (w6): (days from today, `start`, printed `time`, stage, title), in the people file's
    form, with its `speaking` line."""
    p = {"slug": slug, "name": name, "track": "Commons", "listed_as": "Synthetic attendee",
         "identity": "confirmed", "one_line": one_line, "handles": "", "look_for": "Green scarf.",
         "openers": [opener, "Which talk changed your mind this week?"],
         "photos": [{"src": f"photos/{slug}-1.jpg", "kind": "photo", "what": "synthetic", "when": "unknown",
                     "confidence": "confirmed", "host": "example.org"}]}
    if talk:
        days, start, span, stage, title = talk
        day = dt.datetime.now(ZoneInfo(TALK_ZONE)).date() + dt.timedelta(days=days)
        p["speaking"] = f"{day:%a %b} {day.day}, {span}, {stage}" + (f": {title}" if title else "")
        p["talks"] = [{"date": day.isoformat(), "start": start, "day": f"{day:%a %b} {day.day}", "time": span,
                       "stage": stage, "kind": "talk", "title": title, "url": "https://example.org/schedule/1"}]
    return p


PEOPLE = [   # synthetic; none of them is real. (w6) Mara speaks in two days, Tobias spoke two days ago.
    person("mara-quillfeather", "Mara Quillfeather",
           "Runs a laboratory on shared memory for agent teams, studies how volunteer communities keep institutional "
           "knowledge alive across decades of turnover, advises three city archives on what to digitise first, and "
           "writes the field's most cited survey of collective remembering.",
           "What would you keep if your lab could remember only one thing from this conference?",
           (2, "10:30", "10:30–11:00 AM", "Stage 2", "Shared memory for agent teams")),
    person("tobias-renwick", "Tobias Renwick", f"Builds wearable interfaces; his notes live at {URL}",
           "What do you take off first when a wearable annoys you?", (-2, "16:15", "4:15–5:15 PM", "Stage 1", "")),
]
SPEAKS = {"mara-quillfeather": "upcoming", "tobias-renwick": "past"}   # each card's line, by state (w6)
TURNS = [(0.4, 1.6, "Hi, I'm Mara Quillfeather."), (2.4, 3.6, "And this is Tobias Renwick.")]


def tool(name: str) -> str:
    exe = shutil.which(name) or (f"/opt/homebrew/bin/{name}" if Path(f"/opt/homebrew/bin/{name}").exists() else None)
    if not exe:
        fail(f"`{name}` not found on PATH or in /opt/homebrew/bin (Node 22 or later is needed)")
    return str(exe)


def node_env() -> dict:
    env = dict(os.environ)
    env["PATH"] = f"{Path(tool('node')).parent}:{env.get('PATH', '')}"
    return env


def build(work: Path) -> Path:
    """The seam's shape, then `npm ci` and `npm run build` in a copy of g2/; returns the built copy."""
    if not (G2 / "package.json").exists():
        fail("g2/package.json is missing: the lens plugin (G1) is not built yet")
    for name in ("package-lock.json", "app.json", "src/lens.ts", "src/main.ts"):
        if not (G2 / name).exists():
            fail(f"g2/{name} is missing")
    pkg = json.loads((G2 / "package.json").read_text())
    deps = pkg.get("dependencies") or {}
    for name in ("@evenrealities/even_hub_sdk", "@evenrealities/pretext"):
        if name not in deps:
            fail(f"g2/package.json does not list {name} under dependencies")
    loose = {k: v for k, v in {**deps, **(pkg.get("devDependencies") or {})}.items() if not EXACT.match(str(v))}
    if loose:
        fail(f"g2/package.json pins every dependency to an exact version; these are not: {loose}")
    app = json.loads((G2 / "app.json").read_text())
    entry = app.get("entrypoint")
    if not entry or not app.get("package_id"):
        fail(f"g2/app.json lacks package_id or entrypoint: {app}")
    dst = work / "g2"
    shutil.copytree(G2, dst, ignore=shutil.ignore_patterns("node_modules", "dist"))
    env = node_env()
    t0 = time.monotonic()
    try:
        cp = subprocess.run([tool("npm"), "ci", "--no-audit", "--no-fund"], cwd=dst, env=env, capture_output=True,
                            text=True, timeout=NPM_BUDGET_S)
    except subprocess.TimeoutExpired:
        fail(f"`npm ci` in g2/ took over {NPM_BUDGET_S:.0f} s (the check's install budget)")
        raise AssertionError from None
    if cp.returncode != 0:
        fail(f"`npm ci` in g2/ exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
    npm_s = time.monotonic() - t0
    try:
        cp = subprocess.run([tool("npm"), "run", "build"], cwd=dst, env=env, capture_output=True, text=True,
                            timeout=BUILD_BUDGET_S)
    except subprocess.TimeoutExpired:
        fail(f"`npm run build` in g2/ took over {BUILD_BUDGET_S:.0f} s")
        raise AssertionError from None
    if cp.returncode != 0:
        fail(f"`npm run build` in g2/ exited {cp.returncode}: {(cp.stdout + cp.stderr)[-800:]}")
    for out in ("dist/lens.mjs", f"dist/{entry}"):
        if not (dst / out).exists():
            fail(f"`npm run build` did not produce g2/{out}")
    print(f"g2: npm ci {npm_s:.1f} s, build {time.monotonic() - t0 - npm_s:.1f} s", flush=True)
    return dst


# --- a link the check can cut -------------------------------------------------------------------------------------

class Proxy:
    """TCP from the lens to the current server. `sever` resets every link; while `refusing`, new links are reset."""

    def __init__(self) -> None:
        self.upstream: int | None = None
        self.refusing = False
        self.links: set[tuple[asyncio.StreamWriter, asyncio.StreamWriter]] = set()
        self.srv: asyncio.Server | None = None
        self.port = 0

    async def start(self) -> "Proxy":
        self.srv = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.srv.sockets[0].getsockname()[1]
        return self

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.refusing or self.upstream is None:
            writer.transport.abort()
            return
        try:
            up_r, up_w = await asyncio.open_connection("127.0.0.1", self.upstream)
        except OSError:
            writer.transport.abort()
            return
        link = (writer, up_w)
        self.links.add(link)

        async def pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            try:
                while data := await r.read(65536):
                    w.write(data)
                    await w.drain()
            except (ConnectionError, OSError):
                pass
            finally:
                w.close()

        await asyncio.gather(pipe(reader, up_w), pipe(up_r, writer), return_exceptions=True)
        self.links.discard(link)

    def sever(self) -> None:
        for a, b in list(self.links):
            a.transport.abort()
            b.transport.abort()
        self.links.clear()

    async def cut(self, seconds: float) -> float:
        """Reset every link and refuse new ones for `seconds`; returns the time the link is back."""
        self.refusing = True
        self.sever()
        await asyncio.sleep(seconds)
        self.refusing = False
        return time.time()

    async def close(self) -> None:
        self.sever()
        if self.srv is not None:
            self.srv.close()


# --- the lens in Node ---------------------------------------------------------------------------------------------

class Lens:
    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.recs: list[dict] = []
        self.stderr = b""
        self.tasks: list[asyncio.Task] = []

    async def start(self, g2: Path, opts: dict) -> "Lens":
        self.proc = await asyncio.create_subprocess_exec(
            tool("node"), str(DRIVER), str(g2), json.dumps(opts), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=node_env())
        self.tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._err())]
        return self

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        async for line in self.proc.stdout:
            with contextlib.suppress(ValueError):
                self.recs.append(json.loads(line))

    async def _err(self) -> None:
        assert self.proc and self.proc.stderr
        self.stderr = await self.proc.stderr.read()

    async def cmd(self, **c) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write((json.dumps(c) + "\n").encode())
        await self.proc.stdin.drain()

    async def input(self, gesture: str) -> int:
        """Sends a gesture to the lens's input subscription; returns the record mark taken just before."""
        mark = len(self.recs)
        await self.cmd(cmd="input", input=gesture)
        return mark

    def mark(self) -> int:
        return len(self.recs)

    async def wait(self, timeout: float, what: str, since: int = 0, pred=None, **match) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            for r in self.recs[since:]:
                if all(r.get(k) == v for k, v in match.items()) and (pred is None or pred(r)):
                    return r
            if self.proc and self.proc.returncode is not None:
                fail(f"the lens driver exited {self.proc.returncode} while waiting for {what}: "
                     f"{self.stderr.decode(errors='replace')[-600:]}")
            if time.monotonic() > deadline:
                fail(f"{what}: not within {timeout:.1f} s; the lens's last draws: {self.draws_text(since)}")
            await asyncio.sleep(0.02)

    def draws(self, since: int = 0) -> list[dict]:
        return [r for r in self.recs[since:] if r.get("ev") in ("show", "clear")]

    def draws_text(self, since: int = 0) -> str:
        return str([(r["ev"], (r.get("view") or {}).get("kind"), (r.get("view") or {}).get("id"))
                    for r in self.draws(since)][-6:])

    def sent(self, since: int = 0) -> list[dict]:
        return [r["msg"] for r in self.recs[since:] if r.get("ev") == "sent"]

    async def layout(self, paragraphs: list[str]) -> str:
        tag = f"l{time.time_ns()}"
        await self.cmd(cmd="layout", tag=tag, paragraphs=paragraphs)
        return (await self.wait(5, "the reference layout", ev="layout", tag=tag))["body"]

    async def stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            with contextlib.suppress(Exception):
                await self.cmd(cmd="stop")
            try:
                await asyncio.wait_for(self.proc.wait(), 5)
            except asyncio.TimeoutError:
                self.proc.kill()
                await self.proc.wait()
        for t in self.tasks:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(t, 2)


# --- the producer -------------------------------------------------------------------------------------------------

class Producer:
    """The phone, driven from here: audio for the script's introductions, and `say` triggers for the fake listener,
    whose n-th trigger brings a card when n % 3 == 0, else a line to say (a card with `would_say`) when n % 4 == 0,
    else nothing."""

    def __init__(self, ws: str, home: Path) -> None:
        self.ws, self.home = ws, home
        self.c = Client(ws)
        self.follower: asyncio.Task | None = None
        self.sid = ""
        self.n = 0              # triggers of the session's current listener
        self.rows = 0           # rows in its requests.jsonl
        self.sample = 0

    async def open(self, **first) -> dict:
        await self.c.__aenter__()
        self.follower = self.c.follow()
        await self.c.send(**first)
        reply = await self.c.wait("started" if first["type"] == "start" else "resumed", 10)
        self.sid = reply["session_id"]
        return reply

    async def close(self) -> None:
        if self.follower is not None:
            self.follower.cancel()
        with contextlib.suppress(Exception):
            await self.c.__aexit__(None, None, None)

    def folder(self) -> Path:
        found = list((self.home / "personal" / "sessions").glob(f"*/{self.sid}"))
        if not found:
            fail(f"no session folder for {self.sid}")
        return found[0]

    async def audio(self, seconds: float) -> None:
        pcm = tone_pcm(seconds)
        n = len(pcm) // 2
        for i in range(0, n, 8000):
            await self.c.audio(self.sample + i, pcm[2 * i:2 * (i + 8000)])
        self.sample += n
        await self.c.wait("ack", 10, samples=self.sample)

    async def item(self, kind: str) -> dict:
        """Triggers until the next one brings `kind` ("card", the fake's own, or "offer", the line it would say);
        returns the card message."""
        for _ in range(4):
            self.n += 1
            self.rows += 1
            due = "card" if self.n % 3 == 0 else "offer" if self.n % 4 == 0 else None
            if due not in (None, kind):
                fail(f"harness: trigger {self.n} brings a {due}, not the {kind} the plan expects")
            mark = len(self.c.seen)
            await self.c.send(type="say", text=f"g1 trigger {self.n}")
            if due == "card":
                return await self.c.wait("card", 5, since=mark, kind="comment")
            if due == "offer":
                return await self.c.wait("card", 5, since=mark, kind="comment", would_say=True)
            deadline = time.monotonic() + 5
            while len(read_jsonl(self.folder() / "requests.jsonl")) < self.rows:
                if time.monotonic() > deadline:
                    fail(f"trigger {self.n} wrote no request row within 5 s")
                await asyncio.sleep(0.02)
        fail(f"harness: no {kind} within four triggers")
        raise AssertionError


def epoch(ts: str, what: str = "time") -> float:
    return parse_local(ts, what).timestamp()


class Feed:
    """The lens's feed as the check expects it (PROTOCOL.md, "The lens", g2 pager): one session's cards in arrival
    order, numbered from 1, the kept ones, and the lens's place."""

    def __init__(self) -> None:
        self.msgs: list[dict] = []
        self.kept: set[str] = set()
        self.at = -1

    def add(self, m: dict) -> dict:
        self.msgs.append(m)
        self.at = len(self.msgs) - 1                 # a new card moves the lens to it
        return m

    def page(self, step: int) -> None:
        self.at = min(len(self.msgs) - 1, max(0, self.at + step))

    def current(self) -> dict:
        return self.msgs[self.at]

    def footer(self, m: dict) -> str:
        label = "PERSON" if m.get("kind") == "person" else m["kind"].upper()
        n = next(i for i, x in enumerate(self.msgs) if x["id"] == m["id"]) + 1
        return f"{label} · {n}/{len(self.msgs)}" + (" · KEPT" if m["id"] in self.kept else "")


async def view_of(lens: Lens, m: dict, feed: Feed | None = None) -> dict:
    """What the lens must draw for a card or person card message (PROTOCOL.md, "The lens"); a card's footer is its place
    in `feed`."""
    if m.get("kind") == "person":
        p = m["person"]
        # (w6) When and where the person speaks, on the line under the name, by the clock as the card arrives.
        line = talk_line(card_talks(p), p.get("speaking"), time.time())
        if (line and line[1]) != SPEAKS.get(p.get("slug")):
            fail(f"harness: the card of {p.get('slug')} carries speaking {p.get('speaking')!r} and talks "
                 f"{p.get('talks')!r}, which read {line!r}; the people file has a talk {SPEAKS.get(p.get('slug'))}")
        paras = ([p["name"]] + ([line[0]] if line else []) + [p["one_line"]]
                 + ([f"Ask: {p['openers'][0]}"] if p.get("openers") else []))
        return {"kind": "person", "id": m["id"], "body": await lens.layout(paras),
                "footer": feed.footer(m) if feed else "PERSON"}
    return {"kind": "card", "id": m["id"], "body": await lens.layout([m["text"]]),
            "footer": feed.footer(m) if feed else m["kind"].upper()}


async def shown(lens: Lens, view: dict, since: int, what: str, at: float, within: float = SHOW_S) -> dict:
    """`view` drawn after record `since`, within `within` s of epoch time `at`."""
    rec = await lens.wait(within + max(0.0, at - time.time()) + 2.0, what, since, ev="show",
                          pred=lambda r: r["view"].get("id") == view["id"] and r["view"].get("kind") == view["kind"])
    if rec["view"] != view:
        fail(f"{what}: the lens drew {rec['view']!r}, expected {view!r}")
    if rec["t"] - at > within:
        fail(f"{what}: drawn {rec['t'] - at:.2f} s after it was due (at most {within:.1f} s)")
    return rec


async def first(lens: Lens, view: dict, since: int, what: str, at: float, within: float = SHOW_S) -> dict:
    """`view` is the first thing drawn after record `since`, within `within` s of epoch time `at`."""
    rec = await shown(lens, view, since, what, at, within)
    if lens.draws(since)[0] is not rec:
        fail(f"{what}: the lens drew {lens.draws_text(since)}; {view['kind']} {view['id']} first")
    return rec


async def paged(lens: Lens, gesture: str, view: dict, what: str) -> None:
    """A swipe moves the pager to `view` at once and sends nothing."""
    m = await lens.input(gesture)
    await first(lens, view, m, what, time.time())
    await asyncio.sleep(0.3)
    if lens.sent(m):
        fail(f"{what}: the lens sent {lens.sent(m)}; paging sends nothing")


async def held(lens: Lens, gesture: str, what: str) -> None:
    """A gesture that changes nothing and sends nothing (paging at an end, a second click on a kept card)."""
    m = await lens.input(gesture)
    await asyncio.sleep(0.5)
    still(lens, m, what)
    if lens.sent(m):
        fail(f"{what}: the lens sent {lens.sent(m)}; it sends nothing")


def still(lens: Lens, since: int, what: str) -> None:
    if lens.draws(since):
        fail(f"{what}: the lens drew {lens.draws_text(since)}; it must not change")


async def reacted(lens: Lens, p: Producer, since: int, target: str, verdict: str, what: str) -> None:
    """The lens sent `react` {target, verdict, via g2} on its own socket, and the session holds it as an event."""
    rec = await lens.wait(2, f"{what}: the lens's react", since, ev="sent",
                          pred=lambda r: r["msg"].get("type") == "react")
    if rec["msg"] != {"type": "react", "id": target, "verdict": verdict, "via": "g2"}:
        fail(f"{what}: the lens sent {rec['msg']}, expected react {target} {verdict} via g2")
    await p.c.wait("event", 3, kind="react", target_id=target, verdict=verdict, via="g2")


async def relinked(lens: Lens, since: int, sid: str, t_back: float, what: str) -> dict:
    """After a cut, the lens sends `watch latest` on a new socket within RECONNECT_S of `t_back`, and the status it
    is answered with names the same session. Returns that status record."""
    watch = await lens.wait(RECONNECT_S + max(0.0, t_back - time.time()) + 1, f"{what}: the lens's watch", since,
                            ev="sent", pred=lambda r: r["msg"].get("type") == "watch")
    if watch["t"] - t_back > RECONNECT_S:
        fail(f"{what}: the lens sent watch {watch['t'] - t_back:.2f} s after the link was back (at most "
             f"{RECONNECT_S:.0f} s)")
    if watch["msg"] != {"type": "watch", "session_id": "latest"}:
        fail(f"{what}: the lens resumed with {watch['msg']}; it re-sends its own watch target (latest)")
    status = await lens.wait(5, f"{what}: the status answering the watch", lens.recs.index(watch), ev="recv",
                             type="status")
    if status.get("session_id") != sid:
        fail(f"{what}: after reconnecting the lens is on session {status.get('session_id')!r}, not {sid!r} "
             f"(`status` carries session_id)")
    return status


def port_of(ws: str) -> int:
    return int(ws.rsplit(":", 1)[1].split("/")[0])


async def scenario(g2: Path, env: dict, args: tuple, home: Path, stack: contextlib.ExitStack) -> str:
    srv = await asyncio.to_thread(stack.enter_context, server(env, *args))
    proxy = await Proxy().start()
    proxy.upstream = port_of(srv["ws"])
    lens = await Lens().start(g2, {"server": f"ws://127.0.0.1:{proxy.port}/ws", "session": "latest"})
    p = Producer(srv["ws"], home)
    feed = Feed()
    try:
        await lens.wait(10, "the lens's first watch", ev="sent", pred=lambda r: r["msg"].get("type") == "watch")
        if not lens.draws() or lens.draws()[0].get("view") != IDLE_NONE:
            fail(f"the lens started on {lens.draws_text()}; it starts on idle NO SESSION (never blank)")
        m = lens.mark()
        await p.open(type="start", **START)
        sid = p.sid
        await lens.wait(5, "the lens's first status (watching latest before the session began)", ev="recv",
                        type="status", session_id=sid)
        await first(lens, IDLE_LIVE, m, "a live session with no cards yet", time.time())

        # 1. a person card, laid out and cut, at once; a click keeps it: it stays, marked KEPT
        m = lens.mark()
        await p.audio(2.0)
        mara = feed.add(await p.c.wait("card", 5, kind="person"))
        view = await view_of(lens, mara, feed)
        if view["body"].count("\n") != BODY_LINES - 1 or not view["body"].endswith("..."):
            fail(f"harness: the first person card's reference body is not cut to {BODY_LINES} lines")
        await shown(lens, view, m, "a person card", epoch(mara["emitted_at"]))
        m = await lens.input("click")
        await reacted(lens, p, m, mara["id"], "keep", "a click on a person card")
        feed.kept.add(mara["id"])
        await first(lens, await view_of(lens, mara, feed), m, "a kept person card, marked KEPT", time.time())
        await held(lens, "click", "a second click on a kept card")

        # 2. a card; a double click sends nothing; swipes page down to the older card and up again, holding at the
        #    ends, sending nothing
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # trigger 3
        await shown(lens, await view_of(lens, card, feed), m, "a card", epoch(card["emitted_at"]))
        m = await lens.input("double_click")
        await asyncio.sleep(0.6)
        still(lens, m, "a double click")
        if lens.sent(m):
            fail(f"a double click made the lens send {lens.sent(m)}; it sends nothing")
        feed.page(-1)
        await paged(lens, "swipe_down", await view_of(lens, mara, feed), "swipe_down to the older card")
        await held(lens, "swipe_down", "swipe_down at the oldest card")
        feed.page(+1)
        await paged(lens, "swipe_up", await view_of(lens, card, feed), "swipe_up to the newer card")
        await held(lens, "swipe_up", "swipe_up at the newest card")

        # 3. a line to say is a card in the feed (paged back to Mara first: the lens jumps to it); a click keeps it,
        #    marked KEPT, and nothing is spoken (Atin, Dec 5: the accepted view went with the speech)
        feed.page(-1)
        await paged(lens, "swipe_down", await view_of(lens, mara, feed), "swipe_down before a line to say")
        m = lens.mark()
        offer = feed.add(await p.item("offer"))                             # trigger 4
        await first(lens, await view_of(lens, offer, feed), m, "a line to say, as a card", epoch(offer["emitted_at"]))
        m = await lens.input("click")
        await reacted(lens, p, m, offer["id"], "keep", "a click on a line to say")
        feed.kept.add(offer["id"])
        await first(lens, await view_of(lens, offer, feed), m, "a kept line to say, marked KEPT", time.time())
        await asyncio.sleep(STAYS_S)
        if p.c.find("speak") or p.c.find("proposal"):
            fail(f"the server sent {p.c.find('speak') or p.c.find('proposal')}; it sends no proposal and no speak")

        # 4. a card (the lens jumps to it from a page back), then a line to say and a card after it; the newest shows
        #    and stays; the line to say is a page back
        feed.page(-1)
        await paged(lens, "swipe_down", await view_of(lens, card, feed), "swipe_down from the kept line")
        m = lens.mark()
        covered = feed.add(await p.item("card"))                            # trigger 6
        await first(lens, await view_of(lens, covered, feed), m, "a new card while paged back",
                    epoch(covered["emitted_at"]))
        m = lens.mark()
        offer = feed.add(await p.item("offer"))                             # trigger 8
        await shown(lens, await view_of(lens, offer, feed), m, "a line to say after a card", epoch(offer["emitted_at"]))
        m = lens.mark()
        waiting = feed.add(await p.item("card"))                            # trigger 9
        await shown(lens, await view_of(lens, waiting, feed), m, "a card after a line to say",
                    epoch(waiting["emitted_at"]))
        m = lens.mark()
        await asyncio.sleep(STAYS_S)
        still(lens, m, f"a card with nothing new for {STAYS_S:.0f} s (it stays; no dwell)")
        feed.page(-1)
        await paged(lens, "swipe_down", await view_of(lens, offer, feed), "the line to say, a page back")

        # 5. a person card whose line holds a word wider than the lens; the lens jumps to it
        m = lens.mark()
        mark_p = len(p.c.seen)
        await p.audio(2.0)
        tobias = feed.add(await p.c.wait("card", 5, since=mark_p, kind="person"))
        view = await view_of(lens, tobias, feed)
        if URL in view["body"].split("\n") or not any(line in URL for line in view["body"].split("\n")):
            fail("harness: the second person card's reference body does not split its long word")
        await shown(lens, view, m, "a person card with a word wider than the lens", epoch(tobias["emitted_at"]))

        # 6. a card kept with a click; a card, then a line to say: a swipe on it pages like on any card, sending
        #    nothing (Atin, Dec 5: there is no proposal to dismiss)
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # trigger 12
        await shown(lens, await view_of(lens, card, feed), m, "a card", epoch(card["emitted_at"]))
        m = await lens.input("click")
        await reacted(lens, p, m, card["id"], "keep", "a click on a card")
        feed.kept.add(card["id"])
        await first(lens, await view_of(lens, card, feed), m, "a kept card, marked KEPT", time.time())
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # trigger 15
        await shown(lens, await view_of(lens, card, feed), m, "a card", epoch(card["emitted_at"]))
        m = lens.mark()
        offer = feed.add(await p.item("offer"))                             # trigger 16
        await shown(lens, await view_of(lens, offer, feed), m, "a line to say after a card", epoch(offer["emitted_at"]))
        feed.page(-1)
        await paged(lens, "swipe_down", await view_of(lens, card, feed), "swipe_down on a line to say")

        # 7. talk: the switch changes nothing on the lens; cards still show, a line to say among them
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # trigger 18
        await shown(lens, await view_of(lens, card, feed), m, "a card", epoch(card["emitted_at"]))
        m = lens.mark()
        offer = feed.add(await p.item("offer"))                             # trigger 20
        await shown(lens, await view_of(lens, offer, feed), m, "a line to say", epoch(offer["emitted_at"]))
        m = lens.mark()
        await p.c.send(type="mode", mode="talk")
        await p.c.wait("event", 3, kind="mode", mode="talk")
        await asyncio.sleep(1.0)
        still(lens, m, "the switch to talk with a line to say on the lens")
        for trigger, kind in ((21, "card"), (24, "card"), (27, "card"), (28, "offer")):
            m = lens.mark()
            card = feed.add(await p.item(kind))
            await shown(lens, await view_of(lens, card, feed), m, f"a card in talk (trigger {trigger})",
                        epoch(card["emitted_at"]))
        await p.c.send(type="mode", mode="casual")
        await p.c.wait("event", 3, kind="mode", mode="casual")

        # 8. the link drops with a card on the lens and nothing new: back on the same session, its place kept
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # trigger 30
        await shown(lens, await view_of(lens, card, feed), m, "a card before the drop", epoch(card["emitted_at"]))
        m = lens.mark()
        back = await proxy.cut(1.0)
        status = await relinked(lens, m, sid, back, "a dropped link")
        await asyncio.sleep(1.0)
        still(lens, m, f"across a dropped link (reconnected at +{status['t'] - back:.2f} s)")

        # 9. while the link is down a line to say comes and then a card: once back, the lens draws the newest and
        #    nothing else
        m = lens.mark()
        proxy.refusing = True
        proxy.sever()
        feed.add(await p.item("offer"))                                     # trigger 32
        missed = feed.add(await p.item("card"))                             # trigger 33
        back = await proxy.cut(0.5)
        status = await relinked(lens, m, sid, back, "a link dropped while items came and went")
        await shown(lens, await view_of(lens, missed, feed), m, "a card emitted while the link was down", status["t"])
        await asyncio.sleep(0.5)
        if len(lens.draws(m)) != 1:
            fail(f"across the second drop the lens drew {lens.draws_text(m)}; the newest missed card is drawn once")

        # 10. off the record: the off view within 1 s; nothing new or redrawn while off, across a dropped link; back
        #     on, the feed returns where it was and what was typed while off arrives
        m = lens.mark()
        await p.c.send(type="ai_out")
        out = await p.c.wait("event", 3, kind="ai_out")
        off = await first(lens, OFF_VIEW, m, "the off view", epoch(out["at"]))
        m_off = lens.recs.index(off) + 1
        for _ in range(3):                                                  # triggers 34 to 36, held until ai_in
            await p.c.send(type="say", text="g1 typed while off")
        await p.c.audio(p.sample, tone_pcm(1.0))                            # discarded unheard, never acked
        back = await proxy.cut(0.8)
        status = await relinked(lens, m_off, sid, back, "a link dropped off the record")
        if status.get("ai_out") is not True:
            fail(f"harness: the status after reconnecting off the record says ai_out {status.get('ai_out')!r}")
        await asyncio.sleep(1.5)
        still(lens, m_off, "off the record, across a dropped link")
        m = lens.mark()
        mark_p = len(p.c.seen)
        await p.c.send(type="ai_in")
        on = await p.c.wait("event", 3, since=mark_p, kind="ai_in")
        await first(lens, await view_of(lens, missed, feed), m, "the feed where it was, at ai_in", epoch(on["at"]))
        p.n, p.rows = p.n + 3, p.rows + 3                                   # trigger 36 brings the card
        typed = feed.add(await p.c.wait("card", 8, since=mark_p))
        if epoch(typed["emitted_at"]) < epoch(on["at"]):
            fail("harness: the card typed off the record was emitted before ai_in")
        await shown(lens, await view_of(lens, typed, feed), m, "the card typed off the record, once back on",
                    epoch(typed["emitted_at"]))

        # 11. the server crashes and comes back on another port; the producer resumes; the lens keeps its place
        m = lens.mark()
        srv["proc"].kill()
        srv["proc"].wait(10)
        await p.close()
        proxy.sever()
        srv = await asyncio.to_thread(stack.enter_context, server(env, *args))
        proxy.upstream = port_of(srv["ws"])
        t_ready = time.time()
        rows = p.rows
        p = Producer(srv["ws"], home)
        await p.open(type="resume", session_id=sid)
        p.rows = rows                                                       # a revived session's listener counts anew
        await relinked(lens, m, sid, t_ready, "a server restart")
        await asyncio.sleep(1.0)
        still(lens, m, "across the server restart (its place kept)")
        m = lens.mark()
        card = feed.add(await p.item("card"))                               # the revived listener's trigger 3
        await shown(lens, await view_of(lens, card, feed), m, "a card after the restart", epoch(card["emitted_at"]))

        # 12. stop shows idle NO SESSION; a new session under latest starts fresh, its ids and numbers beginning again
        m = lens.mark()
        await p.c.send(type="stop")
        await p.c.wait("stopped", 20)
        stopped = await p.c.wait("event", 5, kind="stopped")
        await first(lens, IDLE_NONE, m, "the lens at the session's stop", epoch(stopped["at"]))
        await held(lens, "swipe_down", "a swipe after the stop")
        await p.close()
        p = Producer(srv["ws"], home)
        feed = Feed()
        m = lens.mark()
        await p.open(type="start", **START)
        await lens.wait(5, "the lens following latest to a new session", m, ev="recv", type="status",
                        session_id=p.sid)
        card = feed.add(await p.item("card"))
        await shown(lens, await view_of(lens, card, feed), m, f"card {card['id']} of a new session",
                    epoch(card["emitted_at"]))
        await p.c.send(type="stop")
        await p.c.wait("stopped", 20)
        await lens.stop()
        await lens.wait(1, "the driver's stop", ev="stopped")
    finally:
        await p.close()
        await lens.stop()
        await proxy.close()

    # over the whole run
    errors = [r.get("error") for r in lens.recs if r.get("ev") == "error"]
    if errors:
        fail(f"the lens driver reported: {errors[0]}")
    draws = lens.draws()
    if any(d["ev"] == "clear" for d in draws):
        fail("the lens cleared; it is never blank (idle LISTENING or NO SESSION)")
    for a, b in zip(draws, draws[1:], strict=False):
        if a["view"] == b["view"]:
            fail(f"the lens repeated a draw: {b['ev']} {b.get('view')}")
    for d in draws:
        if d["ev"] == "show" and not d.get("fit"):
            fail(f"the lens drew a view whose lines do not fit the lens: {d['view']!r}")
    for r in lens.recs:                                  # (Dec 5) nothing is proposed or spoken
        if r.get("ev") == "show" and r["view"]["kind"] in ("proposal", "accepted"):
            fail(f"the lens showed {r['view']['kind']} {r['view']['id']}; the server sends no proposal")
        if r.get("ev") == "recv" and r.get("type") in ("proposal", "speak"):
            fail(f"the lens received {r}; the server sends no proposal and no speak")
    sent = lens.sent()
    other = [x for x in sent if x.get("type") not in ("watch", "react")]
    if other:
        fail(f"the lens sent {other[0]}; it sends only watch and react")
    answered = [r.get("code") for r in lens.recs if r.get("ev") == "recv" and r.get("type") == "error"]
    if answered:
        fail(f"the server answered the lens with error {answered[0]}")
    folder = list((home / "personal" / "sessions").glob(f"*/{sid}"))[0]
    reacts = [(e.get("target_id"), e.get("verdict"), e.get("via"))
              for e in read_jsonl(folder / "events.jsonl") if e.get("kind") == "react"]
    if reacts != [(x["id"], x["verdict"], x["via"]) for x in sent if x.get("type") == "react"]:
        fail(f"the session's react events {reacts} are not the lens's reacts, in order")
    watches = sum(1 for x in sent if x.get("type") == "watch")
    return f"{len(draws)} draws, {len(reacts)} reacts, {watches} watches"


def main() -> None:
    with temp_home("familiar-g1-") as home, tempfile.TemporaryDirectory(prefix="familiar-g1-build-") as work:
        g2 = build(Path(work))
        ref = home / "ref.json"
        ref.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": t} for s, e, t in TURNS]}))
        people = home / "people.json"
        people.write_text(json.dumps({"people": PEOPLE}))
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
        args = ("--stt", f"script:{ref}", "--listener", "fake")
        with contextlib.ExitStack() as stack:
            summary = asyncio.run(scenario(g2, env, args, home, stack))
    passed(f"the lens ({summary}): a pager over the session's feed; cards and person cards drawn within "
           f"{SHOW_S:.0f} s, laid out and cut to the G2's glyph widths, with their place (n/total) and KEPT; swipes "
           f"page older and newer, a new card jumps to the newest, cards stay; click keeps (the card stays) via g2, "
           f"double click sends nothing; a line to say is a card in talk and casual, never a proposal, never spoken; "
           f"off the record is drawn and holds across a drop; idle LISTENING and NO SESSION, never blank; a dropped "
           f"link and a server crash each return to the same session within {RECONNECT_S:.0f} s with nothing shown "
           f"twice; a new session starts fresh")


if __name__ == "__main__":
    main()
