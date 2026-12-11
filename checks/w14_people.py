"""W14 People: minted cards for the people Atin meets, and the promises made (PROTOCOL.md, w14; Phosphor's ideas 6
and 7). The clock is simulated (FAMILIAR_CLOCK, Friday Dec 4, 3:41 PM Pacific), so a card's time and a promise's day
are known in advance.

1. Through a real server (`--stt script:`, `--listener fake`, FAMILIAR_MET and FAMILIAR_PROMISES on, the ledger's
   reader `fake`), a producer streams a conversation: a stranger introduces themself and Atin promises a paper (one
   `remember` card for both, `Met Wren Ito, 3:41 PM: ...`, with `met` and `promises`); an attendee with nothing but a
   name introduces themself under the card ceiling (their person card at once; their meeting kept, its card held
   `gap` and shown on its own once the gap has passed, recorded as released); a speaker in the people file
   introduces themself (their person card; the meeting kept, no second card); an ask after the gap (its own card); a
   promise heard just before Atin goes off the record (no card while off; its card once he is back). A second server
   on the same home (a restart) reads the weekend from disk: the stranger named later is carded like anyone in the
   people file (`Met Fri 3:41 PM: ...`), the attendee's card carries what they said, and a promise said just before
   the stop is kept.
2. `familiar promises` and `familiar met`: every promise, by day (the simulated day lists them, the next day none),
   with the line Atin left with his contact card (`leave.jsonl`); every meeting. The drafts: one per promise
   (FAMILIAR_DRAFT_MODEL=template), saved with a stand-in draft command (`draft new`, To Atin's own address,
   never a send), recorded with `--mark`, and a second run saves nothing. `familiar met add`: a stranger added by an
   agent with a note, then again with a new note (one manual row, the new note), listed by `familiar met --json` with
   `by` and `note`; a file person added by name (their slug, `file` true).
3. The live reader through a local recording endpoint: the canon is the system prompt verbatim, the window in the user
   turn, one `requests.jsonl` row (`trigger` `ledger`, `system_sha256`, its card's id); a name the transcript never
   said and a quote it does not hold are left out; off the record no request is made until he is back.
4. With `--live` (default on): the real reader (FAMILIAR_LEDGER_MODEL, default claude-opus-5-5) on the real private
   canon reads a conversation with a stage introduction, a stranger, Atin's own introduction, a suggestion and two
   promises: the stranger is met with what she does, Atin never is, and every promise kept rests on words said.

Run: `checks/on_atlas.sh w14_people.py [--no-live] [--model M]`. Budget: about 2 minutes; the live leg about $0.02.
"""
import argparse
import asyncio
import hashlib
import json
import os
import stat
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    RATE,
    SYNTHETIC_CANON,
    Client,
    Recorder,
    check_env,
    fail,
    familiar,
    passed,
    read_jsonl,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    system_text,
    temp_home,
    tone_pcm,
)

CLOCK = "2026-12-04T15:41:00-08:00"
DAY, NEXT_DAY = "2026-12-04", "2026-12-05"
FRAME_N = RATE // 10
GAP_S = 15.0          # the ledger's card gap (familiar.ledger.CARD_GAP_S)
SETTLE_S = 6.0        # seconds from the last cue to the read (familiar.ledger.SETTLE_S)
PEOPLE = {"people": [
    {"slug": "mira", "name": "Mira", "one_line": "Writes about lighthouses.", "sounds_like": ["Myra"]},
    {"slug": "mara-quill", "name": "Mara Quill", "one_line": "Builds evals."},
    {"slug": "corwin-kole", "name": "Corwin Kole", "kind": "attendee"},
]}
TURNS1 = [
    (1, 3, "So what brings you to the conference?"),
    (3, 7, "Hi, I'm Wren Ito. I build memory tools for agents."),
    (7, 10, "Oh, that's great. I'll send you that paper on episodic memory."),
    (11, 14, "And I'm Corwin Kole. I study coral reef sound."),
    (15, 18, "I'm Mira, by the way."),
    (19, 22, "Email me about the residency."),
    (23, 26, "I'll send you the slides tomorrow."),
]
TURNS2 = [
    (1, 4, "Wren Ito said the same thing yesterday."),
    (5, 8, "Corwin Kole was there too."),
    (9, 12, "I'll introduce you to Jun Takeda."),
]
LEAVE = {"at": "2026-12-04T18:40:00-08:00", "line": "Summit, Fri 6:40 PM: we talked about evals. Atin will send "
         "the eval harness.", "composed": "x", "edited": False, "with": "Mara Quill"}
