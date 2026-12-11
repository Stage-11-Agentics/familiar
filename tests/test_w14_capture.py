"""W14 Talks: when a line was heard, from its audio position (familiar/capture.py; the Merge Captain's triage 2)."""
import datetime as dt
import json

from test_w14_talks import PEOPLE, FakeDay, at

from familiar import capture as fc
from familiar import clock
from familiar import talks as ft

RATE = 16000


def jitter(k: int) -> float:
    """A live chunk's network delay: two in three arrive 0.4 s late."""
    return 0.4 if k % 3 else 0.0


def test_a_position_is_the_start_plus_the_audio_plus_the_time_off_the_record_and_any_gap():
    c = fc.CaptureClock(1000.0, RATE, pauses=[(60 * RATE, 120.0)], gaps=[(300 * RATE, 600.0)])
    assert c.at(10) == 1010.0                       # before anything
    assert c.at(100) == 1220.0                      # after two minutes off the record at 60 s
    assert c.at(400) == 2120.0                      # and after ten minutes the phone recorded nothing at 300 s
    assert c.line(100, 1500.0) == 1220.0 and c.line(100, 1100.0) == 1100.0   # never after it was emitted


def test_a_backlog_is_no_gap_and_a_killed_app_is_one_found_once():
    c = fc.CaptureClock(0.0, RATE)
    c.resumed(600 * RATE)                            # back after ten minutes; the phone sends its backlog fast
    for k in range(40):                              # 600 s of backlog in 20 s, then live
        assert c.received((600 + 30 * (k + 1)) * RATE, 1200.0 + k * 0.5) is None
    assert not c.unsettled() and c.gaps == []        # caught up: nothing missing
    c = fc.CaptureClock(0.0, RATE)
    c.resumed(600 * RATE)                            # the app was killed at 10:00 and relaunched at 15:00, live at once
    found = []
    for k in range(80):                              # live: one second of audio a second, arriving with jitter
        gap = c.received((600 + k + 1) * RATE, 900.0 + k + 1 + jitter(k))
        found += [gap] if gap else []
    assert found == [(600 * RATE, 300.0)] and c.gaps == found and c.at(700) == 1000.0


def test_a_stall_without_a_reconnect_is_one_gap_where_the_audio_stopped():
    c = fc.CaptureClock(0.0, RATE)
    for k in range(60):                              # live for a minute
        assert c.received((k + 1) * RATE, k + 1 + jitter(k)) is None and not c.unsettled()
    found, unsettled = [], []
    for k in range(120):                             # 300 s recorded nothing (a call), the socket kept; then live again
        gap = c.received((61 + k) * RATE, 361 + k + jitter(k))
        found += [gap] if gap else []
        unsettled.append(c.unsettled())
    assert found == [(60 * RATE, 300.0)] and c.gaps == found
    assert unsettled[0] and unsettled.index(False) == 30 and not any(unsettled[30:])   # watched until steady, then not
    assert c.at(30) == 30.0 and c.at(60) == 360.0 and c.at(100) == 400.0


def test_a_killed_app_with_unsent_audio_is_one_gap_at_the_end_of_its_backlog():
    c = fc.CaptureClock(0.0, RATE)
    for k in range(40):                              # 0-40 s reach the server
        assert c.received((k + 1) * RATE, k + 1.2) is None
    # Offline from 40 s, the phone records to 100 s and is killed; relaunched at 400 s (300 s recorded nothing).
    c.resumed(40 * RATE)
    found, sent = [], 400.0
    for pos in range(40, 200):                       # what it holds goes at once (10 ms a second of audio), then live
        captured = pos + 1.0 if pos < 100 else 300.0 + pos + 1
        sent = captured + jitter(pos) if captured > sent + 0.01 else sent + 0.01
        gap = c.received((pos + 1) * RATE, sent)
        found += [gap] if gap else []
    assert len(found) == 1 and found[0][1] == 300.0 and c.gaps == found
    assert abs(found[0][0] - 100 * RATE) <= RATE     # where the backlog ended, within a chunk, not at the resume (40 s)
    assert c.at(50) == 50.0 and c.at(101) == 401.0


def test_a_slow_backlog_is_no_gap():
    c = fc.CaptureClock(0.0, RATE)
    c.resumed(0)                                     # back after ten minutes offline, recording all along: 600 s behind
    found, first = [], None
    for k in range(6200):                            # 5 s of audio every 5 / 1.02 s until caught up, then live
        end = 5 * (k + 1)
        now = max(600 + end / 1.02, end + jitter(k))
        gap = c.received(end * RATE, now)
        found += [gap] if gap else []
        if first is None:
            first = now
            assert c.unsettled()                     # watched from the first chunk
        assert c.unsettled() == (now - first < fc.WATCH_MAX_S)
    assert found == [] and c.gaps == [] and not c.unsettled()


def test_a_lag_that_never_steadies_or_catches_up_is_watched_no_longer_than_the_cap():
    c = fc.CaptureClock(0.0, RATE)
    c.resumed(0)                                     # 100 s behind and falling further: 0.98 s of audio a second
    found, first = [], None
    for k in range(500):
        now = 100 + (k + 1) / 0.98
        gap = c.received((k + 1) * RATE, now)
        found += [gap] if gap else []
        first = now if first is None else first
        assert c.unsettled() == (now - first < fc.WATCH_MAX_S)
    assert found == [] and c.gaps == []


