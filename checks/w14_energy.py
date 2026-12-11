"""W14 the room's energy: a level and a word every few minutes of talk, and his more or less (Atin's idea 17).

Through `familiar serve --energy live`, its model pointed at a local recording Messages endpoint (no network, no model,
no spend), the listener off (so any card or request row would be the readings'), speech-to-text scripted on the
session's stored audio, and a WebSocket client as the phone. The clock is the stored audio: the client streams minutes
of room in seconds.

(a) A reading every FAMILIAR_ENERGY_EVERY seconds of talk, as an `energy` message (never a card, never in
    requests.jsonl): its request has no system prompt, low effort, no thinking, the claude-haiku-5-5 model and the
    window's words; `status.energy` is `on`.
(b) His answer: `energy_feedback` `more` with a ref is acknowledged by its event, a repeat of the ref gets the same
    event and records nothing, and the next reading shows his scale: the model's 6 shown as a 7.
(c) Off the record: no request and no reading while off; a reading whose model answers after he went off is kept
    held (`off_record`) and never shown.
(d) Switched off (`energy_switch`): no request while off, `status.energy` `off`; back on, readings resume.
(e) A crash and a restart: the producer resumes, the next reading's id is new and his scale still holds.
(f) The ceiling: once a session's readings cost FAMILIAR_ENERGY_MAX_USD_HOUR in an hour, no more requests.
(g) A backlog: 25 minutes of room sent at once (as after a dropout), the default settings: one reading, of the newest
    window, once the burst has settled; none of the older windows.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import Client, Recorder, check_env, fail, passed, read_jsonl, run, server, session_dirs, temp_home, tone_pcm

MODEL = "claude-haiku-5-5"
ASK = "You read the energy of a room"            # the reading's prompt opens with it
REPLY = json.dumps({"level": 6, "word": "lively"})
EVERY = 30.0
SLOW_S = 2.5
RATE = 16000
SETTLE_S = 2.0                                    # the server's ENERGY_SETTLE_S: a burst is read once it settles
STEPS = 4                                         # (f) steps of talk, each a reading's worth
STEP = RATE                                       # one second of audio per frame


class Room(Recorder):
    """The recording endpoint; while `slow` is set, an energy reading's answer is held back SLOW_S seconds."""

    slow = False

    def stream(self, model: str, text: str) -> str:
        if Room.slow:
            time.sleep(SLOW_S)
        return Recorder.stream(model, text)


def script(home: Path, seconds: int) -> Path:
    """A scripted room: four words every two seconds of stored audio (120 words a minute)."""
    ref = home / "room.json"
    ref.write_text(json.dumps({"turns": [{"start": t, "end": t + 2, "text": f"room line {t} said"}
                                         for t in range(0, seconds, 2)]}))
    return ref


def energy_env(home: Path, rec: Recorder, **extra: str) -> dict:
    return {**check_env(home), **rec.env(home), "FAMILIAR_ENERGY_MODEL": MODEL, "FAMILIAR_ENERGY_EVERY": str(EVERY),
            "FAMILIAR_ENERGY_WINDOW": str(EVERY), "FAMILIAR_ENERGY_MIN_WORDS": "5", "FAMILIAR_ENERGY_SHADOW": "off",
            **extra}


def readings(rec: Recorder) -> list[dict]:
    return [r for r in rec.requests if ASK in json.dumps(r.get("messages"))]


async def stream(c: Client, first: int, seconds: int, pcm: bytes) -> int:
    for _ in range(seconds):
        await c.audio(first, pcm[: 2 * STEP])
        first += STEP
    return first


async def heard_to(c: Client, end: float, timeout: float = 20) -> None:
    """Wait until the transcript has a line ending at or past `end` seconds of stored audio. (Scripted lines after an
    off-the-record stretch end a few seconds earlier than the script says: its clock counts the wall seconds off.)"""
    deadline = time.monotonic() + timeout
    while not any(m.get("type") == "transcript" and float(m.get("audio_end") or 0) >= end for m in c.seen):
        if time.monotonic() > deadline:
            fail(f"no transcript line ending at or past {end} s within {timeout:.0f} s")
        await asyncio.sleep(0.05)