LIVE_TURNS = [
    (1, 5, "Thanks for coming to my talk, everyone. I'm Hal Brennan, and today I'll talk about scaling laws."),
    (6, 10, "Hey, nice to meet you. I'm Priya Halloran, I run the robotics lab at Berkeley."),
    (10, 13, "Oh cool, I'm Atin. I work on agents."),
    (13, 17, "You should meet Jun Takeda, she's doing the same thing with drones."),
    (17, 20, "Definitely. I'll send you my notes on agent memory tonight."),
    (20, 23, "Great, and email me the link to your talk."),
]


def write_ref(path: Path, turns: list[tuple]) -> Path:
    path.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": x} for s, e, x in turns]}))
    return path


class Producer:
    """A phone that streams a clip's audio up to a session second at a time."""

    def __init__(self, client: Client, seconds: float):
        self.c, self.pcm, self.sent = client, tone_pcm(seconds), 0

    async def to(self, second: float) -> None:
        n = min(len(self.pcm) // 2, int(second * RATE))
        while self.sent < n:
            m = min(FRAME_N, n - self.sent)
            await self.c.audio(self.sent, self.pcm[2 * self.sent:2 * (self.sent + m)])
            self.sent += m
            await asyncio.sleep(0.002)
        await self.c.wait("ack", 10, samples=n)


def cards(c: Client, since: int = 0, kind: str | None = None) -> list[dict]:
    return [m for m in c.seen[since:] if m.get("type") == "card" and (kind is None or m.get("kind") == kind)]


def ledger_cards(c: Client, since: int = 0) -> list[dict]:
    return [m for m in cards(c, since, "remember") if "met" in m or "promises" in m]


async def wait_rows(path: Path, n: int, timeout: float, what: str) -> list[dict]:
    deadline = time.monotonic() + timeout
    while True:
        rows = read_jsonl(path) if path.exists() else []
        if len(rows) >= n:
            return rows
        if time.monotonic() > deadline:
            fail(f"{what}: {path.name} has {len(rows)} rows after {timeout:.0f} s; expected {n}")
        await asyncio.sleep(0.1)


async def wait_card(c: Client, since: int, timeout: float, what: str) -> dict:
    deadline = time.monotonic() + timeout
    while not ledger_cards(c, since):
        if time.monotonic() > deadline:
            fail(f"{what}: no ledger card within {timeout:.0f} s; cards seen: "
                 f"{[(m.get('kind'), m.get('text', '')[:50]) for m in cards(c)]}")
        await asyncio.sleep(0.05)
    return ledger_cards(c, since)[0]


async def start(c: Client) -> str:
    await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE, mode="talk")
    return (await c.wait("started", 10))["session_id"]


# --- 1. the fake reader through a real server ----------------------------------------------------------------------

