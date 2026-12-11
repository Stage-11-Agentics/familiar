"""W14 Talks across a server restart, at the server: his words to the app stay out of the talks and the records, a
finished record is never rewritten, and a line whose time cannot be read stops nothing (the Merge Captain's probes of
c05a244, Dec 3)."""
import asyncio
import datetime as dt
import json

import pytest
from test_w14_talks import PEOPLE, at

from familiar import attended as fa
from familiar import clock, server
from familiar import talks as ft
from familiar.store import CARDS, Session

RATE = 16000
SECOND = b"\0\0" * RATE


@pytest.fixture(autouse=True)
def quiet_day(monkeypatch):
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")             # W14 Day's day card comes on its own clock


class Phone:
    def __init__(self):
        self.got = []

    async def send(self, msg):
        self.got.append(msg)
        return True


def env(home, monkeypatch, every="0.5"):
    people = home / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    if every:
        monkeypatch.setenv("FAMILIAR_TALK_EVERY", every)
    else:
        monkeypatch.delenv("FAMILIAR_TALK_EVERY", raising=False)
    monkeypatch.delenv("FAMILIAR_CLOCK", raising=False)
    monkeypatch.setattr(server, "TICK_EVERY", 0.002)


class Now(list):
    """One simulated time for everything: the talk clock, the wall clock and the files' local times (offset 0)."""


def sim(monkeypatch, start):
    import time as _time

    from familiar import protocol, store
    now = Now([start])
    monkeypatch.setattr(clock, "now", lambda: now[0])
    monkeypatch.setattr(_time, "time", lambda: now[0].timestamp())
    stamp = lambda: now[0].astimezone().isoformat(timespec="milliseconds")   # noqa: E731
    for mod in (protocol, store, server, ft):
        monkeypatch.setattr(mod, "now_local", stamp)
    return now


def test_w12_his_words_to_the_app_stay_out_of_talks_and_records_after_a_restart(tmp_path, monkeypatch):
    """W12 Help's rule: his words to the app never reach a talk or a page. Live they are kept out (not_room); a
    restart replays the transcript and re-reads it for the records."""
    env(tmp_path, monkeypatch, every=None)
    now = sim(monkeypatch, at(6, 14, 15))

    async def live_part():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.start_engines()
        live.attached(Phone())
        for s, text in ((3, "the room hears Odessa"), (8, "Feedback item. Odessa's slide was cut off."),
                        (12, "the room again")):
            now[0] = at(6, 14, 15) + dt.timedelta(seconds=s + 1)
            await live.on_audio(live.producer, (s - 3) * RATE, SECOND * 4 if s == 3 else SECOND * 4)
            await live.emit_line({"text": text, "audio_start": float(s - 2), "audio_end": float(s), "final": True})
            await asyncio.sleep(0.02)
        live_heard = [text for _, _, text in live.talks.heard_lines]
        return live, live_heard

    live, live_heard = asyncio.run(asyncio.wait_for(live_part(), 10))
    assert not [t for t in live_heard if t.startswith("Feedback")]

    now[0] = at(6, 14, 30)                                    # the server restarts during the talk

    async def revive():
        again = server.Live(server.Hub(None, None), Session.open(live.session.path), consented=True)
        again.start_engines()
        await asyncio.sleep(0.02)
        now[0] = at(6, 14, 41)                                # the talk ends: the visit closes from the transcript
        await asyncio.sleep(0.05)
        return again

    again = asyncio.run(asyncio.wait_for(revive(), 10))
    replayed = [text for _, _, text in again.talks.heard_lines]
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    lines = [x["text"] for x in record["lines"]] if record else None
    print("replayed:", replayed, "record lines:", lines)
    assert not [t for t in replayed if t.startswith("Feedback")], f"replayed into the talk: {replayed}"
    assert lines is not None and not [t for t in lines if t.startswith("Feedback")], f"in the record: {lines}"


