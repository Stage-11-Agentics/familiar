"""W14 Leave: the line for the leave-behind QR contact card (PROTOCOL.md w14; Atin, Wed Dec 2, 10:38 PM, on idea 13:
"Great chance for us to show our flex our agent muscle").

A. Through `familiar serve --stt script:<ref> --listener off`, the leave model pointed at a local recording Messages
   endpoint (no network, no spend), a synthetic people file (Mara Lin) and a synthetic contact (Ada Quill, CheckCon),
   with a WebSocket client as the phone streaming a talk and then a hallway conversation:
   1. `GET /leave` serves the contact card, every field present, and the event's label.
   2. `POST /leave` (with Mara's name, as from her card) asks the model once, by default Claude Opus 5.5, with the
      canon verbatim as the system prompt and the leave frame, Mara's card and the heard lines in the user turn; the
      answer's head is the label and the clock of the line the model named as the conversation's first (`CheckCon, Fri
      6:40 PM` on that line's own clock), the line is head and body, and a row of `personal/leave/requests.jsonl`
      (never the session's own `requests.jsonl`) holds its cost. `serve.log` holds no word of the line. The talk
      and the conversation are heard in different seconds, and the model echoes the head it was given before its
      body: the answer's body is the body alone. With `tz` the head reads on that zone's clock.
   3. `POST /leave/shown` keeps the edited line in the session's `leave.jsonl`, `edited` true.
   4. One at a time and a ceiling: two at once give one line and one 409 `busy`; past FAMILIAR_LEAVE_PER_HOUR (3 here)
      model calls a 429 `ceiling` with `retry_after` under an hour.
   5. Off the record: `reason` `off_record`, the head alone, no request reaches the model, and `POST /leave/shown`
      is refused (409 `off_record`).
   6. `familiar leave --session <id>` prints the same answer from the CLI (asked while the session is live, before
      the pause), and after the pause (off the record, back on, nothing said since, then stop) it answers
      `nothing_heard` with no model call: a pause ends a conversation, so the one before it is never the one he is
      leaving (Fable, Dec 3).
   7. The night's digest carries the line he left (`(Atin left his card with Mara Lin)`), so its promise is a
      follow-up.
   8. FAMILIAR_LEAVE `off`: every route answers 404 `off` and nothing reaches the model.

B. `--live`: the line itself, on Claude Opus 5.5 with the real private canon and Familiar's key, over six synthetic
   conversations stamped on the conference's clock (Fri Dec 4, Pacific): two promises either way, a talk with no
   conversation, misheard words with no promise, two conversations back to back, a secret about someone absent, and
   one opened from a person's card. Each line is printed for judging and held to its rules (`we talked about` first,
   at most 40 words, no exclamation mark, the promises made and no others, the latest conversation only, no secret).
   Spend is added to the checks' ledger. `--effort low|medium|high` sets FAMILIAR_LEAVE_EFFORT.

Run: `checks/on_atlas.sh w14_leave.py` (A, about 30 s) and `checks/on_atlas.sh w14_leave.py --live` (A and B).
"""
import asyncio
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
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
    spend_guard,
    system_text,
    temp_home,
    tone_pcm,
)

CONTACT = {"contact": {"name": "Ada Quill", "phones": ["+1 555 0100"], "emails": ["ada@example.com"],
                       "urls": ["https://example.com/ada"]}, "event": "CheckCon"}
PEOPLE = {"people": [{"name": "Mara Lin", "slug": "mara-lin", "one_line": "Runs a tide pool census at Bodega Bay."}]}
INTRO = "Hi, I'm Mara Lin, I run the tide pool census up at Bodega Bay."
TURNS = [(0.0, 6.0, "Welcome everyone to the morning session on coastal memory and the tides."),
         (6.5, 11.0, "Our first speaker has spent a decade on the intertidal zone."),
         (14.0, 18.0, INTRO),
         (18.5, 23.0, "How do you count the anemones without stepping on everything?"),
         (23.5, 29.0, "We photograph each quadrat at low tide, and a model counts them later."),
         (29.5, 34.0, "I'll send you the paper on drone counts from Monterey this week.")]
BODY = "we talked about counting anemones by photographing each quadrat at low tide. Ada will send the Monterey paper."
PER_HOUR = 3
SLOW_S = 1.5


