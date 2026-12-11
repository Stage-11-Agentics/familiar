"""W14 Talks: in a talk, after every FAMILIAR_TALK_EVERY minutes of its content, one `talk` card: a question for its
Q&A, a GregorOvich line and a Phosphor line, each voice written on its own canon (Phosphor's ideas 4 and 5).

Through `familiar serve --stt script:<ref> --listener live`, pointed at a local recording Messages endpoint (no network,
no model, no spend), with a WebSocket client as the phone, the talk clock set by FAMILIAR_CLOCK to Saturday of a
synthetic programme, and FAMILIAR_TALK_EVERY at 0.25 (15 s of content):

(a) Two talks on at once and no speaker named: unsure, so no talk request and no card, however much is heard.
(b) The chair names one speaker: he arrives with that line, so the room before it is never the talk's (the Merge
    Captain's triage 1, Dec 3): the naming alone makes no card ((d1) nor a person card: she is on stage), and once a
    whole interval is heard from it on, one
    `talk` card follows (a `listener` thinking and done, trigger `talk`), with the question and both lines; two model
    calls, at once, each with its own canon as the system prompt byte for byte (FAMILIAR_CANON_PRIVATE for
    GregorOvich's, FAMILIAR_CANON_PHOSPHOR for Phosphor's); the user turn carries the talk, the speaker's dossier and
    the transcript from the naming on, and none of the room's lines before it.
(c) The next card is due only after another interval of content, and it names the first card so it says something
    new; when he goes off the record while it is written, it is held (`off_record`), never shown, and kept in
    unshown.jsonl.
(d) A second server, one main-hall talk on and nothing named: the card comes, `source` `whole_venue`.
(e) A third, FAMILIAR_TALK_EVERY unset (the off switch): no talk request, no card.

The files: requests.jsonl holds each call's row (`trigger` `talk`, `agent`, the `system_sha256` of its canon); the
session's cards hold the one card; serve.log holds none of the card's words or the room's.
"""
import asyncio
import hashlib
import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    REPO,
    SYNTHETIC_CANON,
    Client,
    Recorder,
    check_env,
    fail,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    system_text,
    temp_home,
    tone_pcm,
)

PHOSPHOR_CANON = REPO / "checks" / "fixtures" / "canon-phosphor.md"
FRAME = "[familiar: a talk card"
QUESTION = "What did the lighthouse teach you about keeping a lamp lit through fog?"
GREG_LINE = "It is one step from a theory of why the tide tables drift each season."
PHOS_LINE = "one move from naming what drifts"
GREG = json.dumps({"question": QUESTION, "line": GREG_LINE})
PHOS = json.dumps({"line": PHOS_LINE})
DOSSIER = "W14 DOSSIER MARKER: Ada Quill keeps an invented lighthouse on an invented coast."
SLOW_S = 3.0
SAT = "2026-12-05"


def person(slug: str, name: str, start: str, end: str, stage: str, title: str) -> dict:
    return {"slug": slug, "name": name, "one_line": f"{name} is a synthetic speaker.",
            "talks": [{"date": SAT, "start": start, "end": end, "stage": stage, "title": title}]}


PEOPLE = {"people": [person("ada-quill", "Ada Quill", "15:00", "15:30", "Stage 1", "Lighthouses at Night"),
                     person("bram-oduya", "Bram Oduya", "15:00", "15:30", "Stage 2", "Ledgers"),
                     person("cyra-vale", "Cyra Vale", "16:00", "16:30", "Main hall", "The Long Room")]}
TURNS = [(0, 10, "w14 room: the lighthouse metaphor keeps coming back tonight."),
         (10, 20, "w14 room: every season the lamp is cleaned and the lens reset."),
         (20, 30, "w14 room: what the fog hides is not what was there before."),
         (30, 34, "Please welcome Ada Quill to the stage."),
         (34, 44, "w14 room: the tower is the coast and the beam is the voice."),
         (44, 54, "w14 room: you can move a lamp but the rocks remember."),
         (54, 64, "w14 room: the keeper learns the tides faster on an old shore."),
         (64, 74, "w14 room: nobody keeps the same light twice.")]


