"""W14 Talks: the talks he attended, kept as records, with a quiet confirmation when he leaves (PROTOCOL.md "The talks
he attended"; Atin, Dec 2, 11:23 PM).

Through `familiar serve --stt script:<ref> --listener off` with a WebSocket client as the phone and the talk clock
(FAMILIAR_CLOCK) set 40 s before a synthetic Stage 1 talk ends, its speaker named on arrival:

(a) He arrives late: the record holds his visit (late, from the session's start), and a `not_recorded` gap from the
    talk's start to then; no card while he is in it.
(b) The talk ends: one `attended` card ("Ada Quill's talk ended at 3:30 PM · there from 3:29 PM, 29 min late"), its
    `attended` fields; a `react` `keep` on it makes the record kept. The record is finished, with the lines heard
    (their times on the talk clock with the conference's offset, `who` unknown) and the card's id.
(c) `familiar attended` lists it, `--json` gives it, `familiar attended <id>` prints its transcript.
(d) FAMILIAR_ATTENDED off (unset): no card and no record.

serve.log holds none of the room's words.
"""
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import Client, check_env, fail, familiar, passed, run, server, temp_home
from w14_talks import PEOPLE, SAT, stream

RID = f"{SAT}-1500-stage-1"
TURNS = [(0, 4, "Thank you, Ada Quill, for that."), (4, 14, "w14 attended: the soil remembers the garden."),
         (14, 24, "w14 attended: and the questions begin now.")]


def record(home: Path) -> dict | None:
    path = home / "personal" / "attended" / f"{RID}.json"
    return json.loads(path.read_text()) if path.exists() else None


async def attend(ws: str, home: Path, want: bool) -> dict | None:
    async with Client(ws) as c:
        task = c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)
        await stream(c, 0, 24.5)
        await c.wait("transcript", 30, text=TURNS[2][2])
        await asyncio.sleep(2.0)
        card = None
        if want:
            r = record(home)
            if r is None or len(r["visits"]) != 1 or r["left_at"] is not None or r["late_min"] < 28:
                fail(f"(a) the record while he is in it: {r}")
            gaps = [(g["why"], g["start"][11:16]) for g in r["gaps"]]
            if gaps[:1] != [("not_recorded", "15:00")]:
                fail(f"(a) its gaps: {r['gaps']}")
            if [m for m in c.seen if m.get("type") == "card" and m.get("kind") == "attended"]:
                fail("(a) a confirmation while he is still in the talk")
            card = await c.wait("card", 40, kind="attended")
            await c.send(type="react", id=card["id"], verdict="keep")
            await c.wait("event", 10, kind="react")
        else:
            await asyncio.sleep(16.0)
            if [m for m in c.seen if m.get("type") == "card" and m.get("kind") == "attended"]:
                fail("(d) an attended card with FAMILIAR_ATTENDED off")
        await c.send(type="stop")
        await c.wait("stopped", 30)
        task.cancel()
        return card


def main() -> None:
    ref = {"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}
    clock_at = f"{SAT}T15:29:20-08:00"
    with temp_home("familiar-w14-attended-") as home:
        (home / "ref.json").write_text(json.dumps(ref))
        (home / "people.json").write_text(json.dumps(PEOPLE))
        args = ("--stt", f"script:{home / 'ref.json'}", "--listener", "off")
        base = {**check_env(home), "FAMILIAR_PEOPLE": str(home / "people.json"), "FAMILIAR_CLOCK": clock_at}
        for name in ("FAMILIAR_TALK_EVERY", "FAMILIAR_SCHEDULE", "FAMILIAR_ATTENDED"):
            base.pop(name, None)
        env = {**base, "FAMILIAR_ATTENDED": "on"}
        with server(env, *args) as info:
            card = run(asyncio.wait_for(attend(info["ws"], home, True), 150))
        want = "Ada Quill's talk ended at 3:30 PM · there from 3:29 PM, 29 min late"
        if card is None or card["text"] != want or card["attended"]["id"] != RID or card["attended"]["left"] != "ended":
            fail(f"(b) the card: {card}")
        r = record(home)
        if r is None or (r["kept"], r["finished"], r["card_ids"]) != (True, True, [card["id"]]):
            fail(f"(b) the record after keep: {r and {k: r.get(k) for k in ('kept', 'finished', 'card_ids')}}")
        texts = [x["text"] for x in r["lines"]]
        if texts != [t for _, _, t in TURNS] or {x["who"] for x in r["lines"]} != {"unknown"}:
            fail(f"(b) the record's lines: {texts}")
        if any(dt.datetime.fromisoformat(x["start"]).utcoffset() != dt.timedelta(hours=-8) for x in r["lines"]):
            fail("(b) a line's time is not on the conference's clock")
        if r["talk"]["speakers"][0]["name"] != "Ada Quill" or r["talk"]["title"] != "Gardens of Models":
            fail(f"(b) the record's talk: {r['talk']}")
        listed = familiar(["attended"], env, timeout=60, check=True).stdout
        if not listed.startswith(f"{RID}  Ada Quill · Gardens of Models · Stage 1") or "kept" not in listed:
            fail(f"(c) familiar attended: {listed!r}")
        as_json = json.loads(familiar(["attended", "--json"], env, timeout=60, check=True).stdout)
        if [x["id"] for x in as_json] != [RID] or "lines" in as_json[0]:
            fail(f"(c) familiar attended --json: {as_json}")
        printed = familiar(["attended", RID], env, timeout=60, check=True).stdout
        if TURNS[1][2] not in printed:
            fail(f"(c) familiar attended {RID}: {printed!r}")
        log = (home / "serve.log").read_text()
        for words in (TURNS[1][2], TURNS[2][2]):
            if words in log:
                fail(f"serve.log holds {words!r}")
    with temp_home("familiar-w14-attended-off-") as off:
        (off / "ref.json").write_text(json.dumps(ref))
        (off / "people.json").write_text(json.dumps(PEOPLE))
        env = {**base, "FAMILIAR_HOME": str(off), "FAMILIAR_PEOPLE": str(off / "people.json")}
        with server(env, "--stt", f"script:{off / 'ref.json'}", "--listener", "off") as info:
            run(asyncio.wait_for(attend(info["ws"], off, False), 120))
        if (off / "personal" / "attended").exists():
            fail("(d) a record with FAMILIAR_ATTENDED off")
    passed(f"arrived late (a not_recorded gap from the start), no card while in it; at the talk's end one `attended` "
           f"card ({card['id']}: {want!r}); keep made the record kept; the record finished, its {len(texts)} lines on "
           f"the conference's clock, the talk named by the programme; `familiar attended` lists it, --json gives it, "
           f"with its id prints its transcript; FAMILIAR_ATTENDED off: no card, no record; serve.log holds no words")


if __name__ == "__main__":
    main()
