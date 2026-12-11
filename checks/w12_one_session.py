"""W12 One session: End stops every recorder, one thumb never makes two sessions, and a launch hears nothing until
RESUME (Dec 3).

What happened: with Atlas out of reach, Atin started session A, then End and a Start came under the same thumb (End is
bottom right; "Start listening" fills the next screen), so session B began offline. When the link came back both were
named in turn; A stopped, and B streamed live for hours: no End ever reached it (`docs/research/w12-one-session.md`).
Then the Captain's ruling: "I hear nothing until he presses Start", so a launch never opens the input by itself, even
for a session the app was killed in.

Part `pair` (UI test `W12OneSession/testEndStopsEveryRecorder`). The app's file input is a tone (the room). It reaches
the server through a proxy on a port of its own (port 0, given to the app as FAMILIAR_SERVER) that refuses every
connection until the server is up: no server is reachable. The UI test starts A, taps End and at once touches End's
place again (where Start now is; *(w13)* in 0.8 End is END SESSION in the Menu, so the touch goes at Start's own
place), starts B once Start is armed again, and records B offline. Then this check
starts `familiar serve` and opens the proxy to it; the UI test waits for B to go live, lets it stream, taps End, and
stays on the start screen. Asserted:

1. Start within a second of the start screen does nothing: a touch on Start while it was held was ignored
   (`session.start` counts it), the second touch began no session, and the phone and the server hold exactly two
   sessions, A and B. *(w12, Fable F3)* A second touch that did begin a session is judged by the app's own clock (that
   session's `session.since`): begun under a second after End's tap began, it came inside the guard and fails; later,
   it may have landed after the guard and proves nothing this run, so the test ended it and touched again (each such
   session is one more on both sides, ended by the app like A). Every touch landing after the guard fails as not
   proven.
2. One recorder at a time, so none can record unseen: End ends exactly one recorder (`session.end`'s value: the
   recorders End ends) offline and live, and after End the start screen names none still recording (`session.unseen`
   0). The app's probes (`W12OneSessionProbes`) prove the rest on the app's own code: an engine no screen holds, which
   the old End did not touch, now ends with End, as does one under a stuck End or a new Start.
3. Both sessions were named in the order they began and each ended with the app's own `stop` (a `stopped` event with
   no reason), A's once the server came up and B's after the End tap.
4. No audio after End: B's audio on the server equals the phone's recording sample for sample, holds no more than
   B's Start to End took (the tone plays in real time), streamed live up to the End (within LIVE_SLACK_S), and the
   server's copy did not grow after its `stopped`.
5. The live screen shows when its session began: `session.since` reads `SINCE <h:mm AM/PM>` of B's Start tap in the
   phone's zone (CHECK_APP_TZ), and its value is that moment.

Part `launch` (UI test `W12OneSession/testLaunchHearsNothingUntilResume`, the same simulator, a server up from the
start): Start C, record, kill the app, relaunch it (no FAMILIAR_AUTOSTART or FAMILIAR_RESET); hold; RESUME; record;
kill and relaunch again; hold; END. Asserted:

6. Each relaunch shows the session left open (`session.resume` and `session.end`, `leftopen.since` reading C's Start,
   no live screen), and while it shows nothing is heard: the phone's recording and the server's copy stay the same
   sample count, and the app opens no link (no `reconnect` on the server between the kill and the tap).
7. RESUME goes on with the same session: one session on the server, a `reconnect` after the tap, and more audio.
8. END ends it with the input never opened: the phone's recording is the same length after END as before it (the
   room plays on, so an open input would have grown it), the server takes all of it (sample for sample), and the
   session's one `stopped` is the app's, after END.

Part `end` *(w12)* (UI test `W12OneSession/testTheServerEndsASession`; review of 025c6ec, repair 1: a server stop
stranded the audio the phone had not sent). The app reaches a server up from the start through a proxy that can hold
back what the phone sends while what the server sends still reaches it. The test starts D and records; the check
holds the phone's bytes back for HELD_S, asks End from the server (`POST /sessions/<id>/stop` on loopback, the route
`familiar stop` takes), and lets the bytes go a moment after the start screen shows. The test then starts E, records,
and kills the app; the check asks End while the phone is away; the test relaunches and taps RESUME. Asserted:

9. The stop route took D as a producer that ends when asked (200 `stopped` or 202 `ending`, no audio left on the
   phone), and the phone ended D at once: its recording last grew within PROMPT_S of the request, its End was on its
   disk (at every sample it holds) while at least a second of it was still unsent, and the start screen showed within
   SCREEN_S, before the held audio was let go.
10. After the link passed again, D on the server equals the phone's recording sample for sample, and D is stopped
    from the server (`end_asked` kept, the last `stopped` with reason `stopped from the server`).
11. E's End was asked while its phone was away (202 `asked`), and RESUME ended E at once: the start screen within
    SCREEN_S of the tap, and nothing taken after the app took `end`. By the phone's own clock (session.json `clock`),
    its last sample was captured no later than SLACK_S after the start screen showed (the app shows it only once it
    has taken `end` and closed the input); its End holds every sample on the phone; and its recording did not grow
    in the quiet after. (Judged by the app's clock, not by when the server sent `end`: on a loaded simulator the
    relaunched app once took its first messages 1.3 s after they were sent, and the audio of that wait was held and
    kept inside the End, as the contract asks.)
12. E on the server equals the phone's recording sample for sample, and E is stopped from the server.

Run: `checks/on_atlas.sh w12_one_session.py [pair|launch|end]` (all three by default) or `uv run --frozen python
checks/w12_one_session.py` on Atlas. Budget: about 210 s plus the build, within the harness's one 270 s deadline.
"""
import contextlib
import datetime as dt
import json
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from ios import (
    LOCAL_SESSIONS,
    FlakyProxy,
    IosRun,
    UiTest,
    app_env,
    events,
    local,
    phone_recording,
    session_meta,
    ts,
)
from lib import RATE, audio_heard, check_env, fail, passed, server, write_wav

