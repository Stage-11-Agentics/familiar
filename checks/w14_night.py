"""W14 Night: the Undertow at dinner and the Morning Star for the next morning, on the server's night clock.

Through `familiar serve` (no speech-to-text, no listener) on a simulated clock (FAMILIAR_CLOCK), pointed at a local
recording Messages endpoint (no network, no model, no spend), with a WebSocket client as the phone and a personal
session of today seeded with what was heard:

(a) the clock writes nothing before FAMILIAR_UNDERTOW_AT (18:00), nor while he is off the record across it; once he
    is back, one request on Phosphor's canon carrying the day's words, personal/undertow/<today>.json, and the live
    session gets one `undertow` card (under 40 words, with its idea and word), in its cards.jsonl;
(b) off the record nothing shows: an Undertow written by hand meanwhile (`familiar night undertow --again`) waits and
    shows once he is back on the record; a card counts as shown only once the phone reports it `rendered`: one the
    phone never drew comes again, the same id, at its resume; neither shows twice once drawn, and `familiar night
    status` names the card;
(c) a second server at 03:59 the next morning (FAMILIAR_MORNING_STAR_AT 03:59) writes the Morning Star from the day
    before (who was carded, the people and the day's schedule in its request) into
    personal/morning-star/<tomorrow>.json in W14 Day's shape;
(d) a session begun before 04:00 and left on the record (the socket never drops, so no resume) is not its morning
    at 04:00; its first line heard from 04:00 is, and it gets the Morning Star once, a grace after that line: carried
    by a Threshold card (`day.morning_star`) or, with none, as a `morning_star` card. (A resume from 04:00 as the
    morning is proven in tests/test_night.py and by this check before the line rule.)
"""
import asyncio
import datetime as dt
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
    system_text,
    temp_home,
    tone_pcm,
)

PHRASE = "everyone keeps saying legibility when they mean trust"
UNDERTOW = json.dumps({"idea": "Trust between agents, circled all day and never named.", "word": "legibility",
                       "text": "Today's undertow: trust between agents, circled and never named. The word the room "
                               "keeps reaching for: legibility."})
STAR = json.dumps({"door": "Briar's vagus paper is still unsent.", "talk": "Oriel at 2:10 PM on Stage 1 answers it.",
                   "person": "Mara Checkfield builds trust protocols; nobody introduced you.",
                   "text": "Send Briar the vagus paper. Oriel at 2:10 PM, Stage 1, answers your question. Find Mara "
                           "Checkfield."})
REPLIES = {"<familiar_undertow>": UNDERTOW, "<familiar_morning_star>": STAR}
WAKING = "Good morning, what is on today?"                 # the morning's first line, heard from 04:00 (script STT)
GRACE = 120          # familiar.night.GRACE
TICK_SLACK = 12      # a tick (5 s) and a write, with room


def seed(home: Path, day: str) -> None:
    """A finished personal session of `day` with about 1,700 words heard and one person carded."""
    base = dt.datetime.fromisoformat(f"{day}T09:00:00").astimezone()
    d = home / "personal" / "sessions" / day / "seed-morning"
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({
        "session_id": "seed-morning", "realm": "personal", "agent": "gregorovich", "canon": "private",
        "input": "file", "sample_rate": 16000, "started_at": base.isoformat(),
        "stopped_at": (base + dt.timedelta(hours=1)).isoformat()}))
    with open(d / "transcript.jsonl", "w") as f:
        for i in range(85):
            text = f"line {i}: {PHRASE}, and we should talk about the vagus paper with Briar later today"
            f.write(json.dumps({"type": "transcript", "id": f"t{i}", "text": text, "audio_start": i * 5.0,
                                "audio_end": i * 5.0 + 4.0, "final": True,
                                "emitted_at": (base + dt.timedelta(seconds=i * 30)).isoformat()}) + "\n")
    (d / "cards.jsonl").write_text(json.dumps({
        "type": "card", "id": "c1", "kind": "person", "heard": "introduced", "text": "Briar Checkpoint",
        "emitted_at": base.isoformat(), "person": {"slug": "briar-checkpoint", "name": "Briar Checkpoint"}}) + "\n")
    for name in ("events.jsonl", "requests.jsonl"):
        (d / name).write_text("")


