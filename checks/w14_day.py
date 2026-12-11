"""W14 Day: his day's schedule and the Threshold card, end to end through `familiar serve` (PROTOCOL.md, "His day").

Part A, no model and no spend: `familiar serve --stt script:<ref> --listener fake`, a programme and a people file
of the conference's shape, the server's clock simulated (FAMILIAR_CLOCK), a WebSocket client as the phone.
  (a) `familiar myday pick` sets his day from the command line (the Captain's path) and `myday programme --json`
      lists it starred;
  (b) Fri 2:40 PM: a new personal session's first message after `started` and `status` is a `day` card, the
      Threshold, naming check-in, his two talks and dinner in order, under 40 words;
  (c) said "My day: vesper instead." (a final transcript line) picks vesper and answers with a `day` card; the
      room's "So my day, honestly, was a mess." shows nothing;
  (d) typed "my day: skip Calla" drops Calla: the `say` event is `to` `app`, a `day` card says so, and no listener
      request carries it; typed "My day?" is answered with what is left of today;
  (e) a second Start in the same part of the day has no Threshold; nor does a company session;
  (f) Sat 9 AM (a new clock): the morning's Threshold carries the Morning Star waiting for that day;
  (g) FAMILIAR_THRESHOLD=off: no Threshold; the Menu's `myday` message reads and changes his day with no session;
  (k) a session left open overnight (its own home, FAMILIAR_THRESHOLD_GAP=1): a Start at 3:59:40 AM is Friday
      evening's ("Early Saturday"); a resume before 4 AM shows nothing; the first resume after 4 AM opens Saturday
      morning's Threshold; the next resume none;
  (l) beside it, a session on the record all night on one connection (scripted speech): a line heard before 4 AM shows
      nothing; the first line after 4 AM opens Saturday morning's Threshold; the next line none.
Part B, the model (a few cents, unless `--no-model`): `--listener live` on the composer's model, a synthetic canon.
  (h) said "My day, I'm going to the Inka talk instead." picks Inka and drops the talk it overlaps;
  (i) typed "my day: skip the 3:10 PM" drops the 3:10 PM pick; typed "my day: coffee with Juno at 4" adds his own item;
  (j) said "So, my day, honestly, was a mess." changes nothing and shows nothing; each read is a `day` request row.
"""
import asyncio
import contextlib
import datetime as dt
import faulthandler
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    Client,
    check_env,
    fail,
    familiar,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    temp_home,
    tone_pcm,
)

RATE = 16000


WHERE = ["the start"]                    # the step under way, for a hang's FAIL line
LIVE: dict[str, list] = {"procs": [], "homes": []}   # what a hang must stop and remove itself
PART_S = 300                            # each part's hard deadline (a run takes about a minute a part)


def step(msg: str) -> None:
    print(f"  ok {msg}", flush=True)
    WHERE[0] = f"after {msg[:60]!r}"


def hung(signum: int, frame: object) -> None:
    """A part past its deadline: every thread's stack, a FAIL line, its servers stopped and its homes removed, then
    out at once (an unwinding that waits on the same socket could hang as well; the Captain stopped one such run on
    Dec 3 at 12:24 AM after 38 minutes)."""
    print(f"FAIL: W14 Day hung {PART_S} s into a part, {WHERE[0]}; stacks follow", flush=True)
    faulthandler.dump_traceback(file=sys.stdout, all_threads=True)
    sys.stdout.flush()
    for proc in LIVE["procs"]:
        with contextlib.suppress(Exception):
            proc.terminate()
            proc.wait(10)
        with contextlib.suppress(Exception):
            proc.kill()
    for home in LIVE["homes"]:
        shutil.rmtree(home, ignore_errors=True)
    os._exit(1)


def deadline(where: str) -> None:
    WHERE[0] = where
    signal.alarm(PART_S)