def install(rec: Recorder) -> None:
    """The recording endpoint, answering a talk card's request by the canon it carries, not by its user turn (both
    voices read the same talk): GregorOvich's question and line, or Phosphor's line. The second card's calls are held
    back `SLOW_S` seconds, so he can go off the record meanwhile. Any other request is the Recorder's as ever."""
    handler = rec.server.RequestHandlerClass
    greg_canon, phos_canon = SYNTHETIC_CANON.read_text(), PHOSPHOR_CANON.read_text()
    original = handler.do_POST

    def do_post(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        body = json.loads(raw or b"{}")
        users = [m for m in body.get("messages") or [] if m.get("role") == "user"] or [{}]
        newest = json.dumps(users[-1], ensure_ascii=False)
        if FRAME not in newest:
            self.rfile = io.BytesIO(raw)
            return original(self)
        rec.requests.append(body)
        system = system_text(body)
        text = GREG if system == greg_canon else PHOS if system == phos_canon else "NOTHING"
        if "Already on his phone" in newest:
            time.sleep(SLOW_S)
        data = Recorder.stream(body.get("model") or "claude-check-recorder", text).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    handler.do_POST = do_post


def talk_requests(rec: Recorder) -> list[dict]:
    return [r for r in rec.requests if FRAME in json.dumps(r.get("messages"), ensure_ascii=False)]


async def stream(c: Client, start: float, end: float) -> None:
    """Session audio from `start` to `end` seconds, sent as fast as the server takes it."""
    pcm, step = tone_pcm(end - start), 8000
    first = round(start * 16000)
    for i in range(0, len(pcm) // 2, step):
        await c.audio(first + i, pcm[2 * i: 2 * (i + step)])


def talk_msgs(c: Client, since: int = 0) -> list[dict]:
    return [m for m in c.seen[since:] if (m.get("type") == "listener" and m.get("trigger") == "talk")
            or (m.get("type") == "card" and m.get("kind") == "talk")]


async def two_stages(ws: str, rec: Recorder) -> dict:
    out: dict = {}
    async with Client(ws) as c:
        task = c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)
        await stream(c, 0, 30.5)                                       # (a) 30 s of the room, nothing named
        await c.wait("transcript", 30, text=TURNS[2][2])
        await asyncio.sleep(3.5)
        if talk_msgs(c) or talk_requests(rec):
            fail(f"(a) two talks on and no speaker named, yet: {talk_msgs(c)} ({len(talk_requests(rec))} requests)")
        mark = len(c.seen)
        await stream(c, 30.5, 34.5)                                    # (b) the chair names Ada Quill
        await c.wait("transcript", 10, since=mark, text=TURNS[3][2])
        await asyncio.sleep(2.5)
        if talk_msgs(c, mark) or talk_requests(rec):                   # 4 s heard in her talk; the 30 s before not
            fail(f"(b) a card from the naming alone, the room before it counted: {talk_msgs(c, mark)}")
        if [m for m in c.seen[mark:] if m.get("type") == "card" and m.get("kind") == "person"]:
            fail("(b) a person card of the speaker named at the start of her own talk")   # (d1) she is on stage
        await stream(c, 34.5, 54.5)                                    # 24 s heard from the naming on
        thinking = await c.wait("listener", 10, since=mark, state="thinking", trigger="talk")
        card = await c.wait("card", 15, since=mark, kind="talk")
        done = await c.wait("listener", 5, since=mark, state="done", id=thinking["id"])
        want_text = f"FOR THE Q&A: {QUESTION}\nGregorOvich: {GREG_LINE}\nPhosphor: {PHOS_LINE}"
        if card["text"] != want_text or card["question"] != QUESTION or card["lines"] != [
                {"agent": "gregorovich", "text": GREG_LINE}, {"agent": "phosphor", "text": PHOS_LINE}]:
            fail(f"(b) the card: {card}")
        talk = card["talk"]
        if (talk["title"], talk["stage"], talk["source"], talk["n"], talk["speakers"]) != (
                "Lighthouses at Night", "Stage 1", "heard", 1, [{"slug": "ada-quill", "name": "Ada Quill"}]):
            fail(f"(b) the card's talk: {talk}")
        if (done["outcome"], done["card_id"], len(done["calls"])) != ("card", card["id"], 2):
            fail(f"(b) its done: {done}")
        reqs = talk_requests(rec)
        if len(reqs) != 2:
            fail(f"(b) {len(reqs)} talk requests; want two, one per voice")
        systems = sorted(system_text(r) for r in reqs)
        if systems != sorted([SYNTHETIC_CANON.read_text(), PHOSPHOR_CANON.read_text()]):
            fail("(b) the two calls' system prompts are not the two canons, byte for byte")
        for r in reqs:
            turn = json.dumps(r["messages"], ensure_ascii=False)
            for need in ("Lighthouses at Night", DOSSIER, "Please welcome Ada Quill", TURNS[5][2], "Stage 1"):
                if need not in turn:
                    fail(f"(b) a talk request's user turn lacks {need!r}")
            for room in TURNS[:3]:                                     # heard before he was found in her talk
                if room[2] in turn:
                    fail(f"(b) a talk request's user turn holds the room before the naming: {room[2]!r}")
            if len(r["messages"]) != 1:
                fail(f"(b) a talk request carries {len(r['messages'])} turns; want the one frame")
        out["b"] = card

        mark, sent = len(c.seen), len(talk_requests(rec))              # (c) one more interval, then off the record
        await stream(c, 54.5, 64.5)
        await asyncio.sleep(2.5)
        if talk_msgs(c, mark):
            fail(f"(c) a second card before a whole interval more: {talk_msgs(c, mark)}")
        await stream(c, 64.5, 74.5)
        thinking = await c.wait("listener", 15, since=mark, state="thinking", trigger="talk")
        deadline = time.monotonic() + 10
        while len(talk_requests(rec)) < sent + 2:
            if time.monotonic() > deadline:
                fail("(c) the second card's calls never reached the endpoint")
            await asyncio.sleep(0.05)
        await c.send(type="ai_out")
        await c.wait("event", 5, since=mark, kind="ai_out")
        done = await c.wait("listener", SLOW_S + 10, since=mark, state="done", id=thinking["id"])
        if (done["outcome"], done["held"], done["card_id"]) != ("held", "off_record", None):
            fail(f"(c) the card written while off the record: done {done}")
        turn = json.dumps(talk_requests(rec)[-1]["messages"], ensure_ascii=False)
        if QUESTION not in turn or "Already on his phone" not in turn:
            fail("(c) the second card's request does not name the first card")
        await c.send(type="ai_in")
        await asyncio.sleep(2.5)
        if [m for m in c.seen[mark:] if m.get("type") == "card" and m.get("kind") == "talk"]:
            fail("(c) a talk card was shown after going off the record")
        await c.send(type="stop")
        await c.wait("stopped", 30)
        task.cancel()
    return out


async def one_card(ws: str, want: bool) -> list[dict]:
    async with Client(ws) as c:
        task = c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)
        await stream(c, 0, 30.5)
        await c.wait("transcript", 30, text=TURNS[2][2])
        if want:
            await c.wait("card", 15, kind="talk")
        else:
            await asyncio.sleep(3.5)
        await c.send(type="stop")
        await c.wait("stopped", 30)
        task.cancel()
        return talk_msgs(c)