def people_file(home: Path, tomorrow: str) -> Path:
    p = home / "people.json"
    p.write_text(json.dumps({"people": [
        {"name": "Oriel Checkwright", "one_line": "Writes about lighthouses.",
         "talks": [{"date": tomorrow, "start": "14:10", "end": "14:40", "stage": "Stage 1",
                    "title": "Simulators all the way down"}]},
        {"name": "Briar Checkpoint", "one_line": "Studies the vagus nerve."},
        {"name": "Mara Checkfield", "kind": "attendee", "site_profile": {"line": "Builds trust protocols"}},
    ]}))
    return p


def phosphor_canon(home: Path) -> Path:
    p = home / "phosphor-canon.md"
    p.write_text(SYNTHETIC_CANON.read_text() + "\nPHOSPHOR-CHECK-MARKER\n")
    return p


def at(day: str, hm: str) -> str:
    return dt.datetime.fromisoformat(f"{day}T{hm}").astimezone().isoformat()


def night_requests(rec: Recorder, marker: str) -> list[dict]:
    return [r for r in rec.requests if marker in json.dumps(r.get("messages"), ensure_ascii=False)]


def user_text(request: dict) -> str:
    return json.dumps(request["messages"][-1], ensure_ascii=False)


def cards_of(home: Path, kind: str) -> list[dict]:
    out = []
    for f in sorted((home / "personal" / "sessions").glob("*/*/cards.jsonl")):
        out += [c for c in read_jsonl(f) if c.get("kind") == kind]
    return out


async def open_session(url: str) -> Client:
    c = Client(url)
    await c.__aenter__()
    await c.send(type="start", realm="personal", agent="gregorovich", input="check", sample_rate=16000, mode="talk")
    await c.expect("started")
    await c.audio(0, tone_pcm(1.0))
    return c


def familiar_status(env: dict) -> dict:
    return last_json(familiar(["night", "status"], env, timeout=60, check=True).stdout)


