"""A1 The phone never loses audio.

The app's file input is a 45 s time-marked clip (0.5 s tone blocks, decodable after any resampling). The app streams
it through a FlakyProxy that severs and refuses the link three times: once in front, once while the phone is locked,
and once for 26 s at the end. Mid-stream the UI test presses home, then locks the phone for at least 15 s, then brings
the app back. In the last outage, after the clip has played, it kills the app with audio unacked, relaunches it with
neither FAMILIAR_AUTOSTART nor FAMILIAR_RESET, and taps `session.end` while still offline. Then:

- the phone's own file (Library/Application Support/Familiar/sessions/<id>/audio.pcm) holds the whole source: every
  block once, in order, no silence, the clip's duration within 0.5 s; every sample written was acked;
- the server's audio.pcm equals that file sample for sample, except `gap` events, which total at most 1% in any case;
  *(w16)* where the app sent Opus (the session's events name `codec` `opus`), the same sample count and each 0.5 s
  block correlates with the phone's at zero lag (`lib.audio_heard`; Opus is lossy, so equality no longer holds);
- the phone's file grew while each early outage cut the link, and a copy taken mid-way through the last outage holds
  the source from its start up to about then (durable before the link returns);
- the relaunch went on with the same session (one session on the server): *(w12)* it shows the session left open, and
  `session.end` is that screen's END; the end tapped offline finished after the link came back with the app's own
  `stop`, and only after the last sample was acked (the server took all of it);
- the app reconnected after every outage (three `reconnect` events); nothing stalled while backgrounded or locked.

Run: `checks/on_atlas.sh a1_phone_audio.py` or `uv run --frozen python checks/a1_phone_audio.py` on Atlas.
Budget: about 140 s plus the build (cold on every on_atlas.sh run).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from app_audio import BLOCK_S, PhoneWatch, blocks, decode, describe, t0_bound, write_marked
from ios import (
    FlakyProxy,
    IosRun,
    Sampler,
    app_env,
    ended_by_app,
    events,
    find_session,
    local,
    phone_recording,
    session_meta,
    ts,
)
from lib import GAP_MAX_FRACTION, RATE, audio_heard, check_env, fail, passed, server

CHECK = "a1_phone_audio.py"
CLIP_S = 45.0
# The UI test's moments, seconds after it sees `live`.
SCHEDULE = {"HOME_AT": 10, "LOCK_AT": 12, "UNLOCK_AT": 31, "KILL_AT": 49, "RELAUNCH_AT": 50, "END_AT": 54,
            "DONE_AT": 74}
# The proxy's outages, seconds after the app's first connection (about when `live` shows): the second falls while
# the phone is locked; the third spans the clip's end, the kill, the relaunch and the end tap.
OUTAGES = [(5.0, 8.0), (18.0, 22.0), (36.0, 62.0)]
COPY_AT = 42.0          # proxy seconds: the phone's file is copied mid-way through the last outage
RECONNECT_GRACE_S = 4.0
STALL_S = 3.0


def main() -> None:
    with IosRun(CHECK) as run:
        clip = run.dir / "a1-marked.wav"
        write_marked(clip, CLIP_S)
        n_blocks = int(CLIP_S / BLOCK_S)
        home = run.home("a1")
        env = check_env(home)
        steer = {f"CHECK_{k}": v for k, v in SCHEDULE.items()}
        with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as srv:
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            with FlakyProxy(port, OUTAGES) as proxy, Sampler(home) as sampler, \
                    PhoneWatch(run, home, copy_when=lambda now: proxy.t0 is not None and now >= proxy.t0 + COPY_AT) \
                    as phone_watch:
                ui = run.ui_test("A1PhoneAudio", "testRecordingSurvivesDropoutsAndLock",
                                 app_env(proxy.ws, clip, **steer), timeout=SCHEDULE["DONE_AT"] + 150)
                windows = proxy.windows()
        for t, text in proxy.log:
            if "refused" not in text:
                print(f"  proxy {local(t)[11:23]} {text}")

        if not ui.ok:
            fail(f"the UI test failed: {ui.why()}")
        sessions = sorted(home.glob("*/sessions/*/*/session.json"))
        if len(sessions) != 1:
            fail(f"the server holds {len(sessions)} sessions; the relaunch must resume the killed one, not start "
                 "another")
        d = find_session(home)
        sid = session_meta(d)["session_id"]

        # The schedule itself (the harness's, not the app's).
        locked, back = ui.at("locked"), ui.at("unlocking")
        killed, end_tap = ui.at("killed"), ui.at("end", "start")
        if back - locked < 15:
            fail(f"the phone was locked {back - locked:.1f} s, under 15 s (harness schedule)")
        if len(windows) != len(OUTAGES) or not any(locked < a and b < back for a, b in windows):
            fail("harness schedule slipped: no outage inside the lock")
        last_a, last_b = windows[-1]
        copied = phone_watch.copy[0] if phone_watch.copy else None
        if not (last_a < killed < end_tap < last_b) or copied is None or not last_a < copied < killed:
            fail(f"harness schedule slipped: the last outage {local(last_a)[11:19]} to {local(last_b)[11:19]} must "
                 f"hold the copy ({local(copied)[11:19] if copied else 'none'}), the kill ({local(killed)[11:19]}) "
                 f"and the end tap ({local(end_tap)[11:19]}); watcher error {phone_watch.error}")

        # The app came back after every outage.
        for i, (_a, b) in enumerate(windows):
            nxt = windows[i + 1][0] if i + 1 < len(windows) else float("inf")
            if not any(text == "accepted" and b <= t < nxt for t, text in proxy.log):
                fail(f"the app did not reconnect after outage {i + 1} (ended {local(b)[11:19]}; it must retry "
                     "and resume)")
        ended_by_app(d, end_tap)
        stops = events(d, "stopped")
        stop_at = ts(stops[0]["at"])
        if stop_at < last_b:
            fail(f"the session stopped at {stops[0]['at']}, while the link was still down (the end must wait for "
                 "the link and the last ack)")

        # The phone's own file is the source, whole.
        phone = phone_recording(run, sid)
        phone_s = len(phone) / 2 / RATE
        held, silences = blocks(decode(phone))
        if held != list(range(n_blocks)) or silences:
            fail(f"the phone's file holds source blocks {describe(held)} (want 0-{n_blocks - 1}, once each, in order)"
                 + (f", silent from {silences[0].start:.1f} s" if silences else "") + "; audio was lost or replaced")
        if abs(phone_s - CLIP_S) > 0.5:
            fail(f"the phone's file holds {phone_s:.2f} s of a {CLIP_S:.0f} s clip (played more than once or "
                 "padded)")

        # The server's copy equals the phone's.
        stored = (d / "audio.pcm").read_bytes() if (d / "audio.pcm").exists() else b""
        gap_samples = sum(int(e["to_sample"]) - int(e["from_sample"]) for e in events(d, "gap"))
        if gap_samples > GAP_MAX_FRACTION * len(phone) / 2:
            fail(f"the server logged gaps of {gap_samples} samples, over {GAP_MAX_FRACTION:.0%} of the stream")
        problem = audio_heard(stored, phone, events(d))   # (w16) PCM sample for sample; Opus block by block
        if problem:
            fail(f"server vs phone: {problem}")
        reconnects = events(d, "reconnect")
        if len(reconnects) < 3:
            fail(f"the server logged {len(reconnects)} reconnects after {len(windows)} outages (the app must `resume`)")

        # Local first: the phone's file grows while the link is down, and is on disk before the link returns.
        for i, (a, b) in enumerate(windows[:2]):
            grew = phone_watch.at(b) - phone_watch.at(a + 0.5)
            if grew < (b - a - 2.0) * RATE:
                fail(f"during outage {i + 1} ({b - a:.0f} s) the phone's file grew {grew / RATE:.1f} s: the phone "
                     "must record while the link is down")
        t_copy, prefix = phone_watch.copy
        before_kill = [(t, n) for t, n in phone_watch.rows if t < killed]
        t0_hi = t0_bound(before_kill, lambda n: n / RATE)
        prefix_held, prefix_silences = blocks(decode(prefix))
        k = len(prefix_held)
        if prefix_held != list(range(k)) or prefix_silences:
            fail(f"mid-outage the phone's file held blocks {describe(prefix_held)}: not the source from its start")
        if t0_hi is None or k * BLOCK_S < min(CLIP_S, t_copy - t0_hi) - 1.5:
            fail(f"mid-outage ({local(t_copy)[11:19]}) the phone's file held {k * BLOCK_S:.1f} s; the input had "
                 f"played about {t_copy - (t0_hi or t_copy):.1f} s: the phone must keep its recording on disk")

        # No stall while backgrounded or locked.
        grew = sampler.at(back) - sampler.at(locked)
        need = (back - locked - STALL_S) * RATE
        if grew < need:
            fail(f"while locked ({back - locked:.0f} s) the server stored {grew / RATE:.1f} s of audio, under "
                 f"{need / RATE:.1f} s: capture or upload stalled")
        excused = [(a - 0.5, b + RECONNECT_GRACE_S) for a, b in windows]
        stalls = sampler.stalls(ui.at("home"), back, excused, STALL_S)
        if stalls:
            fail(f"the server's audio stood still for {STALL_S:.0f} s from {local(stalls[0])} while the app was "
                 "backgrounded or locked (outside any outage)")

        print(f"session {sid}: phone {phone_s:.2f} s = source blocks 0-{n_blocks - 1}; server equal; gaps "
              f"{gap_samples} samples; reconnects {len(reconnects)}; locked {back - locked:.0f} s; mid-outage copy "
              f"{k * BLOCK_S:.1f} s; killed {local(killed)[11:19]}, ended offline {local(end_tap)[11:19]}, stopped "
              f"{local(stop_at)[11:19]}")
        print(run.summary())
    passed(f"A1 a {CLIP_S:.0f} s marked clip through 3 outages, a {back - locked:.0f} s lock, a kill and an offline "
           "end: phone file = source, server = phone")


if __name__ == "__main__":
    main()