@contextlib.contextmanager
def served(env: dict, *args: str):
    """`lib.server`, with its process known to `hung`."""
    with server(env, *args) as srv:
        LIVE["procs"].append(srv["proc"])
        try:
            yield srv
        finally:
            LIVE["procs"].remove(srv["proc"])


@contextlib.contextmanager
def home_for(prefix: str):
    with temp_home(prefix) as home:
        LIVE["homes"].append(home)
        try:
            yield home
        finally:
            LIVE["homes"].remove(home)


@contextlib.asynccontextmanager
async def phone(url: str):
    """A client read in the background (`Client.follow`): one long receive, never a run of short timed ones."""
    async with Client(url) as c:
        reader = c.follow()
        try:
            yield c
        finally:
            with contextlib.suppress(Exception):          # (w14 talks) it draws the cards it got, as the app does:
                for m in [m for m in c.seen if m.get("type") == "card" and m.get("id")]:   # a card held for the
                    await c.send(type="rendered", id=m["id"])                              # phone is not sent again
            reader.cancel()
            with contextlib.suppress(BaseException):
                await reader


def s(id_, day, start, end, kind, title, stage="Stage 1", slugs=()):
    return {"id": id_, "date": f"2026-12-0{day}", "start": start, "end": end, "kind": kind, "title": title,
            "stage": stage, "slugs": list(slugs), "hosts": [], "url": f"https://tickets.example.org/schedule/{id_}"}


SCHEDULE = {"sessions": [
    s(101, 4, "14:55", "16:25", "checkin", "Check-in", "Main hall"),
    s(112, 4, "17:10", "17:40", "talk", "Lanterns at Low Tide", slugs=["teodor-kask"]),
    s(113, 4, "17:40", "18:10", "talk", "Anouk Pemberton", slugs=["anouk-pemberton"]),
    s(114, 4, "17:40", "18:10", "talk", "vesper", "Stage 2", slugs=["vesper"]),
    s(115, 4, "18:10", "18:40", "talk", "Calla Ruskin", slugs=["calla-ruskin"]),
    s(106, 4, "18:40", "19:40", "meal", "Dinner", "Main hall"),
    s(109, 5, "09:40", "10:10", "checkin", "Check-in", "Main hall"),
    s(144, 5, "11:10", "11:40", "talk", "Maelle Ostby", slugs=["maelle-ostby"]),
    s(163, 5, "11:10", "11:40", "talk", "Notes from the Kelp Line", "Stage 2", slugs=["inka-solvang"]),
    s(124, 5, "13:10", "14:10", "meal", "Lunch", "Main hall"),
    s(167, 5, "14:40", "15:10", "talk", "Greta Vollan", slugs=["greta-vollan"]),
    s(155, 5, "15:10", "15:40", "talk", "Rope Bridges, a hopeful plan", slugs=["bettany-lyle"]),
    s(141, 5, "15:10", "15:40", "talk", "Osk Varnell", "Stage 2", slugs=["osk-varnell"]),
    s(122, 5, "18:10", "19:10", "meal", "Dinner", "Main hall"),
]}
NAMES = {"teodor-kask": "Teodor Kask", "anouk-pemberton": "Anouk Pemberton", "vesper": "vesper",
         "calla-ruskin": "Calla Ruskin", "maelle-ostby": "Maelle Ostby", "inka-solvang": "Inka Solvang",
         "greta-vollan": "Greta Vollan", "bettany-lyle": "Bettany Lyle", "osk-varnell": "Osk Varnell"}
PEOPLE = {"people": [{"name": n, "slug": k, "one_line": f"{n}, a speaker."} for k, n in NAMES.items()]}
STAR = {"for": "2026-12-05", "written_at": "2026-12-05T03:00:00-08:00", "text": "Find Greta before her talk.",
        "vectors": [{"kind": "person", "text": "Find Greta before her talk."}]}


def lines(*turns: tuple[float, str]) -> dict:
    return {"turns": [{"start": max(0.0, end - 2.0), "end": end, "text": text} for end, text in turns]}