async def main_session(ws: str, rec: Room, home: Path) -> str:
    pcm = tone_pcm(1.0)
    async with Client(ws) as c:
        c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE)
        sid = (await c.wait("started", 10))["session_id"]
        status = await c.wait("status", 10)
        if status.get("energy") != "on":
            fail(f"(a) status.energy is {status.get('energy')!r}, not 'on'")

        # (a) the first reading, at 30 s of talk
        n = await stream(c, 0, 31, pcm)
        first = await c.wait("energy", 20)
        if (first["id"], first["level"], first["word"], first["by"], first["offset"]) != ("en1", 6, "lively", MODEL,
                                                                                         0.0):
            fail(f"(a) the first reading is {first}")
        if first["audio_end"] != EVERY:
            fail(f"(a) the first reading ends at {first['audio_end']} s of talk, not {EVERY}")
        body = readings(rec)
        if len(body) != 1 or len(rec.requests) != 1:
            fail(f"(a) {len(rec.requests)} requests reached the endpoint after one reading ({len(body)} readings)")
        req = body[0]
        if req.get("system") or req.get("model") != MODEL or req.get("thinking") != {"type": "disabled"} \
                or (req.get("output_config") or {}).get("effort") != "low":
            fail(f"(a) the reading's request is not the sensor's: model {req.get('model')}, system "
                 f"{bool(req.get('system'))}, thinking {req.get('thinking')}, output_config {req.get('output_config')}")
        if "room line 28 said" not in json.dumps(req["messages"]) or "words a minute" not in json.dumps(req):
            fail("(a) the reading's request lacks the window's words or its signals")

        # (b) his answer, sent twice with one ref; the next reading shows his scale
        await c.send(type="energy_feedback", id="en1", feedback="more", ref="w14-more-1")
        ack = await c.wait("event", 10, kind="energy_feedback", ref="w14-more-1")
        mark = len(c.seen)
        await c.send(type="energy_feedback", id="en1", feedback="more", ref="w14-more-1")
        again = await c.wait("event", 10, since=mark, kind="energy_feedback")
        if again != ack:
            fail(f"(b) a repeated ref was answered {again}, not its recorded event {ack}")
        n = await stream(c, n, 30, pcm)
        second = await c.wait("energy", 20, id="en2")
        if (second["level"], second["raw_level"], second["offset"]) != (7, 6.0, 1.0):
            fail(f"(b) after 'more' on a 6, the next 6 shows {second['level']} (offset {second['offset']}), not 7")

        # (c) off the record: a reading under way when he goes off is held; nothing is asked while off
        Room.slow = True
        n = await stream(c, n, 30, pcm)
        await heard_to(c, 90.0)
        deadline = time.monotonic() + 10
        while len(readings(rec)) < 3 and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if len(readings(rec)) != 3:
            fail(f"(c) the third reading's request never left ({len(readings(rec))} readings)")
        await c.send(type="ai_out")
        await c.wait("event", 10, kind="ai_out")
        asked = len(rec.requests)
        await asyncio.sleep(SLOW_S + 1.5)
        Room.slow = False
        await asyncio.sleep(1.0)                         # the phone sends nothing while off
        if len(rec.requests) != asked:
            fail(f"(c) {len(rec.requests) - asked} request(s) reached the endpoint off the record")
        if c.find("energy", 0, id="en3"):
            fail("(c) a reading that came back off the record was shown")
        await c.send(type="ai_in")
        await c.wait("event", 10, kind="ai_in")

        # (d) switched off: nothing asked; back on, a reading
        await c.send(type="energy_switch", on=False)
        await c.wait("event", 10, kind="energy_switch", on=False)
        st = await c.wait("status", 10, energy="off")
        asked = len(rec.requests)
        n = await stream(c, n, 70, pcm)
        await asyncio.sleep(1.5)
        if len(rec.requests) != asked:
            fail(f"(d) {len(rec.requests) - asked} request(s) while energy was switched off")
        await heard_to(c, 155.0)                         # every line said while off is heard before it goes on
        await c.send(type="energy_switch", on=True)
        await c.wait("event", 10, kind="energy_switch", on=True)
        n = await stream(c, n, 20, pcm)                  # one reading, of the newest window (near 181 s) once settled
        back = await c.wait("energy", 20, id="en4")
        if back["level"] != 7:
            fail(f"(d) back on, the reading shows {back['level']}, not 7 (his scale)")
        if st.get("energy") != "off":
            fail(f"(d) status.energy read {st.get('energy')!r} while switched off")
        if any(m.get("type") == "card" for m in c.seen):
            fail("a card reached the phone from a session whose listener is off and whose energy is on")
        return sid


async def resumed(ws: str, sid: str, rec: Room) -> None:
    pcm = tone_pcm(1.0)
    async with Client(ws) as c:
        c.follow()
        await c.send(type="resume", session_id=sid)
        r = await c.wait("resumed", 15)
        status = await c.wait("status", 10)
        if status.get("energy") != "on":
            fail(f"(e) after a restart status.energy is {status.get('energy')!r}")
        await stream(c, int(r["next_sample"]), 32, pcm)   # to 213 s: one reading (the window to near 213 s)
        got = await c.wait("energy", 20, id="en5")
        if (got["level"], got["offset"]) != (7, 1.0):
            fail(f"(e) after a restart the reading is {got} (want en5, level 7, offset 1.0)")
        await c.send(type="stop")
        await c.wait("stopped", 30)