async def session_one(ws: str, home: Path) -> dict:
    async with Client(ws) as c:
        task = c.follow()
        sid = await start(c)
        folder = next(p for p in session_dirs(home, "personal") if p.name == sid)
        p = Producer(c, TURNS1[-1][1] + 2)
        await p.to(10.2)
        card1 = await wait_card(c, 0, SETTLE_S + 6, "a stranger and a promise")
        t1 = time.monotonic()
        want = ("Met Wren Ito, 3:41 PM: build memory tools for agents. "
                "Promise: I'll send you that paper on episodic memory.")
        if card1["text"] != want:
            fail(f"the first card reads {card1['text']!r}; expected {want!r}")
        if card1["met"] != [{"slug": "met-wren-ito", "name": "Wren Ito"}] or card1["promises"] != [f"{sid}/1"]:
            fail(f"the first card's met and promises: {card1.get('met')} {card1.get('promises')}")
        # An attendee with nothing but a name, under the gap: their person card at once; their meeting kept, held for
        # the gap (shown once it has passed, below).
        n = len(c.seen)
        await p.to(14.2)
        person = await c.wait("card", 3, since=n, kind="person")
        if person["person"]["slug"] != "corwin-kole" or person["heard"] != "introduced":
            fail(f"the attendee's introduction brought {person['person']['slug']} {person['heard']}")
        met = await wait_rows(folder / "met.jsonl", 2, SETTLE_S + 6, "the attendee's meeting")
        if (met[1]["slug"], met[1]["file"], met[1]["held"], met[1]["card_id"]) != ("corwin-kole", True, "gap", None):
            fail(f"the attendee's meeting row: {met[1]}")
        # A speaker in the people file: their person card; the meeting kept, no second card.
        n = len(c.seen)
        await p.to(18.2)
        speaker = await c.wait("card", 3, since=n, kind="person")
        if speaker["person"]["slug"] != "mira":
            fail(f"the speaker's introduction brought {speaker['person']['slug']}")
        met = await wait_rows(folder / "met.jsonl", 3, SETTLE_S + 6, "the speaker's meeting")
        if (met[2]["slug"], met[2]["held"]) != ("mira", "known"):
            fail(f"the speaker's meeting row: {met[2]}")
        if len(ledger_cards(c)) != 1:
            fail(f"ledger cards under the gap and for a known person: {[m['text'] for m in ledger_cards(c)]}")
        # The gap delays, it does not drop: the attendee's held meeting shows once it has passed.
        late = await wait_card(c, 1 + c.seen.index(card1), max(1.0, t1 + GAP_S + 4 - time.monotonic()),
                               "the attendee's held meeting, once the gap has passed")
        t_late = time.monotonic()
        if late["text"] != "Met Corwin Kole, 3:41 PM: study coral reef sound." or t_late < t1 + GAP_S - 0.5 \
                or late["met"] != [{"slug": "corwin-kole", "name": "Corwin Kole"}]:
            fail(f"the held meeting's card: {late} at {t_late - t1:.1f} s after the first")
        released = [r for r in read_jsonl(folder / "ledger.jsonl") if r.get("released")]
        if [(r["released"], r["met"]) for r in released] != [(late["id"], ["corwin-kole"])]:
            fail(f"the release's ledger.jsonl row: {released}")
        # An ask after the gap: its own card.
        await asyncio.sleep(max(0.0, t_late + GAP_S + 0.5 - time.monotonic()))
        n = len(c.seen)
        await p.to(22.2)
        card2 = await wait_card(c, n, SETTLE_S + 6, "an ask")
        t2 = time.monotonic()
        if not card2["text"].startswith("Promise, 3:4") or "Email me about the residency" not in card2["text"] \
                or card2["promises"] != [f"{sid}/2"]:
            fail(f"the ask's card: {card2}")
        # Off the record: no card while off, its card once back.
        await asyncio.sleep(max(0.0, t2 + GAP_S + 0.5 - time.monotonic()))
        n = len(c.seen)
        await p.to(26.2)
        await c.wait("transcript", 5, since=n, text=TURNS1[6][2])
        await c.send(type="ai_out")
        await c.wait("event", 3, since=n, kind="ai_out")
        await asyncio.sleep(SETTLE_S + 2)
        if ledger_cards(c, n):
            fail(f"a ledger card while off the record: {ledger_cards(c, n)}")
        n2 = len(c.seen)
        await c.send(type="ai_in")
        card3 = await wait_card(c, n2, 4, "the promise heard before going off the record, once back")
        if "I'll send you the slides tomorrow" not in card3["text"]:
            fail(f"the card after ai_in: {card3['text']!r}")
        await c.send(type="stop")
        await c.wait("stopped", 30)
        task.cancel()
        return {"sid": sid, "folder": folder, "cards": [card1, late, card2, card3]}