CHECK = "w12_one_session.py"
APP_TZ = "America/Los_Angeles"
STEER = {"A_SECONDS": 3, "B_SECONDS": 4, "LIVE_TIMEOUT": 45, "LIVE_SECONDS": 4, "AFTER_SECONDS": 4, "C_SECONDS": 3,
         "HOLD_SECONDS": 4, "TOUCHES": 3, "D_SECONDS": 3, "E_SECONDS": 3, "AWAY_SECONDS": 4, "ASK_TIMEOUT": 40}
SLACK_S = 0.5          # audio may run this far past a tap's moments (the input's last buffer)
LIVE_SLACK_S = 2.0     # B's audio reaches within this of the End tap: it streamed live up to it
SETTLE_S = 1.0         # after a relaunch reports, what was in flight before the kill has landed
GUARD_S = 1.0          # (w12) the app's start guard (AppModel.startGuard)
HELD_S = 3.0           # (w12) D's audio held back before End is asked
HOLD_AFTER_S = 1.0     # (w12) the hold lasts this long past the start screen (under 10 s in all: the pong wait)
PROMPT_S = 1.0         # (w12) the input closes within this of the server's End
SCREEN_S = 3.0         # (w12) the start screen within this of the server's End
STOP_TIMEOUT_S = 90.0  # (w12) the stop route waits up to its STOP_WAIT (60 s) for the phone's stop
SERVER_STOP = "stopped from the server"


def sizes(home: Path) -> dict[str, int]:
    """Each server session's stored samples now, by session id."""
    out = {}
    for meta in home.glob("*/sessions/*/*/session.json"):
        audio = meta.parent / "audio.pcm"
        out[meta.parent.name] = audio.stat().st_size // 2 if audio.exists() else 0
    return out


def since_words(tap: dict, zone: ZoneInfo) -> set[str]:
    """What `SINCE` reads for a tap: its minute at the tap's start or end."""
    return {f"SINCE {dt.datetime.fromtimestamp(ts(tap[k]), zone).strftime('%-I:%M %p')}" for k in ("start", "end")}


def steer_env() -> dict[str, str]:
    env = {f"CHECK_{k}": str(v) for k, v in STEER.items()}
    env["CHECK_APP_TZ"] = APP_TZ
    env["FAMILIAR_WORDS"] = "off"
    return env