def main() -> None:
    ref = {"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}
    with temp_home("familiar-w14-talks-") as home:
        (home / "ref.json").write_text(json.dumps(ref))
        (home / "people.json").write_text(json.dumps(PEOPLE))
        (home / "dossiers").mkdir()
        (home / "dossiers" / "ada-quill.md").write_text(f"---\nname: Ada Quill\n---\n# Ada Quill\n\n{DOSSIER}\n")
        args = ("--stt", f"script:{home / 'ref.json'}", "--listener", "live")
        with Recorder() as rec:
            install(rec)
            base = {**check_env(home), **rec.env(home), "FAMILIAR_PEOPLE": str(home / "people.json"),
                    "FAMILIAR_CANON_PHOSPHOR": str(PHOSPHOR_CANON), "FAMILIAR_DOSSIERS": str(home / "dossiers"),
                    "FAMILIAR_COMPOSE_SEARCH": "off", "FAMILIAR_TALK_EVERY": "0.25"}
            for name in ("FAMILIAR_TALK_MODEL", "FAMILIAR_TALK_EFFORT", "FAMILIAR_SCHEDULE"):
                base.pop(name, None)
            with server({**base, "FAMILIAR_CLOCK": f"{SAT}T15:01:00-08:00"}, *args) as info:
                got = run(asyncio.wait_for(two_stages(info["ws"], rec), 180))
            with temp_home("familiar-w14-venue-") as venue:
                env = {**base, "FAMILIAR_HOME": str(venue), "FAMILIAR_CLOCK": f"{SAT}T16:01:00-08:00"}
                with server(env, *args) as info:
                    whole = run(asyncio.wait_for(one_card(info["ws"], True), 120))
            cards = [m for m in whole if m.get("type") == "card"]
            if len(cards) != 1 or cards[0]["talk"]["source"] != "whole_venue" or cards[0]["talk"]["stage"] != (
                    "Main hall"):
                fail(f"(d) the main-hall talk: {cards}")
            before = len(talk_requests(rec))
            with temp_home("familiar-w14-off-") as off:
                env = {**base, "FAMILIAR_HOME": str(off), "FAMILIAR_CLOCK": f"{SAT}T16:01:00-08:00"}
                env.pop("FAMILIAR_TALK_EVERY")
                with server(env, *args) as info:
                    nothing = run(asyncio.wait_for(one_card(info["ws"], False), 120))
                if nothing or len(talk_requests(rec)) != before:
                    fail(f"(e) with FAMILIAR_TALK_EVERY unset: {nothing}")
                off_rows = [r for d in session_dirs(off) for r in read_jsonl(d / "requests.jsonl")
                            if r.get("trigger") == "talk"]
                if off_rows:
                    fail(f"(e) talk rows with the switch off: {off_rows}")
        d = next(iter(session_dirs(home, "personal")), None)
        if d is None:
            fail("no session folder")
        rows = [r for r in read_jsonl(d / "requests.jsonl") if r.get("trigger") == "talk"]
        shas = {"gregorovich": hashlib.sha256(Path(base["FAMILIAR_CANON_PRIVATE"]).read_bytes()).hexdigest(),
                "phosphor": hashlib.sha256(PHOSPHOR_CANON.read_bytes()).hexdigest()}
        if sorted((r["agent"], r["step"], r["system_sha256"] == shas[r["agent"]]) for r in rows) != sorted(
                [("gregorovich", "talk", True), ("phosphor", "talk", True)] * 2):
            fail(f"requests.jsonl's talk rows: {[(r.get('agent'), r.get('step'), r.get('card_id')) for r in rows]}")
        if sorted(bool(r["card_id"]) for r in rows) != [False, False, True, True]:
            fail("requests.jsonl: the shown card's id is not on its two rows alone")
        kinds = [c["kind"] for c in read_jsonl(d / "cards.jsonl") if c["kind"] in ("talk", "person")]
        if kinds != ["talk"]:                                         # (d1) no card of the speaker on stage
            fail(f"cards.jsonl holds {kinds}")
        held = [(u.get("agent"), u.get("reason"), (u.get("talk") or {}).get("n"))
                for u in read_jsonl(d / "unshown.jsonl") if u.get("trigger") == "talk"]
        if held != [("gregorovich", "off_record", 2), ("phosphor", "off_record", 2)]:
            fail(f"unshown.jsonl's talk rows: {held}")
        log = (home / "serve.log").read_text()
        for secret in (QUESTION, GREG_LINE, PHOS_LINE, TURNS[4][2], DOSSIER):
            if secret in log:
                fail(f"serve.log holds {secret!r}")
    passed(f"two talks on and nothing named: no card; the chair names Ada Quill: one `talk` card "
           f"({got['b']['id']}, n 1, source heard) from two calls at once, each on its own canon (sha256 on its row), "
           f"its frame carrying the talk, the dossier and the transcript from the naming on (none of the room "
           f"before it, and no card from the naming alone); the next only after a whole interval more, "
           f"naming the first, held off_record and kept in unshown.jsonl; the lone main-hall talk is carded; "
           f"FAMILIAR_TALK_EVERY unset makes none; serve.log holds no words")


if __name__ == "__main__":
    main()