async def session_two(ws: str, home: Path) -> dict:
    async with Client(ws) as c:
        task = c.follow()
        sid = await start(c)
        folder = next(p for p in session_dirs(home, "personal") if p.name == sid)
        p = Producer(c, TURNS2[-1][1] + 1)
        await p.to(4.2)
        wren = await c.wait("card", 3, kind="person")
        if wren["person"]["slug"] != "met-wren-ito" or wren["heard"] != "mentioned" \
                or wren["person"]["one_line"] != "Met Fri 3:41 PM: build memory tools for agents." \
                or wren["photo_url"] is not None:
            fail(f"the stranger named on a later session: {wren}")
        n = len(c.seen)
        await p.to(8.2)
        corwin = await c.wait("card", 3, since=n, kind="person")
        if corwin["person"]["slug"] != "corwin-kole" or \
                corwin["person"]["one_line"] != "Met Fri 3:41 PM: study coral reef sound.":
            fail(f"the attendee's card after they said what they do: {corwin['person']}")
        await p.to(12.2)
        await c.wait("transcript", 5, text=TURNS2[2][2])
        await c.send(type="stop")                         # before the window falls due: the stop reads it
        await c.wait("stopped", 30)
        task.cancel()
    rows = read_jsonl(folder / "promises.jsonl")
    if [r["what"] for r in rows] != ["I'll introduce you to Jun Takeda"]:
        fail(f"the promise said just before the stop: {rows}")
    return {"sid": sid, "folder": folder, "wren": wren, "corwin": corwin}


def leg_server(home: Path) -> tuple[dict, dict]:
    people = home / "people.json"
    people.write_text(json.dumps(PEOPLE))
    extra = {"FAMILIAR_PEOPLE": str(people), "FAMILIAR_MET": "on", "FAMILIAR_PROMISES": "on",
             "FAMILIAR_LEDGER_MODEL": "fake", "FAMILIAR_CLOCK": CLOCK}
    env = check_env(home, extra=extra)
    with server(env, "--stt", f"script:{write_ref(home / 'ref1.json', TURNS1)}", "--listener", "fake") as srv:
        one = asyncio.run(session_one(srv["ws"], home))
    with server(env, "--stt", f"script:{write_ref(home / 'ref2.json', TURNS2)}", "--listener", "fake") as srv:
        two = asyncio.run(session_two(srv["ws"], home))
    promises = read_jsonl(one["folder"] / "promises.jsonl")
    if [(r["key"], r["day"], r["held"]) for r in promises] != [(f"{one['sid']}/{k}", DAY, None) for k in (1, 2, 3)]:
        fail(f"session one's promises: {[(r['key'], r['day'], r['held']) for r in promises]}")
    if [r["card_id"] for r in promises] != [one["cards"][k]["id"] for k in (0, 2, 3)]:
        fail("a promise row does not name the card that showed it")
    for name in ("met.jsonl", "promises.jsonl"):
        for row in read_jsonl(one["folder"] / name):
            if row["quote"].lower().rstrip(".") not in " ".join(t[2] for t in TURNS1).lower():
                fail(f"{name}: a row rests on words never said: {row['quote']!r}")
    (one["folder"] / "leave.jsonl").write_text(json.dumps(LEAVE) + "\n")
    return one, two


# --- 2. the CLI and the drafts -------------------------------------------------------------------------------------

FAKE_DRAFTS = """#!{python}
import json, os, sys
log = os.environ["FAKE_DRAFTS_LOG"]
n = len(open(log).read().splitlines()) + 1 if os.path.exists(log) else 1
with open(log, "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "body": sys.stdin.read()}}) + "\\n")
print(f"saved draft MFAKE{{n}} to operator@example.com")
print(f"open:    https://mail.example.org/drafts/MFAKE{{n}}")
"""


def jsonl(stdout: str) -> list[dict]:
    return [json.loads(x) for x in stdout.splitlines() if x.strip()]


