"""W14 Afterglow: about 90 seconds after a conversation breaks up, one card (what glowed, the door left open, who);
LIKE keeps it, and only kept afterglows reach the day's memory.

Through `familiar serve --listener live` with the deploy's FAMILIAR_AFTERGLOW `on` and every other afterglow setting at
its default, pointed at a local recording Messages endpoint (no network, no model, no spend), with a WebSocket client
as the phone. The clock that matters is the session's audio clock: the client streams minutes of conversation and of
silence in moments, so quiet is simulated exactly; only the 10 s settle is waited out on the wall.

(a) A 150 s conversation with an introduction, then 80 s of quiet: no afterglow; at 100 s of quiet: one `afterglow`
    card (glow, door, who, the person introduced, its span), a `listener` thinking and done with trigger `afterglow`.
    Its request goes to the afterglow model (Opus 5.5 by default), its system prompt is Phosphor's canon byte for
    byte, its user turn the conversation; its row is in requests.jsonl.
(b) LIKE on it keeps it: `familiar afterglow kept` lists it.
(c) A one-minute conversation, then quiet: closed by the ceiling, no request.
(d) A conversation the composer finds nothing in (NOTHING): no card, `done` `pass`, the reply in unshown.jsonl.
(e) `familiar afterglow off`: the server lets the conversation go and tracks nothing; a conversation then quiet makes
    no request, and once `on` again none of its lines is taken up.
(f) Off the record is a boundary: going off mid-conversation (before its quiet) asks nothing while off, however long;
    back on, that conversation's afterglow comes at once (`boundary` `off_record`), with no quiet streamed, and the
    conversation after the pause is another.
(g) End, mid-conversation: no afterglow (the app lets a session go at End, so none could be shown or kept), no
    request, `stopped` at once; logged `afterglow_skipped` `ended`.
(h) `familiar digest` sees only the kept afterglow, none of the others; serve.log holds no afterglow's words.
"""
import asyncio
import datetime as dt
import hashlib
import http.server
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import Client, Recorder, check_env, fail, familiar, passed, read_jsonl, run, server, session_dirs, temp_home

PHOSPHOR = Path(__file__).parent / "fixtures" / "canon-phosphor.md"
RATE = 16000
FILLER = "and the archive grows like a reef where each visitor leaves a thin layer for the next"
GLOWS = {
    "ALPHA": {"glow": "An archive should grow like a reef, one thin layer per visitor.",
              "door": "Who decides when a layer is finished?", "who": "Wren Alvarez"},
    "HOTEL": {"glow": "Tide tables are the oldest open data.", "door": "What would a tide table for talks be?",
              "who": "someone unnamed"},
    "ECHO": {"glow": "Every map is a promise about where to walk.", "door": "Which promise did your last map break?",
             "who": "someone unnamed"},
}
PEOPLE = {"people": [{"name": "Wren Alvarez", "slug": "wren-alvarez", "one_line": "Builds tide archives."}]}


def turns(key: str, start: float, end: float, first: str | None = None) -> list[dict]:
    out, t = [], start
    while t + 10 <= end:
        text = first if (first and t == start) else f"{key} {FILLER}"
        out.append({"start": t, "end": t + 10, "text": text})
        t += 10
    return out


SCRIPT = (turns("ALPHA", 0, 150, "Hi, I'm Wren Alvarez, and ALPHA archives are what I build.")
          + turns("BRAVO", 260, 320) + turns("CHARLIE", 430, 580) + turns("DELTA", 690, 840)
          + turns("HOTEL", 950, 1100) + turns("ECHO", 1250, 1400))


class GlowRecorder(Recorder):
    """The recording endpoint, answering by model: the afterglow model with the conversation's glow (by the key in
    its lines; NOTHING for CHARLIE), every other call (the listener, the digest) NOTHING."""

    def __enter__(self) -> "GlowRecorder":
        rec = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                rec.requests.append(body)
                text = "NOTHING"
                if str(body.get("model", "")).startswith("claude-opus") and "[familiar: afterglow]" in turn(body):
                    key = next((k for k in GLOWS if f"{k} " in turn(body)), None)
                    text = json.dumps(GLOWS[key]) if key else "NOTHING"
                data = rec.stream(body.get("model") or "claude-check-recorder", text).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self


