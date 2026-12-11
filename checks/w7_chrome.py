"""W7 Chrome: the recording time in the top-right (PROTOCOL.md w7, seat W7 Chrome; Atin, Nov 30, 11:42 PM), *(w16,
F65)* this session's since Atin's cellular test (Dec 3, 1:53 PM: "I don't know what that time indicates"), with the
day's total named in the Menu under END SESSION (W12 Settings' spec, rows 103 and 104).

One personal session (server `--stt off --listener fake`; the app's input a generated tone): the UI test records,
pauses six seconds, records again and ends (*(w13)* End is in the Menu); taps Start for a second session, records,
kills the app and relaunches it (the second session resumes), records and pauses. At each step it reads
`record.time` (value: this session's whole recorded seconds), and in the Menu before each End `record.today` (the
day's). Then:

- every look: the label is `Recorded this session <MM:SS or H:MM:SS of the value>`; `record.state` is `off` exactly
  at the paused looks; the element's frame is the same at every look, on and off the record (nothing moves);
- it counts while recording: each stretch on the record adds about its length (at least RECORD_S - 1.5 s, at most its
  wall time + 1.5 s);
- it stands still while paused: the look six seconds into the pause reads exactly the look just after the tap;
- a new Start starts from nothing: the second session's first look is no more than what it recorded since its Start;
- a relaunch keeps it: the first look after the relaunch is at least the last look before the kill, and more only by
  what was recorded in between;
- it is what was recorded: the final look (paused) is the whole seconds of the second session's recording on the phone
  (its `audio.pcm`, s16le 16 kHz, the later written), within 1 s, and less than the time since its Start;
- the day's total: `Recorded today <as shown>`; before the first End it is the first session's time (its last look,
  more only by what was recorded since); before the last End it is every recording the app holds, within 1 s.

A run across local midnight cannot judge one day and fails asking to run again.

Run: `checks/on_atlas.sh w7_chrome.py` or `uv run --frozen python checks/w7_chrome.py` on Atlas.
Budget: about 80 s plus the build (cold on every on_atlas.sh run).
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import LOCAL_SESSIONS, IosRun, app_env, ts
from lib import check_env, fail, passed, server, write_wav

CHECK = "w7_chrome.py"
RECORD_S = 6.0
PAUSE_S = 6.0
SLACK_S = 1.5
FRAME_SLACK = 0.6
RATE = 16_000
OFF = ("off1", "off2", "final")
ORDER = ("rec1", "off1", "off2", "rec2", "start2", "rec3", "relaunch", "rec4", "final")


def shown(seconds: int) -> str:
    """The day's time as the app shows it: MM:SS under an hour, then H:MM:SS."""
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def judge(ui, recorded_s: float, second_s: float) -> list[str]:
    problems: list[str] = []
    looks = {r["when"]: r for r in ui.all("look")}
    missing = [w for w in ORDER if w not in looks or not str(looks[w].get("value", "")).isdigit()]
    if missing:
        seen = [(r["when"], r.get("value")) for r in ui.all("look")]
        return [f"no reading of record.time at {missing} (looks: {seen})"]
    v = {w: int(looks[w]["value"]) for w in ORDER}
    at = {w: ts(looks[w]["at"]) for w in ORDER}
    taps = ui.all("tap")
    tap = {t["what"]: t for t in taps if t["what"] in ("end", "start")}
    offs = [t for t in taps if t["what"] == "off"]
    ons = [t for t in taps if t["what"] == "on"]
    if len(offs) != 2 or len(ons) != 1 or set(tap) != {"end", "start"}:
        return [f"the taps were {[t['what'] for t in taps]}; want off, on, end, start, off"]

    launches = ui.all("launching")
    if len(launches) != 2:
        return [f"the app was launched {len(launches)} times; want 2 (the start and the relaunch)"]
    first, last = datetime.fromisoformat(launches[0]["at"]), datetime.fromisoformat(looks["final"]["at"])
    if first.date() != last.date():
        return [f"the run crossed local midnight ({first} to {last}): one day cannot be judged; run it again"]

    for w in ORDER:
        r = looks[w]
        want_label = f"Recorded this session {shown(v[w])}"
        if r.get("label") != want_label:
            problems.append(f"{w}: label {r.get('label')!r}; want {want_label!r}")
        want_state = "off" if w in OFF else "on"
        if r.get("state") != want_state:
            problems.append(f"{w}: record.state {r.get('state')!r}; want {want_state!r}")
        if any(abs(a - b) > FRAME_SLACK for a, b in zip(r["frame"], looks["rec1"]["frame"], strict=True)):
            problems.append(f"{w}: record.time's frame {r['frame']}; at rec1 {looks['rec1']['frame']} (nothing moves)")

    def stretch(name: str, before: str, after: str, began: float) -> None:
        gained, wall = v[after] - v[before], at[after] - began
        if not RECORD_S - SLACK_S <= gained <= wall + SLACK_S:
            problems.append(f"{name}: the day's time went {v[before]} -> {v[after]} (+{gained} s) over {wall:.1f} s on "
                            f"the record; want +{RECORD_S - SLACK_S:.1f} s to +{wall + SLACK_S:.1f} s")

    if v["rec1"] < RECORD_S:
        problems.append(f"rec1: {v['rec1']} s after {RECORD_S + 2:.0f} s on the record; it must count while recording")
    if v["off1"] - v["rec1"] > ts(offs[0]["end"]) - at["rec1"] + SLACK_S:
        problems.append(f"off1 {v['off1']} s, rec1 {v['rec1']} s: more counted than recorded before the pause")
    if v["off2"] != v["off1"]:
        problems.append(f"paused, the day's time moved {v['off1']} -> {v['off2']} s in "
                        f"{at['off2'] - at['off1']:.1f} s; it must stand still")
    stretch("back on the record", "off2", "rec2", ts(ons[0]["start"]))
    since_start = at["start2"] - ts(tap["start"]["start"]) + SLACK_S
    if not 0 <= v["start2"] <= since_start:
        problems.append(f"a new Start's time read {v['start2']} s {since_start - SLACK_S:.1f} s after its Start; want "
                        f"it from 00:00 (the session before read {v['rec2']} s)")
    stretch("the second session", "start2", "rec3", at["start2"])
    killed, relaunched = ui.need("killed", "the kill"), ui.need("relaunched", "the relaunch")
    between = ts(killed["at"]) - at["rec3"] + at["relaunch"] - ts(relaunched["at"]) + SLACK_S
    if not 0 <= v["relaunch"] - v["rec3"] <= between:
        problems.append(f"after a relaunch the session's time read {v['relaunch']} s, before the kill {v['rec3']} s; "
                        f"want it kept, more only by up to {between:.1f} s recorded in between")
    stretch("after the relaunch", "relaunch", "rec4", at["relaunch"])
    if abs(v["final"] - second_s) > 1.0:
        problems.append(f"the final reading {v['final']} s; the second session's recording holds {second_s:.2f} s")
    since = at["final"] - ts(tap["start"]["start"])
    if v["final"] > since:
        problems.append(f"the final reading {v['final']} s is more than the {since:.1f} s since the second Start: "
                        f"another session's time was counted")

    # (w16, F65) The day's total, named in the Menu.
    todays = {r["when"]: r for r in ui.all("today")}
    if any(not str(todays.get(w, {}).get("value", "")).isdigit() for w in ("today1", "today2")):
        seen = [(r["when"], r.get("value")) for r in ui.all("today")]
        return problems + [f"no reading of record.today in the Menu (looks: {seen})"]
    d = {w: int(todays[w]["value"]) for w in ("today1", "today2")}
    for w in ("today1", "today2"):
        if todays[w].get("label") != f"Recorded today {shown(d[w])}":
            problems.append(f"{w}: label {todays[w].get('label')!r}; want 'Recorded today {shown(d[w])}'")
    if not 0 <= d["today1"] - v["rec2"] <= ts(todays["today1"]["at"]) - at["rec2"] + SLACK_S:
        problems.append(f"before the first End the day's total read {d['today1']} s; the session's last look "
                        f"{v['rec2']} s, and nothing else recorded today")
    if abs(d["today2"] - recorded_s) > 1.0:
        problems.append(f"before the last End the day's total read {d['today2']} s; the phone's recordings hold "
                        f"{recorded_s:.2f} s")
    return problems


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w7-chrome-clip.wav", 150)
        home = run.home("personal")
        env = check_env(home)
        with server(env, "--stt", "off", "--listener", "fake", "--host", "127.0.0.1") as srv:
            ui = run.ui_test("W7Chrome", "testTheDaysRecordingTime",
                             app_env(srv["ws"], clip, CHECK_RECORD_S=str(RECORD_S), CHECK_PAUSE_S=str(PAUSE_S)),
                             timeout=200)
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        local = run.sim.data_container() / LOCAL_SESSIONS
        audio = sorted(local.glob("*/audio.pcm"))
        if len(audio) != 2:
            fail(f"the phone holds {len(audio)} recordings ({[p.parent.name for p in audio]}); want the two sessions")
        recorded_s = sum(p.stat().st_size // 2 for p in audio) / RATE
        second_s = max(audio, key=lambda p: p.stat().st_mtime).stat().st_size // 2 / RATE
        served = sorted(home.glob("*/sessions/*/*/session.json"))
        problems = judge(ui, recorded_s, second_s)
        if len(served) != 2:
            problems.append(f"the server holds {len(served)} sessions; want 2")
        print(run.summary())
        print("readings: " + ", ".join(f"{r['when']} {r.get('value')}" for r in ui.all("look"))
              + f"; recorded on the phone {recorded_s:.2f} s")
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8]))
    passed(f"W7 chrome: the session's recording time counted while recording, stood still through a {PAUSE_S:.0f} s "
           f"pause, began again at a new Start, kept its value across a kill and relaunch, matched the second "
           f"session's recording to the second, and never moved on screen; the Menu named the day's total, which "
           f"matched the phone's two recordings ({recorded_s:.1f} s)")


if __name__ == "__main__":
    main()