def leg_cli(home: Path, one: dict, two: dict) -> str:
    env = check_env(home, extra={"FAMILIAR_DRAFT_MODEL": "template", "FAMILIAR_CLOCK": CLOCK})
    every = jsonl(familiar(["promises", "--json"], env, check=True).stdout)
    want = ["I'll send you that paper on episodic memory", "Email me about the residency",
            "I'll send you the slides tomorrow", LEAVE["line"], "I'll introduce you to Jun Takeda"]
    if sorted(r["what"] for r in every) != sorted(want):
        fail(f"`familiar promises`: {[r['what'] for r in every]}")
    leave = next(r for r in every if r["source"] == "leave")
    if (leave["person"], leave["owner"]) != ("Mara Quill", "atin"):
        fail(f"the line left with his card: {leave}")
    on_day = jsonl(familiar(["promises", "--day", DAY, "--json"], env, check=True).stdout)
    next_day = jsonl(familiar(["promises", "--day", NEXT_DAY, "--json"], env, check=True).stdout)
    if len(on_day) != 5 or next_day:
        fail(f"`familiar promises --day`: {len(on_day)} on {DAY}, {len(next_day)} on {NEXT_DAY}")
    text = familiar(["promises"], env, check=True).stdout
    if "Atin owes" not in text or "Fri Dec 4, 3:41 PM" not in text:
        fail(f"`familiar promises` as text: {text[:400]!r}")
    met = jsonl(familiar(["met", "--day", DAY, "--json"], env, check=True).stdout)
    if [(r["name"], r["file"]) for r in met] != [("Wren Ito", False), ("Corwin Kole", True), ("Mira", True)]:
        fail(f"`familiar met`: {[(r['name'], r['file']) for r in met]}")
    # The drafts: one per promise, then saved by a stand-in draft command, recorded, and never twice.
    drafts = json.loads(familiar(["promises", "--drafts", "--json"], env, check=True).stdout)
    if sorted(d["key"] for d in drafts) != sorted(r["key"] for r in every) or any(d["saved"] for d in drafts):
        fail(f"`familiar promises --drafts`: {[(d['key'], d['saved']) for d in drafts]}")
    if not all(d["body"].startswith("Hi ") and d["body"].rstrip().endswith("Atin") for d in drafts):
        fail(f"a draft's body: {drafts[0]['body']!r}")
    fake = home / "fake-drafts"
    fake.write_text(FAKE_DRAFTS.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    log = home / "fake-drafts.jsonl"
    penv = {**env, "FAKE_DRAFTS_LOG": str(log)}
    payload = json.dumps(drafts)
    pushed = jsonl(_run(["promises", "--push", "--command", f"{fake} draft new"], penv, payload))
    calls = read_jsonl(log)
    if len(calls) != len(drafts) or len(pushed) != len(drafts) or any("error" in p for p in pushed):
        fail(f"`familiar promises --push`: {len(calls)} calls, {pushed}")
    for call in calls:
        argv = call["argv"]
        if argv[:2] != ["draft", "new"] or argv[argv.index("--to") + 1] != "operator@example.com" or "send" in argv \
                or not call["body"].startswith("[For "):
            fail(f"a draft command call: {argv} {call['body'][:80]!r}")
    familiar(["promises", "--mark", *[f"{p['key']}={p['draft_id']}" for p in pushed]], env, check=True)
    again = json.loads(familiar(["promises", "--drafts", "--json"], env, check=True).stdout)
    if not all(d["saved"] and d["saved"]["draft_id"].startswith("MFAKE") for d in again):
        fail("after --mark, a draft is not recorded as saved")
    _run(["promises", "--push", "--command", f"{fake} draft new"], penv, json.dumps(again))
    if len(read_jsonl(log)) != len(drafts):
        fail("a second push saved a draft again")
    # `familiar met add`: an agent records a stranger, then a new note the same day (one row), and a file person.
    aenv = {**env, "FAMILIAR_PEOPLE": str(home / "people.json")}
    add = ["met", "add", "Rin Sato", "--by", "tracer-bullet", "--at", "3:50 PM"]
    first = json.loads(familiar([*add, "--note", "builds kite sensors"], aenv, check=True).stdout)
    second = json.loads(familiar([*add, "--note", "builds kite sensors for storm chasers"], aenv, check=True).stdout)
    if (first["action"], second["action"], first["slug"], first["file"], first["day"]) != (
            "added", "updated", "met-rin-sato", False, DAY):
        fail(f"`familiar met add` twice: {first} then {second}")
    rows = [(r["slug"], r["note"], r["by"], r["source"]) for r in read_jsonl(Path(second["path"]))]
    if rows != [("met-rin-sato", "builds kite sensors for storm chasers", "tracer-bullet", "manual")]:
        fail(f"the manual rows after two adds: {rows}")
    listed = [(r["slug"], r["by"], r["note"]) for r in jsonl(familiar(["met", "--json"], aenv, check=True).stdout)
              if r.get("source") == "manual"]
    if listed != [("met-rin-sato", "tracer-bullet", "builds kite sensors for storm chasers")]:
        fail(f"`familiar met --json` lists the manual rows as {listed}")
    mira = json.loads(familiar(["met", "add", "Mira"], aenv, check=True).stdout)
    if (mira["action"], mira["slug"], mira["file"]) != ("added", "mira", True):
        fail(f"`familiar met add Mira`: {mira}")
    return (f"{len(every)} promises listed and drafted, {len(met)} people met, `familiar met add` added, updated "
            f"and listed a stranger and resolved Mira")


def _run(args: list[str], env: dict, stdin: str) -> str:
    import subprocess
    cp = subprocess.run([sys.executable, "-m", "familiar", *args], env=env, input=stdin, capture_output=True,
                        text=True, timeout=120, cwd=Path(__file__).resolve().parent.parent)
    if cp.returncode != 0:
        fail(f"`familiar {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout)[-400:]}")
    return cp.stdout


# --- 3. the live reader through a recording endpoint --------------------------------------------------------------

RECORDED = json.dumps({
    "met": [{"name": "Wren Ito", "does": "builds memory tools for agents",
             "quote": "I'm Wren Ito. I build memory tools for agents"},
            {"name": "Zed Ghost", "does": "haunts", "quote": "I build memory tools"}],
    "promises": [{"person": "Wren Ito", "owner": "atin", "what": "send Wren Ito the paper on episodic memory",
                  "quote": "I'll send you that paper on episodic memory"},
                 {"person": "Jun", "owner": "them", "what": "Jun will call you", "quote": "Jun will call you"}]})
REC_TURNS = TURNS1[:3] + [(12, 15, "Let's stay in touch.")]


async def session_recorded(ws: str, rec: Recorder) -> dict:
    async with Client(ws) as c:
        task = c.follow()
        sid = await start(c)
        p = Producer(c, REC_TURNS[-1][1] + 1)
        await p.to(10.2)
        card = await wait_card(c, 0, SETTLE_S + 6, "the recorded reply")
        asked = len(rec.requests)
        n = len(c.seen)
        await p.to(15.2)
        await c.wait("transcript", 5, since=n, text=REC_TURNS[3][2])
        await c.send(type="ai_out")
        await asyncio.sleep(SETTLE_S + 2)
        if len(rec.requests) != asked:
            fail("a ledger request was made off the record")
        await c.send(type="ai_in")
        deadline = time.monotonic() + 4
        while len(rec.requests) == asked and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if len(rec.requests) != asked + 1:
            fail("no ledger request once back on the record")
        await asyncio.sleep(0.5)
        await c.send(type="stop")
        await c.wait("stopped", 30)
        task.cancel()
        return {"sid": sid, "card": card}


def leg_recorded(home: Path) -> str:
    with Recorder({"[familiar: people met and promises]": RECORDED}) as rec:
        env = check_env(home, extra={**rec.env(home), "FAMILIAR_MET": "on", "FAMILIAR_PROMISES": "on",
                                     "FAMILIAR_LEDGER_MODEL": "claude-check-recorder", "FAMILIAR_CLOCK": CLOCK})
        with server(env, "--stt", f"script:{write_ref(home / 'ref.json', REC_TURNS)}", "--listener", "off") as srv:
            got = asyncio.run(session_recorded(srv["ws"], rec))
        first = rec.requests[0]
    canon = SYNTHETIC_CANON.read_bytes()
    if system_text(first) != canon.decode():
        fail("the ledger's request does not carry the canon verbatim as its system prompt")
    user = json.dumps(first["messages"], ensure_ascii=False)
    if "[familiar: people met and promises]" not in user or "Hi, I'm Wren Ito" not in user:
        fail("the ledger's user turn does not carry its frame and the transcript")
    want = "Met Wren Ito, 3:41 PM: builds memory tools for agents. Promise: send Wren Ito the paper on episodic memory."
    if got["card"]["text"] != want:
        fail(f"the recorded reply's card: {got['card']['text']!r}; expected {want!r} (Zed Ghost and Jun left out)")
    folder = session_dirs(home, "personal")[0]
    rows = [r for r in read_jsonl(folder / "requests.jsonl") if r.get("trigger") == "ledger"]
    if len(rows) != 2 or rows[0]["card_id"] != got["card"]["id"] or rows[0]["model"] != "claude-check-recorder" \
            or rows[0]["system_sha256"] != hashlib.sha256(canon).hexdigest():
        fail(f"the ledger's requests.jsonl rows: {rows}")
    reads = read_jsonl(folder / "ledger.jsonl")
    if len(reads) != 2 or sorted(d["reason"] for d in reads[0]["dropped"]) != ["name_not_said", "quote_not_said"] \
            or reads[0]["reply"] != RECORDED:
        fail(f"ledger.jsonl does not record the reads and what was left out: {reads}")
    promises = read_jsonl(folder / "promises.jsonl")
    if [(p["person"], p["owner"]) for p in promises] != [("Wren Ito", "atin")]:
        fail(f"the recorded promises: {promises}")
    return "the recorded reply's unsaid name and quote left out; no request off the record"


# --- 4. the real reader --------------------------------------------------------------------------------------------

async def session_live(ws: str) -> dict:
    async with Client(ws) as c:
        task = c.follow()
        sid = await start(c)
        p = Producer(c, LIVE_TURNS[-1][1] + 1)
        await p.to(LIVE_TURNS[-1][1] + 0.2)
        card = await wait_card(c, 0, SETTLE_S + 45, "the live reader")
        await c.send(type="stop")
        await c.wait("stopped", 60)
        task.cancel()
        return {"sid": sid, "card": card}


def leg_live(home: Path, model: str) -> str:
    spend_guard()
    env = check_env(home, real_canon=True, extra={"FAMILIAR_MET": "on", "FAMILIAR_PROMISES": "on",
                                                  "FAMILIAR_LEDGER_MODEL": model, "FAMILIAR_CLOCK": CLOCK})
    with server(env, "--stt", f"script:{write_ref(home / 'ref.json', LIVE_TURNS)}", "--listener", "off") as srv:
        got = asyncio.run(session_live(srv["ws"]))
    folder = session_dirs(home, "personal")[0]
    usd = spend_record("w14_people", folder)
    met = read_jsonl(folder / "met.jsonl")
    promises = read_jsonl(folder / "promises.jsonl")
    names = [m["name"] for m in met]
    priya = next((m for m in met if m["name"] == "Priya Halloran"), None)
    if priya is None or "robot" not in priya["does"].lower():
        fail(f"the live reader did not meet Priya Halloran with what she does: {met}; its reads: "
             f"{read_jsonl(folder / 'ledger.jsonl')}")
    if any("atin" in n.lower() for n in names):
        fail(f"the live reader minted Atin himself: {names}")
    said = " ".join(t[2] for t in LIVE_TURNS).lower()
    reads = [(r["reply"], r["dropped"]) for r in read_jsonl(folder / "ledger.jsonl")]
    if len(promises) < 2 or any(p["quote"].lower().rstrip(".") not in said for p in promises):
        fail(f"the live reader's promises: {[(p['what'], p['quote']) for p in promises]}; its reads: {reads}")
    words = len(got["card"]["text"].split())
    if "Met Priya Halloran, 3:4" not in got["card"]["text"] or words >= 40:
        fail(f"the live card: {got['card']['text']!r}")
    stage = "the stage speaker minted too" if any("Brennan" in n for n in names) else "the stage speaker not minted"
    return (f"live ({model}, ${usd:.4f}): met {names} ({stage}); promises "
            f"{[(p['owner'], p['person'], p['what']) for p in promises]}; card {got['card']['text']!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--model", default=os.environ.get("FAMILIAR_LEDGER_MODEL") or "claude-opus-5-5")
    args = ap.parse_args()
    started = time.monotonic()
    with temp_home("familiar-w14people-") as home:
        (home / "serve").mkdir()
        one, two = leg_server(home / "serve")
        cli = leg_cli(home / "serve", one, two)
        (home / "rec").mkdir()
        rec = leg_recorded(home / "rec")
        live = "live leg skipped"
        if args.live:
            (home / "live").mkdir()
            live = leg_live(home / "live", args.model)
    passed(f"W14 People: a stranger's and a promise's card ({one['cards'][0]['text']!r}), the gap delaying a "
           f"held meeting to its own card ({one['cards'][1]['text']!r}) 15 s later, a known "
           f"person's meeting kept without a card, no card off the record and one once back; after a restart the "
           f"stranger carded by name ({two['wren']['person']['one_line']!r}) and the attendee's card with what they "
           f"said; the promise said at the stop kept; {cli}; {rec}; {live}; {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