def test_w12_a_finished_record_kept_clean_live_takes_his_words_to_the_app_on_a_restart(tmp_path, monkeypatch):
    """Item 4's restore merge (attended.Attendance._merge) re-reads a closed visit's lines from the transcript with
    the revived session's empty not_room."""
    env(tmp_path, monkeypatch, every=None)
    now = sim(monkeypatch, at(6, 14, 15))

    async def live_part():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.start_engines()
        live.attached(Phone())
        for s, text in ((3, "the room hears Odessa"), (8, "Feedback item. Odessa's slide was cut off."),
                        (12, "the room again")):
            now[0] = at(6, 14, 15) + dt.timedelta(seconds=s + 1)
            await live.on_audio(live.producer, (s - 3) * RATE, SECOND * 4)
            await live.emit_line({"text": text, "audio_start": float(s - 2), "audio_end": float(s), "final": True})
            await asyncio.sleep(0.02)
        now[0] = at(6, 14, 40, 5)                            # the talk ends live: the record is written clean
        await asyncio.sleep(0.05)
        return live

    live = asyncio.run(asyncio.wait_for(live_part(), 10))
    path = fa.folder() / "2026-12-06-1410-main-hall.json"
    before = [x["text"] for x in fa.load(path)["lines"]]
    assert fa.load(path)["finished"] and not [t for t in before if t.startswith("Feedback")]
    now[0] = at(6, 14, 45)

    async def revive():
        again = server.Live(server.Hub(None, None), Session.open(live.session.path), consented=True)
        again.start_engines()
        await asyncio.sleep(0.02)
        return again

    asyncio.run(asyncio.wait_for(revive(), 10))
    after = [x["text"] for x in fa.load(path)["lines"]]
    print("finished record before restart:", before, "after:", after)
    assert after == before, after


def test_a_nan_line_does_not_stop_the_records_or_a_revived_sessions_talks(tmp_path, monkeypatch, capsys):
    """The owner's fix keeps a NaN-timed line from stopping transcription; the records read the same row back."""
    env(tmp_path, monkeypatch, every=None)
    now = sim(monkeypatch, at(6, 14, 15))

    async def live_part():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.start_engines()
        live.attached(Phone())
        now[0] = at(6, 14, 15, 6)
        await live.on_audio(live.producer, 0, SECOND * 6)
        await live.emit_line({"text": "the room hears Odessa", "audio_start": 1.0, "audio_end": 3.0, "final": True})
        await live.emit_line({"text": "a broken line", "audio_start": 3.0, "audio_end": float("nan"), "final": True})
        await asyncio.sleep(0.02)
        now[0] = at(6, 14, 40, 5)                            # the talk ends
        await asyncio.sleep(0.05)
        return live

    live = asyncio.run(asyncio.wait_for(live_part(), 10))
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    cards = [c for c in live.session.rows(CARDS) if c.get("kind") == "attended"]
    print("record visits:", record and record["visits"], "attended cards:", len(cards))
    out = capsys.readouterr()
    errors = [x for x in (out.out + out.err).splitlines() if "attended_error" in x or "talks_off" in x]
    print("errors:", errors)
    closed = record is not None and record["visits"][0]["left_at"] is not None and record["finished"]

    async def revive():
        again = server.Live(server.Hub(None, None), Session.open(live.session.path), consented=True)
        again.start_engines()
        await asyncio.sleep(0.02)
        return again

    again = asyncio.run(asyncio.wait_for(revive(), 10))
    out = capsys.readouterr()
    print("revive errors:", [x for x in (out.out + out.err).splitlines() if "talks_off" in x or "_error" in x])
    assert closed and len(cards) == 1, ("visit never closed", record["visits"])
    assert again.talks is not None, "a revived session's talks are off"