def setup(home: Path, ref: dict, clock: str, **extra: str) -> dict:
    (home / "people.json").write_text(json.dumps(PEOPLE))
    (home / "schedule.json").write_text(json.dumps(SCHEDULE))
    (home / "ref.json").write_text(json.dumps(ref))
    data = home / "data"
    data.mkdir(exist_ok=True)
    return check_env(data, extra={"FAMILIAR_PEOPLE": str(home / "people.json"), "FAMILIAR_CLOCK": clock,
                                  "FAMILIAR_EVENT": "the conference", **extra})


async def start(c: Client, realm: str = "personal") -> str:
    await c.send(type="start", realm=realm, agent="gregorovich", input="file", sample_rate=RATE, mode="talk")
    return (await c.wait("started", 10))["session_id"]


async def audio(c: Client, start: float, end: float) -> None:
    """Tone from `start` to `end` seconds of the session, in 0.5 s frames, as fast as the server takes it; returns
    once acked."""
    pcm, step = tone_pcm(end), RATE // 2
    first, total = int(start * RATE), len(pcm) // 2
    for k in range(first, total, step):
        await c.audio(k, pcm[2 * k:2 * min(total, k + step)])
    await c.wait("ack", 15, since=0, samples=total)


def days(c: Client, since: int) -> list[dict]:
    """The `day` cards received from `seen[since]` on (`expect` passes over what it does not match: never used for
    them)."""
    return [m for m in c.seen[since:] if m.get("type") == "card" and m.get("kind") == "day"]


async def day_card(c: Client, timeout: float, since: int, **match) -> dict:
    """The first `day` card from `seen[since]` on whose `day` fields match, waiting up to `timeout` seconds."""
    deadline = time.monotonic() + timeout
    while True:
        for m in days(c, since):
            if all(m["day"].get(k) == v for k, v in match.items()):
                return m
        if (left := deadline - time.monotonic()) <= 0:
            fail(f"no day card {match} within {timeout:.0f} s; day cards: {[m['text'] for m in days(c, since)]}; "
                 f"last received: {[(m.get('type'), m.get('kind')) for m in c.seen[-8:]]}")
        await asyncio.sleep(min(left, 0.05))


async def none_within(c: Client, seconds: float, since: int, what: str, but: tuple[dict, ...] = ()) -> None:
    """No `day` card from `seen[since]` on but those in `but`, after `seconds` more."""
    await asyncio.sleep(seconds)
    if extra := [m["text"] for m in days(c, since) if not any(m is b for b in but)]:
        fail(f"{what}: a day card came: {extra}")


def picks(env: dict) -> list[str]:
    out = familiar(["myday", "--json", "show"], env, check=True).stdout
    return [p["id"] for p in json.loads(out)]


# --- Part A ---------------------------------------------------------------------------------------------------------