async def dinner(home: Path, env: dict, rec: Recorder, today: str) -> None:
    t0 = time.monotonic()
    with server(env, "--stt", "off", "--listener", "off") as info:
        c = await open_session(info["ws"])
        try:
            await c.drain(max(0.0, 6 - (time.monotonic() - t0)))      # the clock reads 17:59:51 or so
            # (a') off the record across 18:00: nothing is asked for until he is back (SPEC: no request while out)
            mark = len(c.seen)
            await c.send(type="ai_out")
            await c.wait("event", 5, since=mark, kind="ai_out")
            await c.drain(max(0.0, 25 - (time.monotonic() - t0)))     # 18:00:10: due, and two ticks past
            if night_requests(rec, "<familiar_undertow>"):
                fail("the Undertow was asked for while he was off the record")
            await c.send(type="ai_in")
            card = await c.wait("card", 15 + TICK_SLACK + 10, kind="undertow")
            reqs = night_requests(rec, "<familiar_undertow>")
            if len(reqs) != 1:
                fail(f"{len(reqs)} Undertow requests, one wanted")
            if "PHOSPHOR-CHECK-MARKER" not in system_text(reqs[0]):
                fail("the Undertow's system prompt is not Phosphor's canon")
            if PHRASE not in user_text(reqs[0]):
                fail("the Undertow's request does not carry what was heard today")
            if len(card["text"].split()) >= 40 or card.get("undertow", {}).get("word") != "legibility":
                fail(f"the Undertow card is not what was written: {card}")
            written = json.loads((home / "personal" / "undertow" / f"{today}.json").read_text())
            if written["written_at"] != card["undertow"]["written_at"]:
                fail("the Undertow card is not the file's")
            if [x["id"] for x in cards_of(home, "undertow")] != [card["id"]]:
                fail("the Undertow card is not once in the session's cards.jsonl")
            await c.send(type="rendered", id=card["id"])               # the phone draws it, as the app does

            # (b) off the record, a hand-written Undertow waits; back on, it shows once.
            mark = len(c.seen)
            await c.send(type="ai_out")
            await c.wait("event", 5, since=mark, kind="ai_out")
            cp = familiar(["night", "undertow", "--again"], env, timeout=60)
            if cp.returncode != 0:
                fail(f"`familiar night undertow --again` exited {cp.returncode}: {cp.stderr[-600:]}")
            second = last_json(cp.stdout)
            await c.drain(15)
            if c.find("card", mark, kind="undertow"):
                fail("an Undertow showed off the record")
            mark = len(c.seen)
            await c.send(type="ai_in")
            again = await c.wait("card", 10 + TICK_SLACK, since=mark, kind="undertow")
            if again["undertow"]["written_at"] != second["written_at"]:
                fail("the Undertow shown after ai_in is not the one written by hand")
            # (b') sent is not shown: the phone never drew it (its link died unseen), so its resume gets it again
            await c.drain(2)
            if familiar_status(env)[f"undertow:{today}"]["shown"]:
                fail("an Undertow the phone never drew counts as shown")
            sid = c.find("started")["session_id"]
            await c.__aexit__()
            c = Client(c.url)
            await c.__aenter__()
            await c.send(type="resume", session_id=sid)
            await c.expect("resumed")
            resent = await c.wait("card", 10 + TICK_SLACK, kind="undertow")
            if resent["id"] != again["id"]:
                fail(f"the Undertow sent again at the resume has another id: {resent['id']} != {again['id']}")
            await c.send(type="rendered", id=resent["id"])
            await c.drain(15)
            if [m["id"] for m in c.seen if m.get("type") == "card" and m.get("kind") == "undertow"] != [again["id"]]:
                fail("the Undertow came more than once after the resume")
            if len(cards_of(home, "undertow")) != 2 or len(night_requests(rec, "<familiar_undertow>")) != 2:
                fail(f"an Undertow showed or was asked for more than once: {len(cards_of(home, 'undertow'))} cards")
            status = familiar_status(env)
            if status[f"undertow:{today}"]["shown"] != [again["id"]] or status["undertow_at"] != "18:00":
                fail(f"`familiar night status` does not name the card: {status.get(f'undertow:{today}')}")
        finally:
            await c.__aexit__()


def is_star(m: dict) -> bool:
    return m.get("type") == "card" and (m.get("kind") == "morning_star"
                                        or bool((m.get("day") or {}).get("morning_star")))