def test_a_session_folder_gives_the_same_clock_after_a_restart_and_replay_times_late_audio_when_heard(tmp_path,
                                                                                                    monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 41).isoformat())
    clock.check()
    offset = clock.now().timestamp() - dt.datetime.now().timestamp()

    def wall(when):
        return dt.datetime.fromtimestamp(when.timestamp() - offset).astimezone().isoformat()
    (tmp_path / "session.json").write_text(json.dumps({"started_at": wall(at(6, 14, 24)), "sample_rate": RATE}))
    (tmp_path / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in [
        {"kind": "ai_out", "at": wall(at(6, 14, 30)), "samples": 360 * RATE},
        {"kind": "ai_in", "at": wall(at(6, 14, 32))},
        {"kind": fc.GAP_EVENT, "samples": 480 * RATE, "seconds": 60.0}]))
    c = fc.CaptureClock.of_session(tmp_path)
    assert c is not None
    assert abs(c.at(60) - at(6, 14, 25).timestamp()) < 0.01           # before the pause
    assert abs(c.at(420) - at(6, 14, 33).timestamp()) < 0.01          # after two minutes off the record
    assert abs(c.at(540) - at(6, 14, 36).timestamp()) < 0.01          # and a minute the phone recorded nothing
    talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=FakeDay()), PEOPLE)
    talks.replay([{"text": "sent late", "audio_start": 50, "audio_end": 60, "final": True,
                   "emitted_at": wall(at(6, 14, 41))}], c)                # emitted at 2:41, heard at 2:25
    assert abs(talks.heard_lines[0][0] - at(6, 14, 25).timestamp()) < 0.01


def test_a_gap_found_while_audio_arrives_is_written_once_and_the_audio_keeps_coming(tmp_path, monkeypatch):
    import asyncio

    from familiar import server
    from familiar.store import EVENTS, Session
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    class Phone:
        async def send(self, msg):
            return True

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.producer = phone = Phone()
        live.capture = fc.CaptureClock(clock.now().timestamp() - 600.0, RATE)     # its audio is 10 minutes behind
        live.capture.resumed(0)
        second = b"\0\0" * RATE
        for k in range(40):                        # live again: a second of audio a second, a steady lag (30 s to show)
            await live.on_audio(phone, k * RATE, second)
            monkeypatch.setenv("FAMILIAR_CLOCK", dt.datetime.fromtimestamp(clock.now().timestamp() + 1.0)
                               .astimezone().isoformat())
        return live

    live = asyncio.run(asyncio.wait_for(scenario(), 10))
    assert live.next_sample == 40 * RATE and not live.capture.unsettled()      # every second taken; settled
    written = [e for e in live.session.rows(EVENTS) if e.get("kind") == fc.GAP_EVENT]
    assert len(written) == 1 and written[0]["samples"] == 0 and written[0]["seconds"] >= fc.GAP_MIN_S
    assert fc.CaptureClock.of_session(live.session.path).gaps == [(0, written[0]["seconds"])]


def test_lines_heard_while_the_clock_watches_wait_and_are_timed_once_it_settles(tmp_path, monkeypatch):
    import asyncio

    from familiar import server
    from familiar.store import Session
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 30).isoformat())     # emitted at 2:30, heard at 2:21
    clock.check()

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=FakeDay()), PEOPLE)
        live.capture = fc.CaptureClock(at(6, 14, 10).timestamp(), RATE)
        live.capture.watching = True              # it has not yet told a backlog from a gap
        await live.emit_line({"text": "heard while it watched", "audio_start": 50.0, "audio_end": 60.0})
        held = [text for _, _, text in live.talks.heard_lines]
        assert set(live.held_line_ids()) == {r["id"] for r in live.session.rows("transcript.jsonl")}
        live.capture.gaps.append((30 * RATE, 600.0))   # it settles: ten minutes the phone recorded nothing
        live.capture.watching = False
        live.settle_lines()
        return held, list(live.talks.heard_lines), live.held_line_ids()

    held, heard, left = asyncio.run(asyncio.wait_for(scenario(), 5))
    assert held == [] and left == []
    assert [text for _, _, text in heard] == ["heard while it watched"]
    assert abs(heard[0][0] - at(6, 14, 21).timestamp()) < 1.0           # 2:10 + 60 s + the ten minutes


def test_a_gap_after_a_watch_gave_up_is_measured_from_the_lag_it_accepted():
    c = fc.CaptureClock(0.0, RATE)
    c.resumed(0)
    k, now = 0, 600.0                                # 600 s behind, draining at 1.05x: no verdict in WATCH_MAX_S
    while now < 600.0 + fc.WATCH_MAX_S + 5:
        k, now = k + 1, now + 0.5
        assert c.received(round(k * 0.525 * RATE), now) is None
    assert not c.unsettled()
    accepted = now - c.at(k * 0.525)
    end = k * 0.525
    for j in range(1, 80):                           # it stalls 60 s, then streams live (a steady lag)
        gap = c.received(round((end + j) * RATE), now + 60.0 + j + (0.2 if j % 2 else 0.0))
        if gap:
            break
    assert gap is not None and abs(gap[1] - 60.0) < 1.0, (gap, accepted)


def test_a_watch_over_audio_arriving_in_bursts_still_ends():
    """The second review's finding 3: 25 s of audio every 25 s, 100 s behind, kept a watch open past 5000 s (every
    line held). Only time across a reconnect is not counted; any watch ends within WATCH_HARD_S of its start."""
    c = fc.CaptureClock(0.0, RATE)
    began, ended, k = None, None, 0
    for k in range(1, 400):
        now = 100.0 + 25.0 * k
        c.received(25 * k * RATE, now)
        if c.unsettled() and began is None:
            began = now
        if began is not None and not c.unsettled():
            ended = now
            break
    assert began is not None and ended is not None and ended - began <= fc.WATCH_HARD_S + 25.0