def part_a() -> None:
    ref = lines((4.0, "So my day, honestly, was a mess."), (8.0, "My day: vesper instead."))
    with home_for("familiar-check-w14-day-") as home:
        env = setup(home, ref, "2026-12-04T14:40:00-08:00")
        # (a) the Captain's path
        familiar(["myday", "pick", "calla", "5:10 PM", "--day", "2026-12-04"], env, check=True)
        listed = json.loads(familiar(["myday", "--json", "programme", "--day", "2026-12-04"], env, check=True).stdout)
        if [i["id"] for i in listed if i["picked"]] != ["112", "115"] or picks(env) != ["112", "115"]:
            fail(f"(a) myday pick: picks {picks(env)}, programme starred {[i['id'] for i in listed if i['picked']]}")
        step("(a) `familiar myday pick calla '5:10 PM'` picked Teodor Kask and Calla Ruskin; the programme stars them")

        with served(env, "--stt", f"script:{home / 'ref.json'}", "--listener", "fake") as srv:
            async def scenario() -> None:
                async with phone(srv["ws"]) as p:
                    await start(p)
                    status = await p.wait("status", 5)
                    card = await day_card(p, 5, 0, reason="threshold", part="afternoon")
                    between = p.seen[p.seen.index(status) + 1:p.seen.index(card)]
                    if any(m.get("type") in ("card", "transcript") for m in between):
                        fail(f"(b) the Threshold was not the first card: {between}")
                    text = card["text"]
                    order = [text.find(w) for w in ("Friday afternoon", "check-in 2:55 PM", "Teodor Kask 5:10 PM",
                                                    "Calla Ruskin 6:10 PM", "dinner 6:40 PM")]
                    if -1 in order or order != sorted(order) or len(text.split()) >= 40:
                        fail(f"(b) the Threshold reads {text!r}")
                    step(f"(b) a new session opened with the Threshold: {text!r}")
                    mark = len(p.seen)
                    await audio(p, 0.0, 9.0)
                    changed = await day_card(p, 10, mark, reason="changed")
                    if not changed["text"].startswith("Picked vesper 5:40 PM Fri."):
                        fail(f"(c) said 'My day: vesper instead.': {changed['text']!r}")
                    await none_within(p, 1.5, mark, "(c) the room's 'my day, honestly'", (changed,))
                    step(f"(c) said: {changed['text']!r}; the room's 'So my day, honestly, ...' showed nothing")
                    mark = len(p.seen)
                    await p.send(type="say", text="my day: skip Calla")
                    ev = await p.wait("event", 5, since=mark, kind="say")
                    dropped = await day_card(p, 5, mark, reason="changed")
                    if ev.get("to") != "app" or not dropped["text"].startswith("Dropped Calla Ruskin 6:10 PM Fri."):
                        fail(f"(d) typed 'my day: skip Calla': event {ev}, card {dropped['text']!r}")
                    mark = len(p.seen)
                    await p.send(type="say", text="My day?")
                    asked = await day_card(p, 5, mark, reason="asked")
                    step(f"(d) typed: {dropped['text']!r}; 'My day?': {asked['text']!r}")
                    await p.send(type="stop")
                    await p.wait("stopped", 20)
                async with phone(srv["ws"]) as p2:
                    await start(p2)
                    await none_within(p2, 2.0, 0, "(e) a second Start in the afternoon")
                    await p2.send(type="stop")
                    await p2.wait("stopped", 20)
                async with phone(srv["ws"]) as p3:
                    await start(p3, "company")
                    await none_within(p3, 2.0, 0, "(e) a company session")
                    await p3.send(type="stop")
                    await p3.wait("stopped", 20)
                step("(e) a second Start in the same part of the day, and a company session: no Threshold")
            run(scenario())
        if picks(env) != ["112", "114"]:
            fail(f"(c, d) his picks are {picks(env)}, not Teodor Kask and vesper")
        data = Path(env["FAMILIAR_HOME"])
        first = next(d for d in session_dirs(data, "personal") if (d / "cards.jsonl").exists()
                     and "threshold" in (d / "cards.jsonl").read_text())
        rows = read_jsonl(first / "requests.jsonl")
        if any(r.get("trigger") == "say" for r in rows):
            fail("(d) a listener request carried his 'my day' line")
        changes = json.loads((data / "personal" / "my-day.json").read_text())["changes"]
        if [c["via"] for c in changes] != ["cli", "spoken", "typed"]:
            fail(f"(c, d) my-day.json changes: {[c['via'] for c in changes]}")
        step("(c, d) my-day.json holds Teodor Kask and vesper, each change with how it came (cli, spoken, typed)")

        # (f) Saturday morning, with the Morning Star
        star = data / "personal" / "morning-star"
        star.mkdir(parents=True, exist_ok=True)
        (star / "2026-12-05.json").write_text(json.dumps(STAR))
        env_sat = {**env, "FAMILIAR_CLOCK": "2026-12-05T09:00:00-08:00"}
        familiar(["myday", "pick", "greta", "--day", "2026-12-05"], env_sat, check=True)
        with served(env_sat, "--stt", "off", "--listener", "fake") as srv:
            async def saturday() -> None:
                async with phone(srv["ws"]) as p:
                    await start(p)
                    card = await day_card(p, 5, 0, reason="threshold", part="morning")
                    if not card["text"].startswith("Saturday morning at the conference. Next: check-in "
                                                   "9:40 AM") or "Greta Vollan 2:40 PM" not in card["text"] \
                            or not card["text"].endswith("Morning star: Find Greta before her talk.") \
                            or (card["day"]["morning_star"] or {}).get("text") != STAR["text"]:
                        fail(f"(f) Saturday's Threshold: {card['text']!r}")
                    step(f"(f) Saturday 9 AM: {card['text']!r}")
                    await p.send(type="stop")
                    await p.wait("stopped", 20)
            run(saturday())

        # (g) the switches, and the Menu
        env_off = {**env, "FAMILIAR_CLOCK": "2026-12-05T13:40:00-08:00", "FAMILIAR_THRESHOLD": "off"}
        with served(env_off, "--stt", "off", "--listener", "fake") as srv:
            async def switched() -> None:
                async with phone(srv["ws"]) as p:
                    await start(p)
                    await none_within(p, 2.0, 0, "(g) FAMILIAR_THRESHOLD=off")
                    await p.send(type="stop")
                    await p.wait("stopped", 20)
            run(switched())
        env_on = {**env, "FAMILIAR_CLOCK": "2026-12-05T13:55:00-08:00"}
        with served(env_on, "--stt", "off", "--listener", "fake") as srv:
            async def menu_switch() -> None:
                async with phone(srv["ws"]) as menu:
                    await menu.send(type="myday", threshold=False)
                    off = await menu.wait("myday", 5)
                    async with phone(srv["ws"]) as p:
                        await start(p)
                        await none_within(p, 2.0, 0, "(g) the Menu's switch off")
                        await p.send(type="stop")
                        await p.wait("stopped", 20)
                    mark = len(menu.seen)
                    await menu.send(type="myday", threshold=True, pick=["155"])
                    on = await menu.wait("myday", 5, since=mark)
                    if off["threshold"] or not on["threshold"] or [a["id"] for a in on["added"]] != ["155"] \
                            or "167" not in [x["id"] for x in on["picks"]] \
                            or not on["programme"] or on["programme"][0]["date"] != "2026-12-05":
                        fail(f"(g) the Menu: threshold {off['threshold']} then {on['threshold']}, added {on['added']}")
                    async with phone(srv["ws"]) as p:
                        await start(p)
                        card = await day_card(p, 5, 0, reason="threshold", part="afternoon")
                        if "Bettany Lyle 3:10 PM" not in card["text"]:
                            fail(f"(g) the afternoon's Threshold after the Menu's pick: {card['text']!r}")
                        await p.send(type="stop")
                        await p.wait("stopped", 20)
            run(menu_switch())
        step("(g) FAMILIAR_THRESHOLD=off: no Threshold; the Menu's `myday` switched it off (no Threshold), picked "
             "Bettany Lyle and switched it on: the next Start opened with the afternoon's Threshold, naming her")

    # (k, l) a session left open overnight, each server's clock crossing 4 AM: (k) between two resumes, (l) between
    # two lines heard on one connection; side by side, so the wait for 4 AM is spent once
    ref_l = lines((2.0, "Still up, one more song."), (12.0, "Good morning, everyone."), (16.0, "Coffee first."))
    with home_for("familiar-check-w14-day-k-") as home, home_for("familiar-check-w14-day-l-") as home_l:
        env = setup(home, ref, "2026-12-05T03:59:40-08:00", FAMILIAR_THRESHOLD_GAP="1")
        env_l = setup(home_l, ref_l, "2026-12-05T03:59:40-08:00", FAMILIAR_THRESHOLD_GAP="1")
        with served(env, "--stt", "off", "--listener", "fake") as srv, \
                served(env_l, "--stt", f"script:{home_l / 'ref.json'}", "--listener", "fake") as srv_l:
            async def overnight() -> None:
                async with phone(srv["ws"]) as p:
                    sid = await start(p)
                    first = await day_card(p, 5, 0, reason="threshold")
                if (first["day"]["date"], first["day"]["part"]) != ("2026-12-04", "evening") \
                        or not first["text"].startswith("Early Saturday at the conference. Next: "):
                    fail(f"(k) the Start at 3:59:40 AM: {first['day']['date']} {first['day']['part']}: "
                         f"{first['text']!r} (a server slower than 20 s to start would have crossed 4 AM)")

                async def resume() -> list[dict]:
                    async with phone(srv["ws"]) as r:
                        await r.send(type="resume", session_id=sid)
                        await r.wait("resumed", 10)
                        await asyncio.sleep(1.5)
                        return days(r, 0)
                if before := await resume():
                    fail(f"(k) a resume before 4 AM: {[m['text'] for m in before]}")
                left = (dt.datetime.fromisoformat("2026-12-05T04:00:01-08:00")
                        - dt.datetime.fromisoformat(first["day"]["at"])).total_seconds()
                await asyncio.sleep(max(0.0, left))            # the server's clock past 4 AM
                after = await resume()
                if [(m["day"]["date"], m["day"]["part"], m["day"]["reason"]) for m in after] != [
                        ("2026-12-05", "morning", "threshold")] or not after[0]["text"].startswith(
                        "Saturday morning at the conference. Next: check-in 9:40 AM"):
                    fail(f"(k) the first resume after 4 AM: {[m['text'] for m in after]}")
                if again := await resume():
                    fail(f"(k) a second resume that morning: {[m['text'] for m in again]}")
                async with phone(srv["ws"]) as r:
                    await r.send(type="resume", session_id=sid)
                    await r.wait("resumed", 10)
                    await r.send(type="stop")
                    await r.wait("stopped", 20)
                step(f"(k) left open overnight: the Start at 3:59:40 AM was Friday evening's; a resume before 4 AM "
                     f"showed nothing; the first after 4 AM: {after[0]['text']!r}; the next, nothing")

            async def unbroken() -> None:
                async with phone(srv_l["ws"]) as p:
                    await start(p)
                    first = await day_card(p, 5, 0, reason="threshold")
                    if (first["day"]["date"], first["day"]["part"]) != ("2026-12-04", "evening"):
                        fail(f"(l) the Start at 3:59:40 AM: {first['day']['date']} {first['day']['part']} "
                             f"(a server slower than 20 s to start would have crossed 4 AM)")

                    sent = [0.0]                                # the session's audio is sent without a gap

                    async def hear(until: float, text: str) -> list[dict]:
                        mark = len(p.seen)
                        await audio(p, sent[0], until)
                        sent[0] = until
                        await p.wait("transcript", 5, since=mark, text=text)
                        await asyncio.sleep(1.5)
                        return days(p, mark)
                    if before := await hear(4.0, "Still up, one more song."):
                        fail(f"(l) a line before 4 AM: {[m['text'] for m in before]}")
                    left = (dt.datetime.fromisoformat("2026-12-05T04:00:01-08:00")
                            - dt.datetime.fromisoformat(first["day"]["at"])).total_seconds()
                    await asyncio.sleep(max(0.0, left))        # the server's clock past 4 AM
                    after = await hear(14.0, "Good morning, everyone.")
                    if [(m["day"]["date"], m["day"]["part"], m["day"]["reason"]) for m in after] != [
                            ("2026-12-05", "morning", "threshold")] or not after[0]["text"].startswith(
                            "Saturday morning at the conference. Next: check-in 9:40 AM"):
                        fail(f"(l) the first line after 4 AM: {[m['text'] for m in after]}")
                    if again := await hear(18.0, "Coffee first."):
                        fail(f"(l) a second line that morning: {[m['text'] for m in again]}")
                    await p.send(type="stop")
                    await p.wait("stopped", 20)
                step(f"(l) on the record all night, no resume: a line before 4 AM showed nothing; the first after "
                     f"4 AM: {after[0]['text']!r}; the next, nothing")

            async def both() -> None:
                await asyncio.gather(overnight(), unbroken())
            run(both())