def turn(body: dict) -> str:
    users = [m for m in body.get("messages") or [] if m.get("role") == "user"] or [{}]
    content = users[-1].get("content")
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content or [])


def glow_requests(rec: Recorder) -> list[dict]:
    return [b for b in rec.requests if "[familiar: afterglow]" in turn(b)]


async def stream(c: Client, start: float, end: float) -> None:
    """Session audio from `start` to `end` seconds (silence: the script, not the sound, is what is heard)."""
    for s in range(int(start), int(end)):
        await c.audio(s * RATE, bytes(2 * RATE))


async def heard(c: Client, key: str, n: int, timeout: float) -> None:
    """Wait until `n` final lines of the conversation `key` were sent (script time runs on past the off-the-record
    seconds, so lines are counted, not matched by their audio times)."""
    deadline = time.monotonic() + timeout
    while sum(1 for m in c.seen if m.get("type") == "transcript" and key in str(m.get("text"))) < n:
        if time.monotonic() > deadline:
            fail(f"fewer than {n} lines of {key} heard within {timeout:.0f} s")
        await asyncio.sleep(0.05)


def logged(home: Path, event: str) -> list[dict]:
    rows = []
    for x in (home / "serve.log").read_text().splitlines():
        if x.startswith("{"):
            try:
                rows.append(json.loads(x))
            except ValueError:
                pass
    return [r for r in rows if r.get("event") == event]


def skipped(home: Path) -> list[str]:
    return [r.get("reason") for r in logged(home, "afterglow_skipped")]


async def switch_logged(home: Path, on: bool, timeout: float = 10) -> None:
    deadline = time.monotonic() + timeout
    while not any(r.get("on") is on for r in logged(home, "afterglow_switch")):
        if time.monotonic() > deadline:
            fail(f"the server did not follow `familiar afterglow {'on' if on else 'off'}` within {timeout:.0f} s")
        await asyncio.sleep(0.2)