async def morning(home: Path, env: dict, rec: Recorder, today: str, tomorrow: str) -> None:
    t0 = time.monotonic()
    ref = home / "morning-ref.json"                            # 1 s of audio at the Start, the line at 1.2-2.5 s
    ref.write_text(json.dumps({"turns": [{"start": 1.2, "end": 2.5, "text": WAKING}]}))
    with server(env, "--stt", f"script:{ref}", "--listener", "off") as info:
        path = home / "personal" / "morning-star" / f"{tomorrow}.json"
        deadline = time.monotonic() + 15 + TICK_SLACK + 10
        while not path.exists():
            if time.monotonic() > deadline:
                fail(f"no Morning Star at {path} by 03:59 and a tick")
            await asyncio.sleep(0.5)
        star = json.loads(path.read_text())
        if star.get("for") != tomorrow or star.get("from") != today or len(star["text"].split()) >= 40:
            fail(f"the Morning Star is not in W14 Day's shape: {star}")
        if [v["kind"] for v in star["vectors"]] != ["door", "talk", "person"]:
            fail(f"the Morning Star's vectors: {star['vectors']}")
        reqs = night_requests(rec, "<familiar_morning_star>")
        if len(reqs) != 1:
            fail(f"{len(reqs)} Morning Star requests, one wanted")
        turn = user_text(reqs[0])
        for want in (PHRASE, "Briar Checkpoint (introduced)", "2:10 PM–2:40 PM · Stage 1 · Oriel Checkwright",
                     "Builds trust protocols"):
            if want not in turn:
                fail(f"the Morning Star's request lacks {want!r}")
        if "PHOSPHOR-CHECK-MARKER" not in system_text(reqs[0]):
            fail("the Morning Star's system prompt is not Phosphor's canon")

        # (d) a session open on the record since before 04:00, never dropped: its first line from 04:00 is its morning
        c = await open_session(info["ws"])
        try:
            await c.drain(max(0.0, 25 - (time.monotonic() - t0)))     # the clock reads 04:00:05 or so
            if [m for m in c.seen if is_star(m)]:
                fail("the Morning Star showed before 04:00, or at 04:00 with nothing heard")
            mark = len(c.seen)
            await c.audio(16000, tone_pcm(2.0))                    # he speaks: the script's line is heard
            await c.wait("transcript", 10, since=mark, text=WAKING)
            heard = time.monotonic()
            got = None
            while got is None and time.monotonic() < heard + GRACE + TICK_SLACK + 5:
                await c.drain(1)
                got = next((m for m in c.seen if is_star(m)), None)
            if got is None:
                fail(f"the Morning Star never showed after his first line from 04:00 (grace {GRACE} s)")
            if time.monotonic() - heard < GRACE - 8:
                fail(f"the Morning Star showed {time.monotonic() - heard:.0f} s after his first line, before the grace")
            if got.get("kind") == "morning_star" and got["morning_star"]["written_at"] != star["written_at"]:
                fail("the Morning Star card is not the file's")
            await c.send(type="rendered", id=got["id"])
            await c.drain(10)
            if len([m for m in c.seen if is_star(m)]) != 1:
                fail(f"the Morning Star showed {len([m for m in c.seen if is_star(m)])} times")
            if got.get("kind") == "morning_star" and familiar_status(env)[f"morning_star:{tomorrow}"]["shown"] != [
                    got["id"]]:
                fail("`familiar night status` does not name the Morning Star the phone drew")
        finally:
            await c.__aexit__()
    return got.get("kind")


def main() -> None:
    now = dt.datetime.now().astimezone()
    today = now.date().isoformat()
    tomorrow = (now.date() + dt.timedelta(days=1)).isoformat()
    with temp_home("familiar-w14-night-") as home, Recorder(REPLIES) as rec:
        seed(home, today)
        base = {**rec.env(home), "FAMILIAR_CANON_PHOSPHOR": str(phosphor_canon(home)),
                "FAMILIAR_UNDERTOW_AT": "18:00", "FAMILIAR_MORNING_STAR_AT": "03:59",
                "FAMILIAR_NIGHT_MODEL": "claude-check-recorder"}
        env = check_env(home, extra={**base, "FAMILIAR_CLOCK": at(today, "17:59:45")})
        run(dinner(home, env, rec, today))
        env = check_env(home, extra={**base, "FAMILIAR_CLOCK": at(tomorrow, "03:59:40"),
                                     "FAMILIAR_PEOPLE": str(people_file(home, tomorrow))})
        how = run(morning(home, env, rec, today, tomorrow))
    passed(f"the Undertow at 18:00 once, not asked for while off the record, held off the record and written by "
           f"hand, sent again at a resume until the phone drew it; the Morning Star from the day before, shown once "
           f"a grace after the first line from 04:00 in a session on the record all night "
           f"({'Threshold' if how != 'morning_star' else 'own card'})")


if __name__ == "__main__":
    main()