async def ceiling(ws: str) -> None:
    pcm = tone_pcm(1.0)
    async with Client(ws) as c:
        c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE)
        await c.wait("started", 10)
        n = 0
        for _ in range(STEPS):                           # four readings' worth of talk, a step at a time
            n = await stream(c, n, 31, pcm)
            await heard_to(c, n / RATE - 2)
            await asyncio.sleep(SETTLE_S + 0.5)          # a step sent at once settles, then is read
        await c.send(type="stop")
        await c.wait("stopped", 30)


async def backlog(ws: str) -> None:
    """(g) 25 minutes of room sent at once, as after a dropout; the default settings."""
    pcm = tone_pcm(1.0)
    async with Client(ws) as c:
        c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE)
        await c.wait("started", 10)
        await stream(c, 0, 1500, pcm)
        await heard_to(c, 1498.0, timeout=60)
        await c.wait("energy", 20)
        await asyncio.sleep(1.0)
        await c.send(type="stop")
        await c.wait("stopped", 30)


def main() -> None:
    t0 = time.monotonic()
    with temp_home("familiar-w14-energy-") as home, Room({ASK: REPLY}) as rec:
        ref = script(home, 900)
        env = energy_env(home, rec)
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--energy", "live") as info:
            sid = run(main_session(info["ws"], rec, home))
            info["proc"].kill()                          # (e) a crash: the session stays open on disk
            info["proc"].wait(10)
        (d,) = session_dirs(home, "personal")
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--energy", "live") as info:
            run(resumed(info["ws"], sid, rec))
        rows = read_jsonl(d / "energy.jsonl")
        held = [r for r in rows if r.get("held")]
        if [r["id"] for r in rows] != ["en1", "en2", "en3", "en4", "en5"]:
            fail(f"energy.jsonl ids {[r['id'] for r in rows]}")
        if [r["held"] for r in held] != ["off_record"] or held[0]["id"] != "en3" or held[0]["shown"]:
            fail(f"(c) the reading answered off the record is not kept held: {held}")
        if read_jsonl(d / "requests.jsonl"):
            fail("a reading's call is a row of requests.jsonl")
        if read_jsonl(d / "cards.jsonl"):
            fail("cards.jsonl holds a card")
        meta = json.loads((d / "session.json").read_text())
        if (meta.get("energy_spend") or {}).get("readings") != 5 or meta.get("energy") is not True:
            fail(f"(e) session.json energy_spend {meta.get('energy_spend')} energy {meta.get('energy')}")
        scale = read_jsonl(home / "personal" / "energy" / "scale.jsonl")
        if len(scale) != 1 or (scale[0]["feedback"], scale[0]["raw"], scale[0]["shown"]) != ("more", 6.0, 6):
            fail(f"(b) the scale holds {scale}")
        ends = [r["audio_end"] for r in rows if r.get("shown")]
        if any(b - a < EVERY for a, b in zip(ends, ends[1:], strict=False)):
            fail(f"(a) readings closer than {EVERY} s of talk: {ends}")
        total = len(rec.requests)

    with temp_home("familiar-w14-ceiling-") as home, Room({ASK: REPLY}) as rec:
        ref = script(home, 400)
        cap = 0.00002                                    # the recorder's usage costs about $0.0000145 a reading
        env = energy_env(home, rec, FAMILIAR_ENERGY_MAX_USD_HOUR=str(cap))
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--energy", "live") as info:
            run(ceiling(info["ws"]))
        (d,) = session_dirs(home, "personal")
        rows = read_jsonl(d / "energy.jsonl")
        spent = [float(r["usd"]) for r in rows]
        if not rows or sum(spent[:-1]) >= cap or sum(spent) < cap or len(rec.requests) != len(rows):
            fail(f"(f) the ceiling of ${cap} an hour did not stop the readings: {len(rows)} readings costing {spent}, "
                 f"{len(rec.requests)} requests")
        if len(rows) >= STEPS:
            fail(f"(f) {len(rows)} readings of {STEPS} steps under a ceiling meant to stop them after 2")
        capped = len(rows)

    with temp_home("familiar-w14-backlog-") as home, Room({ASK: REPLY}) as rec:
        ref = script(home, 1500)
        env = {**check_env(home), **rec.env(home), "FAMILIAR_ENERGY_MODEL": MODEL, "FAMILIAR_ENERGY_SHADOW": "off"}
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--energy", "live") as info:
            run(backlog(info["ws"]))
        (d,) = session_dirs(home, "personal")
        ends = [r["audio_end"] for r in read_jsonl(d / "energy.jsonl")]
        if ends != [1500.0] or len(readings(rec)) != 1:
            fail(f"(g) 25 minutes sent at once were read {len(readings(rec))} time(s), at {ends} s; want once, at "
                 f"1500 s (the newest window)")
    passed(f"W14 energy: readings every {EVERY:.0f} s of talk, never a card; his 'more' moved a 6 to a 7 and held "
           f"across a crash; nothing asked off the record or switched off, a late answer held off_record; "
           f"the ceiling stopped readings after {capped}; 25 minutes sent at once read once, the newest window; "
           f"{total} recorded requests, no spend; {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    main()