async def skip_logged(home: Path, reason: str, count: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while skipped(home).count(reason) < count:
        if time.monotonic() > deadline:
            fail(f"no `afterglow_skipped` {reason} logged within {timeout:.0f} s: {skipped(home)}")
        await asyncio.sleep(0.2)


def cli(env: dict, *args: str) -> dict:
    cp = familiar(["afterglow", *args], env, timeout=60, check=True)
    return json.loads(cp.stdout.strip().splitlines()[-1])


async def scenario(ws: str, rec: GlowRecorder, home: Path, env: dict) -> dict:
    out: dict = {}
    async with Client(ws) as c:
        c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE)
        await c.wait("started", 10)

        await stream(c, 0, 230)                                                       # (a)
        await heard(c, "ALPHA", 15, 10)
        await asyncio.sleep(12)                                       # settle passed, 80 s of quiet: not yet
        if glow_requests(rec) or c.find("card", kind="afterglow"):
            fail("(a) an afterglow came after 80 s of quiet; it waits for 90")
        mark, t0 = len(c.seen), time.monotonic()
        await stream(c, 230, 250)
        card = await c.wait("card", 15, since=mark, kind="afterglow")
        out["a_s"] = round(time.monotonic() - t0, 1)
        want = GLOWS["ALPHA"]
        if (card["glow"], card["door"], card["who"], card["boundary"]) != (want["glow"], want["door"], want["who"],
                                                                            "quiet"):
            fail(f"(a) the card {card}")
        if card["people"] != [{"slug": "wren-alvarez", "name": "Wren Alvarez", "heard": "introduced"}]:
            fail(f"(a) the people heard: {card['people']}")
        if card["text"] != f"{want['glow']} · Door: {want['door']} · With {want['who']}" \
                or len(card["text"].split()) >= 40:
            fail(f"(a) the card's text {card['text']!r}")
        span = dt.datetime.fromisoformat(card["to"]) - dt.datetime.fromisoformat(card["from"])
        if span.total_seconds() < 0 or not card["from"].endswith(card["emitted_at"][-6:]):
            fail(f"(a) its span {card['from']} to {card['to']}")
        thinking = c.find("listener", since=mark, state="thinking", trigger="afterglow")
        done = await c.wait("listener", 5, since=mark, state="done", outcome="card", card_id=card["id"])
        if thinking is None or thinking["id"] != done["id"]:
            fail(f"(a) no `listener` thinking for the afterglow, done {done}")
        out["a"] = card

        await c.send(type="react", id=card["id"], verdict="like", via="phone", ref="keep-a")   # (b)
        await c.wait("event", 5, kind="react", ref="keep-a")
        kept = cli(env, "kept", "--day", card["emitted_at"][:10])["kept"]
        if [(k["id"], k["glow"], k["door"]) for k in kept] != [(card["id"], want["glow"], want["door"])]:
            fail(f"(b) `familiar afterglow kept` lists {kept}")

        await stream(c, 250, 420)                                                     # (c) one minute, then quiet
        await skip_logged(home, "short", 1, 20)
        await stream(c, 420, 680)                                                     # (d) NOTHING
        await heard(c, "CHARLIE", 15, 10)
        mark = len(c.seen)
        thinking = await c.wait("listener", 20, since=mark, state="thinking", trigger="afterglow")
        done = await c.wait("listener", 10, since=mark, state="done", id=thinking["id"])
        if (done["outcome"], done["reason"], done["card_id"]) != ("pass", "nothing", None):
            fail(f"(d) the afterglow's done {done}; want pass, nothing, no card")
        if c.find("card", since=mark, kind="afterglow"):
            fail("(d) a conversation the composer found nothing in got a card")
        out["d"] = done

        status = cli(env, "off")                                                      # (e)
        if cli(env, "status")["afterglow"] != "off" or status["afterglow"] != "off":
            fail(f"(e) the switch did not turn off: {status}")
        await switch_logged(home, False)
        sent = len(glow_requests(rec))
        await stream(c, 680, 940)
        await heard(c, "DELTA", 15, 10)
        await asyncio.sleep(12)                                       # quiet and settled: a card were it on
        if len(glow_requests(rec)) != sent:
            fail("(e) an afterglow request went out while switched off")
        cli(env, "on")
        await switch_logged(home, True)

        await stream(c, 940, 1105)                                                    # (f)
        await heard(c, "HOTEL", 15, 10)
        await c.send(type="ai_out")
        await c.wait("event", 5, kind="ai_out")
        sent = len(glow_requests(rec))
        await stream(c, 1105, 1300)                                   # sent while off: neither stored nor heard
        await asyncio.sleep(14)
        if len(glow_requests(rec)) != sent:
            fail("(f) an afterglow request went out off the record")
        mark = len(c.seen)
        await c.send(type="ai_in")
        back = await c.wait("event", 5, kind="ai_in")
        hotel = await c.wait("card", 20, since=mark, kind="afterglow")    # no audio sent since: the pause closed it
        if (hotel["glow"], hotel["boundary"]) != (GLOWS["HOTEL"]["glow"], "off_record") or hotel["to"] >= back["at"]:
            fail(f"(f) back on the record, the card {hotel}")
        out["f"] = hotel

        await stream(c, 1105, 1390)                                                   # (g) End, mid-conversation
        await heard(c, "ECHO", 15, 15)
        mark, t0 = len(c.seen), time.monotonic()
        await c.send(type="stop")
        await c.wait("stopped", 40, since=mark)
        out["g_s"] = round(time.monotonic() - t0, 1)
        if c.find("card", since=mark, kind="afterglow") or c.find("listener", since=mark, trigger="afterglow"):
            fail("(g) End wrote an afterglow no client could keep")
    return out