def part_pair(run: IosRun, clip: Path) -> str:
    home = run.home("w12-pair")
    env = check_env(home)
    # Nothing listens on this port: until the server is up, the proxy's upstream refuses every connection.
    dead = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dead.bind(("127.0.0.1", 0))
    samples: list[tuple[float, dict[str, int]]] = []
    up: dict[str, float] = {}

    with contextlib.ExitStack() as stack:
        proxy = stack.enter_context(FlakyProxy(dead.getsockname()[1], []))

        def during(ui: UiTest) -> None:
            while ui.running() and not any(k == "offline_pair" for k, _ in ui.checks):
                time.sleep(0.1)
            if not ui.running():
                return
            srv = stack.enter_context(server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1"))
            proxy.target = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            up["at"] = time.time()
            print(f"server up at {local(up['at'])[11:23]}: the proxy now passes to it")
            while ui.running():
                samples.append((time.time(), sizes(home)))
                time.sleep(0.2)
            samples.append((time.time(), sizes(home)))

        ui = run.ui_test("W12OneSession", "testEndStopsEveryRecorder",
                         app_env(proxy.ws, clip, autostart=False, **steer_env()), timeout=150, during=during)
    dead.close()
    refused = sum(1 for _, text in proxy.log if "refused" in text)
    print(f"  proxy refused {refused} connection(s) while no server was up")

    if not ui.ok:
        fail(f"pair: the UI test failed: {ui.why()}")
    if "at" not in up:
        fail("pair: the UI test never reported `offline_pair`: the server was never brought up")

    # 1. The guard: a touch on Start while held was ignored, and the second touch began no session. (w12, F3) One that
    # began a session is judged by the app's own clock: inside the guard it fails; later, it proved nothing and was
    # tried again.
    ends, seconds, afters = ui.all("end_a"), ui.all("second_touch"), ui.all("after_second")
    if not ends or not (len(ends) == len(seconds) == len(afters)):
        fail(f"the UI test reported {len(ends)} End taps, {len(seconds)} second touches, {len(afters)} screens after")
    late = []
    for n, (end, touch, seen) in enumerate(zip(ends, seconds, afters, strict=True), 1):
        if not seen.get("live"):
            continue
        gap = ts(touch["start"]) - ts(end["end"])
        began = seen.get("since_at") or "<none>"
        after_end = ts(began) - ts(end["start"]) if began != "<none>" else None
        if after_end is None or after_end < GUARD_S:
            when = "with no Start time on screen" if after_end is None else f"{after_end:.2f} s after the End tap began"
            fail(f"the second touch at Start's place ({n}), {gap:.2f} s after End, began a new session {when} by the "
                 f"app's clock, inside the guard (the Dec 3 path)")
        late.append(f"{n}: {after_end:.2f} s")
    if afters[-1].get("live"):
        fail(f"not proven this run: each of {len(afters)} second touches began a session after the guard by the app's "
             f"clock ({', '.join(late)})")
    if late:
        print(f"  second touches after the guard by the app's clock, not proof, tried again: {', '.join(late)}")
    end_a, second, after = ends[-1], seconds[-1], afters[-1]
    gap = ts(second["start"]) - ts(end_a["end"])
    quick = ui.get("quick_start")
    held = (quick["value"] if quick else after["start"]).lower()
    ignored = int(held.split(",")[1].split()[0]) if "," in held else 0
    if ignored < 1:
        fail(f"no touch on Start landed while it was held (session.start {held!r}; second touch {gap:.2f} s after "
             f"End, quick tap {quick}): Start within a second of the start screen was not proved on this run")
    want = 2 + len(late)
    sessions = sorted(home.glob("*/sessions/*/*/session.json"))
    if len(sessions) != want:
        fail(f"the server holds {len(sessions)} sessions; want {want} (A, {len(late)} begun after the guard, and B): "
             f"{[p.parent.name for p in sessions]}")
    metas = sorted((session_meta(p.parent) for p in sessions), key=lambda m: ts(m["started_at"]))
    dirs = [next(p.parent for p in sessions if p.parent.name == m["session_id"]) for m in metas]
    a_dir, b_dir = dirs[0], dirs[-1]
    start_a = ui.need("start_a", "A's Start tap")
    start_b = quick if quick and quick.get("live") else ui.need("start_b", "B's Start tap")
    local_dirs = list((run.sim.data_container() / LOCAL_SESSIONS).iterdir())
    if len(local_dirs) != want:
        fail(f"the phone holds {len(local_dirs)} recordings; want {want}: {[d.name for d in local_dirs]}")

    # 2. One recorder at a time.
    for key in ("offline_pair", "live_b"):
        recorders = ui.need(key, "what End ends")["recorders"]
        if recorders != "1":
            fail(f"at `{key}` End would end {recorders} recorders; want 1 (B alone)")
    for key in ("after_end", "quiet"):
        unseen = ui.need(key, "recorders the start screen names")["unseen"]
        if unseen != "0":
            fail(f"at `{key}` the start screen names {unseen} sessions still recording; want 0")

    # 3. Named in order, each ended by the app.
    tap_end = ui.need("end", "B's End tap")
    ended = [("A", a_dir, up["at"])] + [(f"A{n}", d, up["at"]) for n, d in enumerate(dirs[1:-1], 2)]
    for name, d, after_t in ended + [("B", b_dir, ts(tap_end["start"]))]:
        stops = events(d, "stopped")
        if len(stops) != 1 or stops[0].get("reason"):
            fail(f"{name} ({d.name}) was not ended by the app's own stop: stopped events {stops}")
        if ts(stops[0]["at"]) < after_t:
            fail(f"{name} stopped at {stops[0]['at']}, before {local(after_t)}")
    if ts(metas[0]["started_at"]) < up["at"] or ts(metas[1]["started_at"]) < ts(metas[0]["started_at"]):
        fail(f"the sessions were not named in order after the server came up: {[m['started_at'] for m in metas]}")

    # 4. No audio after End.
    stored = (b_dir / "audio.pcm").read_bytes()
    phone = phone_recording(run, b_dir.name)
    if problem := audio_heard(stored, phone, events(b_dir)):   # (w16) PCM sample for sample; Opus block by block
        fail(f"B on the server ({len(stored) // 2} samples) is not the phone's recording ({len(phone) // 2}): "
             f"{problem}")
    b_s = len(stored) / 2 / RATE
    took = ts(tap_end["end"]) - ts(start_b["start"])
    if b_s > took + SLACK_S:
        fail(f"B holds {b_s:.2f} s of audio, more than its Start to End took ({took:.2f} s): audio after End")
    reach = ts(tap_end["start"]) - ts(start_b["end"])
    if b_s < reach - LIVE_SLACK_S:
        fail(f"B holds {b_s:.2f} s, short of the {reach:.2f} s from its Start to the End tap: it was not live")
    b_stop = ts(events(b_dir, "stopped")[0]["at"])
    later = [(t, s.get(b_dir.name, 0)) for t, s in samples if t > b_stop + 0.5]
    if not later:
        fail("no sample of the server's copy after B's stop: the check cannot say nothing more arrived")
    grew = [(local(t)[11:23], n) for t, n in later if n != len(stored) // 2]
    if grew:
        fail(f"B's audio on the server changed after its stop ({len(stored) // 2} samples): {grew[:4]}")
    a_s = (a_dir / "audio.pcm").stat().st_size / 2 / RATE
    a_took = ts(ends[0]["end"]) - ts(start_a["start"])
    if a_s > a_took + SLACK_S:
        fail(f"A holds {a_s:.2f} s of audio, more than its Start to End took ({a_took:.2f} s)")

    # 5. The live screen says when its session began.
    zone = ZoneInfo(APP_TZ)
    shown = ui.need("live_b", "B's live screen")
    want = since_words(start_b, zone)
    if shown["since"] not in want:
        fail(f"B's live screen reads {shown['since']!r}; want {' or '.join(sorted(want))} (B's Start tap)")
    began = ts(shown["since_at"])
    if not ts(start_b["start"]) - 0.5 <= began <= ts(start_b["end"]) + 0.5:
        fail(f"`session.since` says {shown['since_at']}, not B's Start tap ({start_b['start']})")

    print(f"pair: A {a_dir.name} {a_s:.1f} s, stopped by the app once the server came up; B {b_dir.name} {b_s:.1f} s "
          f"of {took:.1f} s from Start to End, equal to the phone's, unchanged in {len(later)} samples after its stop; "
          f"guard {held!r} (second touch {gap:.2f} s after End); B read {shown['since']!r}")
    return f"a Start within a second of End was ignored, End ended the one recorder, A and B stopped by the app, " \
           f"nothing arrived after End, B said {shown['since']!r}"


def part_launch(run: IosRun, clip: Path) -> str:
    home = run.home("w12-launch")
    env = check_env(home)
    samples: list[tuple[float, int, int]] = []   # (time, server samples, phone samples)
    container: list[Path] = []                     # the app's data folder, read once (simctl is slow)

    def phone_samples(sid: str) -> int:
        if not container:
            container.append(run.sim.data_container() / "Library/Application Support/Familiar/sessions")
        with contextlib.suppress(OSError):
            return (container[0] / sid / "audio.pcm").stat().st_size // 2
        return -1

    with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as srv:
        def during(ui: UiTest) -> None:
            while ui.running():
                found = sizes(home)
                if len(found) == 1:
                    sid, n = next(iter(found.items()))
                    samples.append((time.time(), n, phone_samples(sid)))
                time.sleep(0.2)

        ui = run.ui_test("W12OneSession", "testLaunchHearsNothingUntilResume",
                         app_env(srv["ws"], clip, autostart=False, **steer_env()), timeout=150, during=during)
    if not ui.ok:
        fail(f"launch: the UI test failed: {ui.why()}")
    sessions = sorted(home.glob("*/sessions/*/*/session.json"))
    if len(sessions) != 1:
        fail(f"launch: the server holds {len(sessions)} sessions; RESUME and END must go on with C alone")
    c = sessions[0].parent
    zone = ZoneInfo(APP_TZ)
    start_c = ui.need("start_c", "C's Start tap")
    kills = [ts(k["at"]) for k in ui.all("killed")]
    if len(kills) != 2:
        fail(f"launch: the UI test reported {len(kills)} kills; want 2")
    reconnects = [ts(e["at"]) for e in events(c, "reconnect")]

    def held(name: str, relaunched: str, killed: float, tap: dict) -> int:
        """6: the session left open shows, and from the relaunch to the tap nothing is heard; its sample count."""
        shown = ui.need(name, "the screen of the session left open")
        if not shown["shown"] or not shown["end"] or shown["live"]:
            fail(f"{name}: the relaunch showed {shown}; want `session.resume` and `session.end`, no live screen")
        began = {w.removeprefix("SINCE ") for w in since_words(start_c, zone)}   # its label says Began
        if shown["since"] not in began:
            fail(f"{name}: the session left open reads {shown['since']!r}; want "
                 f"{' or '.join(sorted(began))} (C's Start)")
        if float(shown["recorded"] or 0) <= 0:
            fail(f"{name}: the session left open says it holds {shown['recorded']} s")
        a, b = ts(ui.need(relaunched, "the relaunch")["at"]) + SETTLE_S, ts(tap["start"])
        window = [(t, s, p) for t, s, p in samples if a <= t <= b]
        if len(window) < 5:
            fail(f"{name}: only {len(window)} samples between the relaunch and the tap; cannot say nothing was heard")
        servers, phones = {s for _, s, _ in window}, {p for _, _, p in window}
        if len(servers) != 1 or len(phones) != 1:
            fail(f"{name}: while the session left open showed, the server's copy read {sorted(servers)} and the "
                 f"phone's {sorted(phones)} samples: something was heard before a key was tapped")
        early = [local(t)[11:23] for t in reconnects if killed < t < b]
        if early:
            fail(f"{name}: the app reconnected at {early}, after the kill and before the tap: it opened a link itself")
        return phones.pop()

    # 6 and 7: RESUME.
    resume = ui.need("resume", "the RESUME tap")
    phone_1 = held("left_open", "relaunched", kills[0], resume)
    if not any(t > ts(resume["start"]) for t in reconnects):
        fail("RESUME did not go on with the same session: no `reconnect` after the tap")
    before_kill = [p for t, _, p in samples if ts(resume["end"]) < t < kills[1]]
    if not before_kill or max(before_kill) <= phone_1:
        fail(f"RESUME recorded nothing: the phone's recording stayed at {phone_1} samples")

    # 6 and 8: END.
    end_left = ui.need("end_left", "the END tap")
    phone_2 = held("left_open_2", "relaunched_2", kills[1], end_left)
    stored = (c / "audio.pcm").read_bytes()
    phone = phone_recording(run, c.name)
    if len(phone) // 2 != phone_2:
        fail(f"after END the phone's recording holds {len(phone) // 2} samples, {phone_2} before it: the input opened")
    if problem := audio_heard(stored, phone, events(c)):   # (w16) PCM sample for sample; Opus block by block
        fail(f"C on the server ({len(stored) // 2} samples) is not the phone's recording ({len(phone) // 2}): "
             f"{problem}")
    stops = events(c, "stopped")
    if len(stops) != 1 or stops[0].get("reason") or ts(stops[0]["at"]) < ts(end_left["start"]):
        fail(f"C was not ended by the app's own stop after END: stopped events {stops}")
    print(f"launch: C {c.name} {len(stored) / 2 / RATE:.1f} s; held at {phone_1} then {phone_2} phone samples while "
          f"left open; {len(reconnects)} reconnect(s), none before a key")
    return "a relaunch heard nothing until RESUME, which went on with the same session, and END ended it with the " \
           "input never opened"


class HoldProxy(FlakyProxy):
    """The harness's proxy with no outages, able to hold back what the phone sends: while `hold` is set nothing more
    is read from the phone, so its audio waits unsent (in its socket, then in its file) while what the server sends
    still reaches it. Held for under 10 s: the server's heartbeat (20 s) waits half that for a pong."""

    def __init__(self, target_port: int):
        super().__init__(target_port, [])
        self.hold = threading.Event()

    def _pump(self, pair) -> None:
        try:
            while not pair.cut.is_set() and not self._stop.is_set():
                socks = [pair.upstream] if self.hold.is_set() else [pair.client, pair.upstream]
                ready, _, _ = select.select(socks, [], [], 0.05)
                for s in ready:
                    data = s.recv(65536)
                    if not data:
                        raise EOFError
                    (pair.upstream if s is pair.client else pair.client).sendall(data)
        except (OSError, EOFError, ValueError):
            pass
        finally:
            with self._lock:
                self._pairs.discard(pair)
            for s in (pair.client, pair.upstream):
                with contextlib.suppress(OSError):
                    s.close()


def ask_end(base: str, sid: str) -> dict:
    """The server's stop route on loopback (the request `familiar stop` makes), never through a proxy: when it was
    asked and answered, the HTTP status and the JSON body."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(f"{base}/sessions/{sid}/stop", data=b"", method="POST")
    at = time.time()
    try:
        with opener.open(req, timeout=STOP_TIMEOUT_S) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except OSError as e:
        return {"at": at, "answered": time.time(), "status": None, "body": {"error": repr(e)}}
    try:
        body = json.loads(raw)
    except ValueError:
        body = {"raw": raw[:200].decode(errors="replace")}
    return {"at": at, "answered": time.time(), "status": status, "body": body}


def last_growth(rows: list[tuple[float, int]]) -> float | None:
    """When a sampled count last changed: the time of the first sample showing its final value (None: it never did)."""
    out = None
    for (_, a), (t, b) in zip(rows, rows[1:], strict=False):
        if b != a:
            out = t
    return out


def server_ended(d: Path, name: str) -> None:
    """The session was ended from the server: `end_asked` kept, stopped, and its last `stopped` says so."""
    meta = session_meta(d)
    stops = events(d, "stopped")
    if not meta.get("end_asked") or not events(d, "end_asked"):
        fail(f"{name} ({d.name}): no `end_asked` in session.json and events.jsonl: {meta.get('end_asked')}")
    if meta.get("stopped_at") is None or not stops or stops[-1].get("reason") != SERVER_STOP:
        fail(f"{name} ({d.name}) is not stopped from the server: stopped_at {meta.get('stopped_at')}, stopped events "
             f"{stops}")


def part_end(run: IosRun, clip: Path) -> str:
    home = run.home("w12-end")
    env = check_env(home)
    phone: list[tuple[float, dict[str, int]]] = []   # (time, the phone's samples by session id)
    held: list[tuple[float, dict, int]] = []         # D while held: (time, its phone session.json, server samples)
    asks: dict[str, dict] = {}
    marks: dict[str, float] = {}
    container: list[Path] = []                        # the app's sessions folder, read once (simctl is slow)
    done = threading.Event()

    def sample() -> None:
        while not done.is_set():
            row = {}
            with contextlib.suppress(OSError):
                for d in container[0].iterdir():
                    with contextlib.suppress(OSError):
                        row[d.name] = (d / "audio.pcm").stat().st_size // 2
            phone.append((time.time(), row))
            done.wait(0.1)

    def series(sid: str) -> list[tuple[float, int]]:
        return [(t, row[sid]) for t, row in phone if sid in row]

    def look_held(local_d: Path, d: str) -> None:
        with contextlib.suppress(OSError, ValueError):
            held.append((time.time(), json.loads((local_d / "session.json").read_text()), sizes(home).get(d, 0)))

    with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as srv, \
            HoldProxy(int(srv["url"].rsplit(":", 1)[1])) as proxy:
        def during(ui: UiTest) -> None:
            def seen(key: str) -> bool:
                return any(k == key for k, _ in list(ui.checks))

            def wait_for(key: str) -> bool:
                while ui.running() and not seen(key):
                    time.sleep(0.05)
                return seen(key)

            # D: its audio held back, then End asked from the server.
            if not wait_for("recording_d") or len(sizes(home)) != 1:
                return
            d = next(iter(sizes(home)))
            container.append(run.sim.data_container() / LOCAL_SESSIONS)
            sampler = threading.Thread(target=sample, daemon=True)
            sampler.start()
            proxy.hold.set()
            marks["held"] = time.time()
            time.sleep(HELD_S)
            asker = threading.Thread(target=lambda: asks.update(d=ask_end(srv["url"], d)), daemon=True)
            asker.start()
            until = time.time() + SCREEN_S + 1
            while ui.running() and time.time() < until and not seen("ended_d"):
                look_held(container[0] / d, d)
                time.sleep(0.1)
            time.sleep(HOLD_AFTER_S)
            look_held(container[0] / d, d)
            marks["released"] = time.time()
            proxy.hold.clear()
            print(f"  D {d}: the phone's bytes held from {local(marks['held'])[11:23]} to "
                  f"{local(marks['released'])[11:23]}")

            # E: End asked while its phone is away; RESUME then ends it.
            if not wait_for("killed"):
                return
            others = [sid for sid in sizes(home) if sid != d]
            if len(others) != 1:
                return
            e = others[0]
            e_dir = next(home.glob(f"*/sessions/*/{e}"))
            until = time.time() + 5
            while time.time() < until and not events(e_dir, "disconnect"):
                time.sleep(0.05)
            ask_e = threading.Thread(target=lambda: asks.update(e=ask_end(srv["url"], e)), daemon=True)
            ask_e.start()
            ask_e.join(STOP_TIMEOUT_S)
            while ui.running():
                time.sleep(0.2)
            done.set()
            sampler.join(2)
            asker.join(STOP_TIMEOUT_S)

        ui = run.ui_test("W12OneSession", "testTheServerEndsASession",
                         app_env(proxy.ws, clip, autostart=False, **steer_env()), timeout=150, during=during)
    done.set()
    if not ui.ok:
        fail(f"end: the UI test failed: {ui.why()}")
    sessions = sorted(home.glob("*/sessions/*/*/session.json"))
    if len(sessions) != 2:
        fail(f"end: the server holds {len(sessions)} sessions; want 2 (D and E): {[p.parent.name for p in sessions]}")
    metas = sorted((session_meta(p.parent) for p in sessions), key=lambda m: ts(m["started_at"]))
    d_dir, e_dir = (next(p.parent for p in sessions if p.parent.name == m["session_id"]) for m in metas)

    # 9. D ended at once while its audio was held back.
    ask = asks.get("d")
    if not ask:
        fail("end: End was never asked for D")
    state = ask["body"].get("state")
    if ask["status"] not in (200, 202) or state not in ("stopped", "ending") or ask["body"].get("audio_left_on_phone"):
        fail(f"end: the stop route answered D {ask['status']} {ask['body']}; want 200 `stopped` or 202 `ending`, a "
             f"producer that ends when asked (the app's hello carries `accepts_end`)")
    last = last_growth(series(d_dir.name))
    if last is None or last > ask["at"] + PROMPT_S:
        fail(f"end: D's recording on the phone last grew at {local(last or 0)[11:23]}, End asked at "
             f"{local(ask['at'])[11:23]}: the input did not close within {PROMPT_S} s")
    kept = [(t, m, n) for t, m, n in held if m.get("end_sample") is not None and t < marks["released"]]
    if not kept:
        fail(f"end: D's End was not on the phone's disk before its held audio was let go: {held[-1:]}")
    _, meta_kept, server_then = kept[-1]
    end_sample = meta_kept["end_sample"]
    unsent = end_sample - server_then
    if unsent < RATE:
        fail(f"end: when D's End was kept the server held {server_then} of its {end_sample} samples, under a second "
             f"unsent: the check did not prove that audio held back is sent after End")
    shown = ui.need("ended_d", "the start screen after the server's End")
    after_ask = ts(shown["at"]) - ask["at"]
    if not shown["start_shown"] or after_ask > SCREEN_S or ts(shown["at"]) > marks["released"]:
        fail(f"end: the start screen showed {after_ask:.2f} s after End was asked ({shown}); want within {SCREEN_S} s, "
             f"before the held audio was let go")

    # 10. D's held audio reached the server.
    stored = (d_dir / "audio.pcm").read_bytes()
    phone_d = phone_recording(run, d_dir.name)
    if len(phone_d) // 2 != end_sample:
        fail(f"end: D's recording on the phone holds {len(phone_d) // 2} samples, its End {end_sample}")
    if problem := audio_heard(stored, phone_d, events(d_dir)):   # (w16) PCM sample for sample; Opus block by block
        fail(f"end: D on the server ({len(stored) // 2} samples) is not the phone's recording ({len(phone_d) // 2}): "
             f"{problem}")
    server_ended(d_dir, "D")

    # 11. E: End asked while its phone was away; RESUME ended it at once, nothing recorded after.
    ask_e = asks.get("e")
    relaunched = ts(ui.need("relaunched_e", "E's relaunch")["at"])
    if not ask_e or ask_e["status"] != 202 or ask_e["body"].get("state") != "asked" or ask_e["answered"] > relaunched:
        fail(f"end: E's End was not asked while its phone was away, before the relaunch: {ask_e}")
    resume = ui.need("resume_e", "the RESUME tap")
    shown_e = ui.need("ended_e", "the start screen after RESUME")
    after_tap = ts(shown_e["at"]) - ts(resume["end"])
    if not shown_e["start_shown"] or after_tap > SCREEN_S:
        fail(f"end: RESUME on E showed the start screen {after_tap:.2f} s after the tap ({shown_e}); want within "
             f"{SCREEN_S} s")
    back = [ts(x["at"]) for x in events(e_dir, "reconnect") if ts(x["at"]) > ts(resume["start"])]
    if not back:
        fail("end: RESUME never reached the server (no `reconnect` after the tap)")
    rows_e = [(t, n) for t, n in series(e_dir.name) if t >= relaunched]
    quiet = ts(ui.need("quiet_e", "the quiet after E")["at"])
    if not rows_e or rows_e[-1][0] < quiet - 0.5:
        fail("end: no sample of E's recording on the phone near the end of the quiet: cannot say nothing was recorded")
    took = ts(shown_e["at"])                                  # the app had taken `end` by then
    last_e = last_growth(rows_e)
    if last_e is not None and last_e > took + SCREEN_S:
        fail(f"end: E's recording on the phone grew at {local(last_e)[11:23]}, {last_e - took:.2f} s after the start "
             f"screen showed: the input was still taking audio")
    local_e = json.loads((run.local_session(e_dir.name) / "session.json").read_text())
    samples_e = (run.local_session(e_dir.name) / "audio.pcm").stat().st_size // 2
    if local_e.get("end_sample") != samples_e:
        fail(f"end: E's End on the phone is {local_e.get('end_sample')}, its recording {samples_e} samples: audio "
             f"outside the End")
    runs = [r for r in local_e.get("clock") or [] if r["at"] >= relaunched]
    taken = runs[-1]["at"] + (samples_e - runs[-1]["sample"]) / RATE if runs else None
    if taken is not None and taken > took + SLACK_S:
        fail(f"end: E's recording holds audio captured until {local(taken)[11:23]}, after the app took `end` (its "
             f"start screen at {local(took)[11:23]}): audio after End")
    since_relaunch = samples_e - runs[0]["sample"] if runs else 0

    # 12. E reached the server whole.
    stored_e = (e_dir / "audio.pcm").read_bytes()
    phone_e = phone_recording(run, e_dir.name)
    if problem := audio_heard(stored_e, phone_e, events(e_dir)):   # (w16) PCM sample for sample; Opus by block
        fail(f"end: E on the server ({len(stored_e) // 2} samples) is not the phone's recording ({len(phone_e) // 2}): "
             f"{problem}")
    server_ended(e_dir, "E")
    print(f"end: D {d_dir.name} {len(stored) / 2 / RATE:.1f} s, {unsent / RATE:.1f} s unsent at End ({ask['status']} "
          f"{state}); input closed {last - ask['at']:.2f} s and start screen {after_ask:.2f} s after End was asked; "
          f"E {e_dir.name} {len(stored_e) / 2 / RATE:.1f} s, asked while away, RESUME ended it {after_tap:.2f} s "
          f"after the tap ({took - back[0]:.2f} s after RESUME reached the server), {since_relaunch / RATE:.2f} s "
          f"captured after the relaunch, all before `end` and inside the End")
    return (f"the server's End closed D's input {last - ask['at']:.2f} s after it was asked and {unsent / RATE:.1f} s "
            f"held back reached the server, equal to the phone's; asked while away, RESUME ended E at once")


def main() -> None:
    parts = sys.argv[1:] or ["pair", "launch", "end"]
    unknown = [p for p in parts if p not in ("pair", "launch", "end")]
    if unknown:
        fail(f"unknown part {unknown}; parts: pair, launch, end")
    verdicts = []
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w12-room.wav", 240)
        if "pair" in parts:
            verdicts.append(part_pair(run, clip))
        if "launch" in parts:
            verdicts.append(part_launch(run, clip))
        if "end" in parts:
            verdicts.append(part_end(run, clip))
        print(run.summary())
    passed("W12 one session: " + "; ".join(verdicts))


if __name__ == "__main__":
    main()