def test_a_line_a_label_claimed_stays_out_of_the_talks_and_records_after_a_restart(tmp_path, monkeypatch):
    """"How do I end?" then "App question.": the first is his only once the label comes, so a revive cannot tell from
    its words; its id is kept in session.json (`afterglow_left_out`, the list W14 Afterglow keeps too)."""
    env(tmp_path, monkeypatch, every=None)
    now = sim(monkeypatch, at(6, 14, 15))

    async def live_part():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.start_engines()
        live.attached(Phone())
        for s, text in ((3, "the room hears Odessa"), (6, "How do I end?"), (8, "App question."),
                        (12, "the room again")):
            now[0] = at(6, 14, 15) + dt.timedelta(seconds=s + 1)
            await live.on_audio(live.producer, (s - 3) * RATE, SECOND * 4)
            await live.emit_line({"text": text, "audio_start": float(s - 2), "audio_end": float(s), "final": True})
            await asyncio.sleep(0.02)
        return live

    live = asyncio.run(asyncio.wait_for(live_part(), 10))
    assert [text for _, _, text in live.talks.heard_lines] == ["the room hears Odessa", "the room again"]
    now[0] = at(6, 14, 30)

    async def revive():
        again = server.Live(server.Hub(None, None), Session.open(live.session.path), consented=True)
        again.start_engines()
        await asyncio.sleep(0.02)
        now[0] = at(6, 14, 41)
        await asyncio.sleep(0.05)
        return again

    again = asyncio.run(asyncio.wait_for(revive(), 10))
    assert [text for _, _, text in again.talks.heard_lines] == ["the room hears Odessa", "the room again"]
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    assert [x["text"] for x in record["lines"]] == ["the room hears Odessa", "the room again"]


# --- the Merge Captain's round 2 on db2246b (Dec 3): every line his live stays his after a revive -----------

def live_then_revive(tmp_path, monkeypatch, lines, end_live=None):
    """Lines (second, text) heard live in Odessa's keynote from 2:15; the server restarts at 2:30 and the talk ends at
    2:41 (or ends live at `end_live`). Returns (live heard, revived heard, record lines, live not_room texts)."""
    env(tmp_path, monkeypatch, every=None)
    now = sim(monkeypatch, at(6, 14, 15))

    async def live_part():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.start_engines()
        live.attached(Phone())
        for s, text in lines:
            now[0] = at(6, 14, 15) + dt.timedelta(seconds=s + 1)
            await live.on_audio(live.producer, (s - 3) * RATE, SECOND * 3)
            await live.emit_line({"text": text, "audio_start": float(s - 2), "audio_end": float(s), "final": True})
            await asyncio.sleep(0.02)
        if end_live:
            now[0] = end_live
            await asyncio.sleep(0.05)
        texts = {r["id"]: r["text"] for r in live.session.rows("transcript.jsonl")}
        return live, [t for _, _, t in live.talks.heard_lines], sorted(texts[i] for i in live.not_room if i in texts)

    live, live_heard, mine = asyncio.run(asyncio.wait_for(live_part(), 10))
    now[0] = max(now[0], at(6, 14, 30))

    async def revive():
        again = server.Live(server.Hub(None, None), Session.open(live.session.path), consented=True)
        again.start_engines()
        await asyncio.sleep(0.02)
        heard = [t for _, _, t in again.talks.heard_lines]
        now[0] = max(now[0], at(6, 14, 41))
        await asyncio.sleep(0.05)
        return heard

    revived = asyncio.run(asyncio.wait_for(revive(), 10))
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    return live_heard, revived, [x["text"] for x in record["lines"]], mine


@pytest.mark.parametrize("lines,his", [
    ([(3, "the room hears Odessa"), (6, "App question."), (9, "is Odessa's talk being recorded?"),
      (12, "the room again")], "is Odessa's talk being recorded?"),            # the words a key said alone waited for
    ([(3, "the room hears Odessa"), (6, "App question: is Odessa being recorded?"), (9, "is Odessa being recorded?"),
      (12, "the room again")], "is Odessa being recorded?"),                   # the question said again
])
def test_w12_every_line_his_live_stays_his_after_a_revive(tmp_path, monkeypatch, lines, his):
    live_heard, revived, record, mine = live_then_revive(tmp_path, monkeypatch, lines)
    print("live his:", mine, "| live talk:", live_heard, "| revived talk:", revived, "| record:", record)
    assert his in mine and his not in live_heard                               # live: his, out of the talk
    assert his not in revived, "replayed into the talk after a revive"
    assert his not in record, "in the record after a revive"


def test_a_finished_record_untouched_on_revive_and_an_open_one_takes_its_lines(tmp_path, monkeypatch):
    path_lines = live_then_revive(tmp_path, monkeypatch, [(3, "the room hears Odessa"), (9, "the last before"),
                                                          (12, "and the crash")])
    assert path_lines[2] == ["the room hears Odessa", "the last before", "and the crash"]   # open at restart: taken