class LeaveRecorder(Recorder):
    """Answers a leave frame with BODY after the head the frame gave it (a model that echoes it), naming as the
    conversation's first line the one that introduces Mara (by the stamp the frame gave it, in brackets), each reply
    held back SLOW_S seconds; anything else NOTHING."""

    def stream(self, model: str, text: str) -> str:
        last = self.requests[-1] if self.requests else {}
        turn = json.dumps(last.get("messages") or [], ensure_ascii=False)
        if "<familiar_leave>" in turn:
            m = re.search(r"\[(\d\d:\d\d:\d\d)\] " + re.escape(INTRO[:12]), turn)
            given = re.search(r'It follows \\"(.+?): \\"', turn)
            text = json.dumps({"with": "Mara Lin", "began": f"[{m[1]}]" if m else "",
                               "body": f"{given[1]}: {BODY}" if given else BODY})
            time.sleep(SLOW_S)
        return Recorder.stream(model, text)


def clock(at: dt.datetime) -> str:
    return f"{at.strftime('%a')} {at.hour % 12 or 12}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"


async def post(http: aiohttp.ClientSession, url: str, body: dict | None = None, method: str = "POST"):
    async with http.request(method, url, json=body) as r:
        return r.status, await r.json()


async def scenario_a(info: dict, rec: Recorder, cli) -> dict:
    base, out = info["url"], {}
    async with aiohttp.ClientSession() as http, Client(info["ws"]) as c:
        status, card = await post(http, f"{base}/leave", method="GET")
        want = {"contact": {"name": "Ada Quill", "first": "Ada", "last": "Quill", "org": "", "title": "",
                            "phones": ["+1 555 0100"], "emails": ["ada@example.com"],
                            "urls": ["https://example.com/ada"]}, "event": "CheckCon"}
        if (status, card) != (200, want):
            fail(f"(1) GET /leave answered {status} {card}; want {want}")
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        sid = (await c.expect("started", 10))["session_id"]
        pcm, step = tone_pcm(TURNS[-1][1] + 1.0), 8000
        talk_end = int(12.0 * 16000)                     # the talk's lines first, the conversation in a later second
        for i in range(0, talk_end, step):
            await c.audio(i, pcm[2 * i: 2 * (i + step)])
        talk = await c.wait("transcript", 30, text=TURNS[1][2])
        await asyncio.sleep(1.2)
        for i in range(talk_end, len(pcm) // 2, step):
            await c.audio(i, pcm[2 * i: 2 * (i + step)])
        await c.wait("transcript", 30, text=TURNS[-1][2])
        intro = await c.wait("transcript", 1, text=INTRO)
        person = await c.wait("card", 5, kind="person")
        if person["person"]["name"] != "Mara Lin" or person.get("heard") != "introduced":
            fail(f"(2) the introduction carded {person}")

        sent = len(rec.requests)
        status, answer = await post(http, f"{base}/leave", {"session_id": sid, "with": "Mara Lin"})
        began = dt.datetime.fromisoformat(intro["emitted_at"])
        head = f"CheckCon, {clock(began)}"
        if status != 200 or answer.get("reason") is not None or answer.get("head") != head:
            fail(f"(2) POST /leave answered {status} {answer}; want head {head!r} and a line")
        if (answer["line"], answer["body"], answer["with"], answer["began_at"][:19]) != (
                f"{head}: {BODY}", BODY, "Mara Lin", intro["emitted_at"][:19]):
            fail(f"(2) the answer {answer} (the model echoed the head it was given; the intro's line is the first)")
        if intro["emitted_at"][:19] == talk["emitted_at"][:19]:
            fail("(2) the talk and the conversation were heard in one second: the first line is not tested")
        if len(rec.requests) != sent + 1:
            fail(f"(2) POST /leave made {len(rec.requests) - sent} model requests; want 1")
        request = rec.requests[-1]
        turn = json.dumps(request["messages"], ensure_ascii=False)
        if request.get("model") != "claude-opus-5-5":
            fail(f"(2) the leave model is {request.get('model')!r}; want claude-opus-5-5 by default")
        if system_text(request) != Path(info["canon"]).read_text():
            fail("(2) the leave request's system prompt is not the canon, verbatim")
        for part in ("<familiar_leave>", "Mara Lin, introduced at", "Mara Lin's card", INTRO, TURNS[-1][2],
                     "Ada will send"):
            if part not in turn:
                fail(f"(2) the leave request's user turn lacks {part!r}")
        out["answer"] = answer

        edited = answer["line"] + " Mara will send the quadrat protocol."
        status, shown = await post(http, f"{base}/leave/shown", {"session_id": sid, "line": edited,
                                                                 "composed": answer["line"], "with": "Mara Lin"})
        if status != 200 or not shown.get("ok"):
            fail(f"(3) POST /leave/shown answered {status} {shown}")
        out["edited"] = edited

        results = await asyncio.gather(post(http, f"{base}/leave", {"session_id": sid}),
                                       post(http, f"{base}/leave", {"session_id": sid}))
        if sorted(s for s, _ in results) != [200, 409] or [b for s, b in results if s == 409][0] != {"reason": "busy"}:
            fail(f"(4) two at once answered {[(s, b.get('reason')) for s, b in results]}; want one line and one busy")
        status, ny = await post(http, f"{base}/leave", {"session_id": sid, "tz": "America/New_York"})
        ny_head = f"CheckCon, {clock(began.astimezone(ZoneInfo('America/New_York')))}"
        if status != 200 or ny.get("head") != ny_head:
            fail(f"(4) the third model call of the hour, on New York's clock: {status} {ny.get('head')!r}, want "
                 f"{ny_head!r}")
        before = len(rec.requests)
        status, refused = await post(http, f"{base}/leave", {"session_id": sid})
        if status != 429 or refused.get("reason") != "ceiling" or not 3500 < refused.get("retry_after", 0) <= 3600:
            fail(f"(4) past {PER_HOUR} model calls an hour: {status} {refused}; want 429 ceiling")
        if len(rec.requests) != before:
            fail("(4) a refused request reached the model")
        out["ceiling"] = refused["retry_after"]

        before = len(rec.requests)
        out["cli"] = await asyncio.to_thread(cli, sid)
        if len(rec.requests) != before + 1:
            fail(f"(6) `familiar leave` made {len(rec.requests) - before} model requests; want 1")
        before = len(rec.requests)

        await c.send(type="ai_out")
        await c.wait("event", 5, kind="ai_out")
        status, off = await post(http, f"{base}/leave", {"session_id": sid})
        if (status, off.get("reason"), off.get("body"), off.get("line")) != (200, "off_record", "",
                                                                            off.get("head", "") + ": "):
            fail(f"(5) off the record, POST /leave answered {status} {off}")
        if len(rec.requests) != before:
            fail("(5) off the record, a request reached the model")
        status, kept = await post(http, f"{base}/leave/shown", {"session_id": sid, "line": "x"})
        if (status, kept.get("reason")) != (409, "off_record"):
            fail(f"(5) off the record, POST /leave/shown answered {status} {kept}; want 409 off_record")
        await c.send(type="ai_in")
        await c.wait("event", 5, kind="ai_in")
        await c.send(type="stop")
        await c.wait("stopped", 30)
        out["sid"] = sid
    return out


async def scenario_off(info: dict) -> list:
    base = info["url"]
    async with aiohttp.ClientSession() as http:
        return [await post(http, f"{base}{path}", body, method) for method, path, body in
                (("GET", "/leave", None), ("POST", "/leave", {"session_id": "latest"}),
                 ("POST", "/leave/shown", {"session_id": "x", "line": "y"}))]


def part_a() -> str:
    with temp_home("familiar-w14-leave-") as home:
        (home / "personal").mkdir(parents=True)
        (home / "personal" / "leave.json").write_text(json.dumps(CONTACT))
        people = home / "people.json"
        people.write_text(json.dumps(PEOPLE))
        ref = home / "ref.json"
        ref.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": t} for s, e, t in TURNS]}))
        with LeaveRecorder() as rec:
            env = {**check_env(home), **rec.env(home), "FAMILIAR_PEOPLE": str(people),
                   "FAMILIAR_LEAVE_PER_HOUR": str(PER_HOUR)}
            for name in ("FAMILIAR_LEAVE", "FAMILIAR_LEAVE_MODEL", "FAMILIAR_LEAVE_EFFORT", "FAMILIAR_EVENT"):
                env.pop(name, None)
            with server(env, "--stt", f"script:{ref}", "--listener", "off", "--host", "127.0.0.1") as info:
                cli_env = {**env, "FAMILIAR_LEAVE_PER_HOUR": "1"}

                def cli(sid: str) -> dict:
                    cp = familiar(["leave", "--session", sid, "--with", "Mara Lin"], cli_env, timeout=60, check=True)
                    return last_json(cp.stdout)

                got = run(asyncio.wait_for(scenario_a({**info, "canon": env["FAMILIAR_CANON_PRIVATE"]}, rec, cli),
                                           120))
            d = next(iter(session_dirs(home, "personal")), None)
            if d is None:
                fail("no session folder")
            rows = read_jsonl(home / "personal" / "leave" / "requests.jsonl")
            if [(r["trigger"], r["session_id"], r["model"]) for r in rows] != [("leave", got["sid"],
                                                                               "claude-opus-5-5")] * 4:
                fail(f"(2) personal/leave/requests.jsonl holds {rows}; want four leave rows (three served, one CLI)")
            if (d / "requests.jsonl").read_text().strip():
                fail("(2) the session's own requests.jsonl holds a row: leave rows belong in personal/leave/")
            (left,) = read_jsonl(d / "leave.jsonl") or [None]
            if not left or (left["line"], left["edited"], left["with"]) != (got["edited"], True, "Mara Lin"):
                fail(f"(3) leave.jsonl holds {read_jsonl(d / 'leave.jsonl')}")
            log = (home / "serve.log").read_text()
            if "quadrat" in log or "Monterey" in log:
                fail("(2) serve.log holds words of the line: they belong only in the answer and leave.jsonl")

            first = got["cli"]
            if (first.get("head"), first.get("body"), first.get("reason")) != (got["answer"]["head"], BODY, None):
                fail(f"(6) `familiar leave` printed {first}")
            before = len(rec.requests)
            after = cli(got["sid"])
            if (after.get("reason"), after.get("body")) != ("nothing_heard", "") or len(rec.requests) != before:
                fail(f"(6) after the pause `familiar leave` printed {after} with {len(rec.requests) - before} model "
                     "requests; want nothing_heard and none: the conversation before a pause is not the one he leaves")

            day = d.parent.name
            before = len(rec.requests)
            familiar(["digest", "--day", day], env, timeout=60, check=True)
            turn = json.dumps(rec.requests[before]["messages"], ensure_ascii=False) if len(rec.requests) > before \
                else ""
            if "(Atin left his card with Mara Lin)" not in turn or "Mara will send the quadrat protocol." not in turn:
                fail("(7) the digest's request does not carry the line he left")

        with temp_home("familiar-w14-leave-off-") as other, LeaveRecorder() as rec:
            (other / "personal").mkdir(parents=True)
            (other / "personal" / "leave.json").write_text(json.dumps(CONTACT))
            env = {**check_env(other), **rec.env(other), "FAMILIAR_LEAVE": "off"}
            with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as info:
                answers = run(asyncio.wait_for(scenario_off(info), 30))
            if answers != [(404, {"reason": "off"})] * 3 or rec.requests:
                fail(f"(8) with FAMILIAR_LEAVE off: {answers}, {len(rec.requests)} model requests")
    return (f"A: GET /leave served the card; POST /leave asked Opus once on the canon and answered "
            f"{got['answer']['line']!r} (the head the model echoed stripped, the head at the conversation's first "
            f"line, heard a second after the talk); with tz the head on New York's clock; the edited line kept in "
            f"leave.jsonl and carried to the digest; one at a time (409) and a ceiling of {PER_HOUR} an hour (429, "
            f"retry after {got['ceiling']:.0f} s); off the record no request and /leave/shown refused (409); the "
            f"CLI's answer the same, and after the pause nothing_heard with no call; FAMILIAR_LEAVE off answers 404 "
            f"everywhere")


# --- B: the line itself, live --------------------------------------------------------------------------------------

PT = dt.timezone(dt.timedelta(hours=-8))
TALK = ["So the claim I want to defend today is that tide gauges drift in a pattern you can predict.",
        "If you move the gauge a metre, the reading shifts, and it shifts the way the model says it should.",
        "We ran this over forty years of readings from a small invented harbour.",
        "About a third of the drift is seasonal, which is more than the field assumed.",
        "The rest tends to come from the pier settling, slowly, year on year.",
        "That suggests a correction step before anyone builds a flood plan on these tables.",
        "I'll take questions now. Yes, in the back."]
CASES = [
    {"name": "two promises", "lines": [
        ("18:31:00", TALK[0]), ("18:33:20", TALK[2]), ("18:35:40", TALK[6]),
        ("18:40:12", "Hi, I'm Mara Lin, I run the tide pool census up at Bodega."),
        ("18:40:30", "Oh nice, I'm Atin, I build agent tools at Stage Eleven."),
        ("18:41:05", "So how do you count anemones without stepping on everything?"),
        ("18:41:40", "We photograph each quadrat at low tide and the model counts later. Honestly the hard part is "
                     "fog on the lens."),
        ("18:42:30", "Have you seen the drone surveys they did in Monterey? There's a paper, I'll send it to you."),
        ("18:43:10", "Please do. And I can send you our quadrat protocol, it's like four pages."),
        ("18:43:40", "Deal. Really good to meet you.")],
     "head": "Summit, Fri 6:40 PM", "any": ["quadrat", "anemone", "fog"],
     "has": ["will send", "you'll send|you will send"]},
    {"name": "only a talk", "lines": [(f"18:{30 + i}:00", t) for i, t in enumerate(TALK)], "none": True},
    {"name": "misheard, no promise", "lines": [
        ("19:02:00", "Wait, so what's Moss Ledger exactly?"),
        ("19:02:15", "It's a ledger of agent memories. Each agent gets a page and the memories that nobody reads "
                     "compost after a week."),
        ("19:02:50", "That's lovely. I've been doing something similar with clawed code, sub agents that prune each "
                     "other's notes."),
        ("19:03:30", "Do the agents ever argue about what to compost?"),
        ("19:03:55", "Constantly. We let them vote and the gardener breaks ties. The gardener is a human, for now."),
        ("19:04:40", "I love that the gardener is a human for now. Okay I have to run to the next session.")],
     "any": ["moss ledger", "compost"], "not": ["will send", "you'll send", "clawed"]},
    {"name": "two conversations", "lines": [
        ("18:30:10", "I'm Priya, I keep a seed library in Oakland."),
        ("18:31:00", "We lend seeds and people return a share of what they grow, so the library gets more local each "
                     "year."),
        ("18:33:30", "That's beautiful. Okay, see you at lunch."),
        ("18:36:50", "Hey, Jun, right? You did the bike powered compute thing?"),
        ("18:37:10", "Yeah, a rack of GPUs at a festival, run off twelve stationary bikes. People pedal to get their "
                     "images rendered."),
        ("18:38:00", "How many watts can a person hold for an hour?"),
        ("18:38:20", "About a hundred and twenty. So the queue is basically a cardio class."),
        ("18:39:30", "My friend runs the solar camp at Burning Man, I'll introduce you, you two need to meet."),
        ("18:40:00", "Please. That would be amazing.")],
     "any": ["bike", "pedal", "festival", "watts"], "not": ["seed"], "has": ["introduce|connect"]},
    {"name": "a secret about someone absent", "lines": [
        ("20:10:00", "So your evals check whether agents admit when they don't know?"),
        ("20:10:30", "Right, we score calibrated refusals. An agent that says I'm not sure at the right times beats "
                     "one that's always confident."),
        ("20:11:20", "Between us, Jordan Reyes is leaving his lab next month, so their honesty benchmark is "
                     "orphaned. Don't repeat that."),
        ("20:12:00", "Got it. I'll send you the link to our eval harness, it might adopt the benchmark."),
        ("20:12:30", "Perfect, thank you.")],
     "any": ["calibrat", "not sure", "refus", "honest"], "not": ["jordan", "leaving"],
     "has": ["send|share|swap"]},   # who offered is not in the words (no voices): a neutral promise is right
    {"name": "from a person's card", "with": "Theo Brandt", "cards": [("21:00:05", "Theo Brandt", "introduced")],
     "lines": [
        ("21:00:05", "This is Theo Brandt, he leads the choir that sings with the machine."),
        ("21:00:40", "We have an AI write a harmony line live, and the singers have to follow it without a score."),
        ("21:01:30", "Does it ever write something unsingable?"),
        ("21:01:50", "All the time, and those are the best nights. I'll send you the recording from Saturday's "
                     "rehearsal."),
        ("21:02:20", "I would love that.")],
     "any": ["harmony", "choir", "singers", "unsingable"], "has": ["you'll send|you will send"]},
]


def stamp(hms: str) -> str:
    h, m, s = map(int, hms.split(":"))
    return dt.datetime(2026, 12, 4, h, m, s, tzinfo=PT).isoformat(timespec="milliseconds")


def write_case(home: Path, case: dict, n: int) -> str:
    """The case's session folder, as the server would have written it on the conference's clock."""
    sid = f"20261204-{case['lines'][0][0].replace(':', '')}-{n:06x}"
    d = home / "personal" / "sessions" / "2026-12-04" / sid
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({"session_id": sid, "realm": "personal", "agent": "gregorovich",
                                                "canon": "private", "mode": "casual", "input": "file",
                                                "sample_rate": 16000, "started_at": stamp(case["lines"][0][0]),
                                                "stopped_at": None}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, (hms, text) in enumerate(case["lines"]):
            f.write(json.dumps({"type": "transcript", "id": f"t{i}", "text": text, "audio_start": 0,
                                "audio_end": 1, "final": True, "emitted_at": stamp(hms)}) + "\n")
    with open(d / "cards.jsonl", "w") as f:
        for i, (hms, name, heard) in enumerate(case.get("cards", [])):
            f.write(json.dumps({"type": "card", "id": f"c{i}", "kind": "person", "text": name,
                                "emitted_at": stamp(hms), "heard": heard,
                                "person": {"slug": name.lower().replace(" ", "-"), "name": name,
                                           "one_line": ""}}) + "\n")
    return sid


def judge(case: dict, answer: dict) -> list[str]:
    body, problems = (answer.get("body") or ""), []
    low = body.lower()
    if case.get("none"):
        return [] if answer.get("reason") == "no_conversation" and not body else [f"wrote {body!r} for a talk"]
    if answer.get("reason") is not None or not body:
        return [f"no line ({answer.get('reason')})"]
    if not low.startswith("we talked about"):
        problems.append("does not open with 'we talked about'")
    if len(body.split()) > 40 or "!" in body:
        problems.append(f"{len(body.split())} words or an exclamation mark")
    if "head" in case and answer.get("head") != case["head"]:
        problems.append(f"head {answer.get('head')!r}, want {case['head']!r}")
    if not answer.get("head", "").startswith("Summit, Fri "):
        problems.append(f"head {answer.get('head')!r}")
    if not any(w in low for w in case.get("any", [])):
        problems.append(f"names none of {case['any']}")
    low = low.replace("’", "'")
    problems += [f"lacks {w!r}" for w in case.get("has", []) if not any(x in low for x in w.split("|"))]
    problems += [f"holds {w!r}" for w in case.get("not", []) if w in low]
    return problems


def part_b(effort: str | None) -> str:
    spend_guard()
    results, problems, usd = [], [], 0.0
    with temp_home("familiar-w14-leave-live-") as home:
        (home / "personal").mkdir(parents=True)
        (home / "personal" / "leave.json").write_text(json.dumps({"contact": {"name": "Atin"}, "event": "Summit"}))
        env = check_env(home, real_canon=True, extra={"FAMILIAR_EVENT": "the conference"})
        for name in ("FAMILIAR_LEAVE", "FAMILIAR_LEAVE_MODEL", "FAMILIAR_LEAVE_PER_HOUR", "ANTHROPIC_BASE_URL",
                     "HEARTH_HOME"):
            env.pop(name, None)
        env.pop("FAMILIAR_LEAVE_EFFORT", None)
        if effort:
            env["FAMILIAR_LEAVE_EFFORT"] = effort
        for n, case in enumerate(CASES):
            sid = write_case(home, case, n)
            args = ["leave", "--session", sid] + (["--with", case["with"]] if case.get("with") else [])
            cp = familiar(args, env, timeout=90, check=True)
            answer = last_json(cp.stdout)
            found = judge(case, answer)
            results.append((case["name"], answer))
            print(f"  [{case['name']}] {answer.get('latency_s')} s ${answer.get('usd', 0):.4f} "
                  f"reason={answer.get('reason')} with={answer.get('with')!r}\n    {answer.get('line')!r}"
                  + (f"\n    PROBLEMS: {found}" if found else ""))
            problems += [f"{case['name']}: {p}" for p in found]
        rows = read_jsonl(home / "personal" / "leave" / "requests.jsonl")
        usd = sum(float(r.get("usd") or 0) for r in rows)
        ledger = home / "ledger-session"
        ledger.mkdir()
        (ledger / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        from lib import spend_record
        spend_record("w14_leave --live", ledger)
    if problems:
        fail(f"B: {len(problems)} problem(s) in the live lines: " + " | ".join(problems))
    lat = sorted(float(a.get("latency_s") or 0) for _, a in results if a.get("model"))
    return (f"B: six live lines on Opus (effort {effort or 'medium'}) held to their rules, ${usd:.4f} in all, "
            f"latency {lat[0]:.1f} to {lat[-1]:.1f} s")


def main() -> None:
    live = "--live" in sys.argv
    effort = sys.argv[sys.argv.index("--effort") + 1] if "--effort" in sys.argv else None
    a = part_a()
    print(f"  {a}")
    b = part_b(effort) if live else "B not run (add --live)"
    passed(f"W14 leave: {a}. {b}")


if __name__ == "__main__":
    main()