# --- Part B ---------------------------------------------------------------------------------------------------------

def part_b() -> None:
    spend_guard()
    ref = lines((4.0, "My day, I'm going to the Inka talk instead."), (10.0, "So, my day, honestly, was a mess."))
    with home_for("familiar-check-w14-day-live-") as home:
        env = setup(home, ref, "2026-12-05T10:25:00-08:00", FAMILIAR_THRESHOLD="off",
                    FAMILIAR_MODEL="claude-haiku-5-5", FAMILIAR_EFFORT="low")
        familiar(["myday", "pick", "maelle", "greta", "bettany", "--day", "2026-12-05"], env, check=True)
        with served(env, "--stt", f"script:{home / 'ref.json'}", "--listener", "live") as srv:
            async def scenario() -> None:
                async with phone(srv["ws"]) as p:
                    await start(p)
                    mark = len(p.seen)
                    await audio(p, 0.0, 5.0)
                    card = await day_card(p, 40, mark)
                    step(f"(h) said: {card['text']!r}")
                    mark = len(p.seen)
                    await p.send(type="say", text="my day: skip the 3:10 PM")
                    skip = await day_card(p, 40, mark)
                    step(f"(i) typed: {skip['text']!r}")
                    mark = len(p.seen)
                    await p.send(type="say", text="my day: coffee with Juno at 4")
                    own = await day_card(p, 40, mark)
                    step(f"(i) typed: {own['text']!r}")
                    mark, t0 = len(p.seen), time.monotonic()
                    await audio(p, 5.0, 11.0)
                    await none_within(p, max(1.0, 20.0 - (time.monotonic() - t0)), mark,
                                      "(j) the room's 'my day, honestly'")
                    await p.send(type="stop")
                    await p.wait("stopped", 60)
            run(scenario())
        data = Path(env["FAMILIAR_HOME"])
        mine = json.loads((data / "personal" / "my-day.json").read_text())["picks"]
        got = [(p["id"], p["kind"]) for p in mine]
        want = [("163", "talk"), ("167", "talk"), ("own-1", "own")]
        own = next((p for p in mine if p["kind"] == "own"), {})
        session = session_dirs(data, "personal")[0]
        rows = [r for r in read_jsonl(session / "requests.jsonl") if r.get("trigger") == "day"]
        usd = spend_record("w14_day", session)
        if got != want or own.get("start") != "16:00" or "juno" not in own.get("title", "").lower():
            fail(f"(h, i) his picks after the model's reads: {got}, own {own}")
        if len(rows) != 4 or not all(r["ok"] for r in rows):
            fail(f"(h, i, j) the day request rows: {[(r.get('model'), r.get('ok')) for r in rows]}")
        step(f"(h, i, j) the model read four lines on {rows[0]['model']}: Inka instead of Maelle Ostby, the 3:10 PM "
               f"skipped, coffee with Juno at 4 added, the room's line left alone (${usd:.4f} in all)")


def main() -> None:
    signal.signal(signal.SIGALRM, hung)
    deadline("in Part A")
    part_a()
    model = "--no-model" not in sys.argv
    if model:
        deadline("in Part B")
        part_b()
    signal.alarm(0)
    passed("W14 Day: his day set by `familiar myday`, the Threshold once per part of the day (and its Morning Star; "
           "the morning's at the first Start, resume or line from 4 AM), "
           "'my day' said and typed through the Desk, the switch and the Menu" + (", and the model's reads" if model
                                                                                else " (no model)"))


if __name__ == "__main__":
    main()