def main() -> None:
    with temp_home("familiar-w14-afterglow-") as home:
        ref, people = home / "ref.json", home / "people.json"
        ref.write_text(json.dumps({"turns": SCRIPT}))
        people.write_text(json.dumps(PEOPLE))
        (home / "home").mkdir()
        with GlowRecorder() as rec:
            env = {**check_env(home), **rec.env(home), "FAMILIAR_CANON_PHOSPHOR": str(PHOSPHOR),
                   "HOME": str(home / "home"), "FAMILIAR_PEOPLE": str(people), "FAMILIAR_AFTERGLOW": "on"}
            for name in [k for k in env if k.startswith("FAMILIAR_AFTERGLOW_")]:
                env.pop(name)                                        # every afterglow default is what is proved
            with server(env, "--stt", f"script:{ref}", "--listener", "live") as info:
                got = run(asyncio.wait_for(scenario(info["ws"], rec, home, env), 300))
            day = got["a"]["emitted_at"][:10]
            familiar(["digest", "--day", day], env, timeout=120, check=True)
        glows = glow_requests(rec)
        keys = [[k for k in ("ALPHA", "BRAVO", "CHARLIE", "DELTA", "HOTEL", "ECHO") if f"{k} {FILLER}" in turn(b)]
                for b in glows]
        if keys != [["ALPHA"], ["CHARLIE"], ["HOTEL"]]:
            fail(f"afterglow requests for {keys}; want ALPHA, CHARLIE, HOTEL, each alone (none for the short one, "
                 "none for what was said while switched off, none at End)")
        phosphor = PHOSPHOR.read_text()
        for b in glows:
            system = b["system"] if isinstance(b["system"], str) else "".join(x.get("text", "") for x in b["system"])
            if system != phosphor or b.get("model") != "claude-opus-5-5" or "tools" in b:
                fail(f"an afterglow request's model {b.get('model')}, system not Phosphor's canon verbatim, or tools")
        first = turn(glows[0])
        if "Wren Alvarez (introduced" not in first or first.count(f"ALPHA {FILLER}") != 14:
            fail("(a) the afterglow request does not carry the conversation and the person introduced")
        d = next(iter(session_dirs(home, "personal")))
        rows = [r for r in read_jsonl(d / "requests.jsonl") if r.get("trigger") == "afterglow"]
        sha = hashlib.sha256(PHOSPHOR.read_bytes()).hexdigest()
        if [r.get("card_id") for r in rows] != [got["a"]["id"], None, got["f"]["id"]] \
                or any(r.get("system_sha256") != sha or r.get("step") != "afterglow" for r in rows):
            fail(f"requests.jsonl's afterglow rows {rows}")
        unshown = [u for u in read_jsonl(d / "unshown.jsonl") if u.get("trigger") == "afterglow"]
        if [(u.get("step"), u.get("reason"), u.get("text")) for u in unshown] != [("afterglow", "nothing", "NOTHING")]:
            fail(f"(d) unshown.jsonl's afterglow rows {unshown}")
        digest = [b for b in rec.requests if "<familiar_digest>" in turn(b)]
        if len(digest) != 1:
            fail(f"{len(digest)} digest requests")
        text = turn(digest[0])
        if "<kept_afterglows>" not in text or GLOWS["ALPHA"]["glow"] not in text:
            fail("(h) the digest does not carry the kept afterglow")
        for k in ("HOTEL", "ECHO"):
            if GLOWS[k]["glow"] in text:
                fail(f"(h) the digest carries the {k} afterglow, which was never kept")
        if skipped(home) != ["short", "ended"]:
            fail(f"afterglows skipped: {skipped(home)}; want one short, then the one under way at End")
        log = (home / "serve.log").read_text()
        for g in GLOWS.values():
            if g["glow"] in log or g["door"] in log:
                fail("serve.log holds an afterglow's words; they belong only in the session's files")
    passed(f"after 80 s of quiet no afterglow, at 100 s one card {got['a_s']} s later (glow, door, who, the person "
           f"introduced), written by Phosphor's canon on claude-opus-5-5; LIKE kept it and only it reached the "
           f"digest; a one-minute conversation, NOTHING and the off switch made no card (no request while switched "
           f"off, nothing said then taken up after); off the record closed the conversation under way, asked nothing "
           f"while off, and its card (`off_record`) came once back on; End wrote none, `stopped` in {got['g_s']} s")


if __name__ == "__main__":
    main()
