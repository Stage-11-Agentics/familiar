"""W15 Rules on the phone: the conference's rules for agents (PROTOCOL.md, w15): an agent leaves any session whose
speaker asks for no AIs, and shows its badge whenever it is active.

The phone's own words come from a scripted relay this check runs (the app's check seam FAMILIAR_WORDS=relay:...; the
same wire as `ios/words-relay`): on its first run it says REQUEST LEAVE_AFTER_S after the first chunk, and nothing on
any other run. The server is `familiar serve --stt fake --listener off` (its lines never hold a request, so every
card here is the phone's), with a people file whose one talk runs from 10 minutes ago to TALK_AHEAD_MIN minutes
ahead (Pacific, the conference's clock). Four UI tests on one simulator, in the order 1, 2, 4, 3 (3 leaves its session
open, so it runs last). *(the Familiar Captain, Dec 3, 8:29 AM,
relaying Atin: "keep it as a normal recording for everything prior to that")* Nothing is sealed or struck; THEY ASKED
and FALSE ALARM are one key, BACK ON THE RECORD, which asks first before the talk's scheduled end. *(Atin, Dec 3,
9:16 AM: "I'd rather those sorts of state change actions require user interface on a card")* A request puts one card
in the feed, `rules.card.ask1`, with LEAVE and STAY; Familiar never leaves on its own.

1. `testLeavesOnNoAIs` (FAMILIAR_BADGE=on): the day's first Start shows `badge.gate`; BADGES SHOWING sends `badge`
   `{agents: [gregorovich, phosphor], shown: true}` and the gate goes. On the record `rules.agent` reads "GregorOvich
   listening". The request heard: the card within LEAVE_S of the relay saying it (value `open`, head "No AIs · leave?
   · <time>", the words in quotes, a mono line, LEAVE and STAY), still on the record, no notice. LEAVE: `rules.noais`
   ("Off the record: a speaker asked for no AIs"), `record.state` off, `rules.left_at` "Left <time>", `rules.back`
   "Back on the record", the card `left` with "LEFT · <time> · OFF THE RECORD" in its keys' place. The server's one
   `ai_out` event, after the LEAVE tap, has reason `no_ais`, `by` `phone`, `heard` holding "no ais", `requested_at`
   when the relay said it, and `talk.until` the talk's end; no `no_ais_stay`. BACK ON THE RECORD while the talk is on
   asks (`rules.ask`), STAY OFF keeps it off with the notice and the key, and the record key asks the same.
   *(w15 with W16 Words Tap: the words' full-width tap layer opens the Transcript)* The face's keys take their own
   taps: no `transcript.view` after STAY OFF, and a tap on the face's notice (`rules.noais`) opens none either. A
   relaunch shows the session left open and *(w12, one session)* its RESUME shows the notice again, off the record,
   the key there, the card still `left`, no gate. Once the talk is over on the phone's clock, one tap on `rules.back`
   goes back on with no question: the session's only `ai_in`, after that tap, and the agent's line is back.
   Everything said before the leave stays a normal recording: the phone's kept transcript holds the lines said before
   it.
2. `testCaptureOnlyAfterStart` (the Captain, Dec 3, 12:18 AM; a relay that says nothing): launched with no session and
   no FAMILIAR_AUTOSTART, the app waits on its start screen for IDLE_S s and nothing is captured: the relay is fed no
   audio, the app keeps no session and the server opens none until the Start tap. One tap on the record key goes off
   the record (no ask, no menu, no alert or sheet; the server's `ai_out` with no reason) and one more comes back. A
   relaunch with the session open shows it left open and *(w12)* RESUME resumes it on the record (`record.time` grows,
   the same server session); after End,
   a relaunch opens on the start screen and captures nothing (no audio fed, no server event).
3. `testAsksLockedOffline` (the review of a20681e, gate 1; the server behind a proxy that refuses every connection
   for its first OUTAGE_S s; the relay says the request LOCKED_AFTER_S into the run): the app goes home and is locked
   while recording, and the relay says it while locked. The phone's own copy grew while locked before the request
   and after it too (still on the record: a card asks, nothing leaves), and its session kept no `ai_out`; brought
   back, still offline, the card is open, on the record, with no notice. STAY there answers it (`stayed`, "STAYED ·
   <time>"), still on the record. Once the link is back the server has the STAY: one `no_ais_stay` event, by phone,
   the words, `requested_at` when the relay said it; and no `ai_out`.
4. `testTheRecordKeyOnAPageAsks` (the Merge Captain's review of 49b7993, R1; the relay says the request PAGE_AFTER_S
   into the run): on the record a line typed on CHAT's page makes his own card (`card.y1`); LEAVE on the ask card; his
   own card's page, opened off the record while the talk is on, and its record key: the page closes and
   `rules.ask.yes` shows and is hittable; YES puts `record.toggle` on and *(w15 with W16 Words Tap)* opens no
   Transcript (`transcript.view` absent). The server has one `ai_out` (reason `no_ais`) and exactly one `ai_in`, after
   the YES tap.

Also: the app's bundled list (`ios/Familiar/no_ais.json`) is byte for byte the server's (`familiar/no_ais.json`).

Not proved here: the device's own recognizer (SpeechTranscriber) hearing a real voice say it (the simulator has no
speech model; W6 Words proves the recognizer on Atlas), the server's own card from the transcript or the schedule (the
server checks; the phone's reading of a `no_ais_ask` is in the probes), and the haptic (the simulator plays none).

Run: `checks/on_atlas.sh w15_phone_rules.py [--shots DIR]` (or on Atlas, `uv run --frozen python
checks/w15_phone_rules.py`). `--shots`: pictures of the simulator's screen, `w15-<name>.png`, at the card open, after
LEAVE (the card LEFT under the band's notice), at BACK ON THE RECORD's question, after RESUME (the notice), after
STAY offline (the card STAYED), and at the question the record key on a page asked. Budget: about 230 s with the
build and the simulator's boot, within the harness's one 270 s deadline (4 added about 35 s).
"""
import argparse
import datetime as dt
import json
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from ios import BUNDLE_ID, LOCAL_SESSIONS, FlakyProxy, IosRun, app_env, local, quiet_simctl, require_atlas, simctl, ts
from lib import REPO, check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w15_phone_rules.py"
ZONE = ZoneInfo("America/Los_Angeles")
REQUEST = "Before we start, no AIs in this session please."
RATE = 16_000
CARD = "rules.card.ask1"     # the session's first ask card
LEAVE_AFTER_S = 12.0         # the relay says the request this long after its first run's first chunk (both gates
#                              and the system's question are answered by then)
LEAVE_S = 3.0                # the card shows within this of the relay saying it (UI look slack included)
SHOT_PAUSE_S = 1.5           # with --shots, the UI test holds still this long at each picture
TALK_BEFORE_MIN = 10
TALK_AHEAD_MIN = 10           # room for a cold build before the first UI test
OFFER_LEAD_S = 12.0          # the relaunch's clock reads this long before the talk's end
CLIP_S = 240.0
IDLE_S = 4.0                 # the start screen's wait, before Start and after the end
RESUMED_S = 6.0              # the resumed session records this long before End
SLACK_S = 0.5                # a server or relay stamp against a UI test's tap
LOCKED_AFTER_S = 8.0         # gate 1: the relay says it this long into the run, the phone locked by then
LOCKED_S = 14.0              # gate 1: how long the UI test keeps the phone locked
OUTAGE_S = 34.0              # gate 1: the proxy refuses the server this long after the app first tries it
RELINK_S = 40.0              # gate 1: the UI test's wait for the link once unlocked
PAGE_AFTER_S = 12.0          # R1: the relay says it this long into the run, his own card typed by then


class ScriptedRelay:
    """The words relay's wire (LiveWords.swift, RelayWords): in, per chunk, an 8-byte big-endian sample index, a 4-byte
    big-endian byte count and the PCM; out, one JSON WordsEvent.Wire per line. Each connection is a run; the first run
    says REQUEST once, `after` s (LEAVE_AFTER_S) after its first chunk, as one final result at the samples it has
    reached (unless `say` is false: then it only listens)."""

    def __init__(self, say: bool = True, after: float = LEAVE_AFTER_S) -> None:
        self.say = say
        self.after = after
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.rows: list[dict] = []
        self.runs = 0
        self.lock = threading.Lock()
        self.stopped = False
        threading.Thread(target=self._accept, daemon=True).start()

    def note(self, **row) -> None:
        with self.lock:
            self.rows.append({"at": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"), **row})

    def _accept(self) -> None:
        while not self.stopped:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with self.lock:
                self.runs += 1
                run = self.runs
            threading.Thread(target=self._serve, args=(conn, run), daemon=True).start()

    def _serve(self, conn: socket.socket, run: int) -> None:
        def send(obj: dict) -> None:
            conn.sendall((json.dumps(obj) + "\n").encode())

        def read(n: int) -> bytes:
            data = b""
            while len(data) < n:
                part = conn.recv(n - len(data))
                if not part:
                    raise ConnectionError
                data += part
            return data

        first_at, said, reached = None, run != 1 or not self.say, 0
        self.note(run=run, opened=True)
        try:
            send({"status": "listening", "reason": "scripted relay"})
            while True:
                sample, count = struct.unpack(">QI", read(12))
                read(count)
                reached = sample + count // 2
                if first_at is None:
                    first_at = time.monotonic()
                    self.note(run=run, fed=sample)
                if not said and time.monotonic() - first_at >= self.after:
                    said = True
                    end = reached / 16000
                    words = REQUEST.split(" ")
                    step = 2.4 / len(words)
                    start = max(0.0, end - 2.4)
                    result = {"words": [{"text": " " + w, "start": start + i * step, "end": start + (i + 1) * step}
                                        for i, w in enumerate(words)],
                              "final": True, "start": start, "end": end}
                    send({"result": result})
                    self.note(run=run, said=REQUEST)
        except (ConnectionError, OSError, struct.error):
            pass
        finally:
            self.note(run=run, closed=True)
            conn.close()

    def close(self) -> None:
        self.stopped = True
        self.sock.close()


def people_file(folder: Path) -> tuple[Path, dt.datetime, dt.datetime]:
    """One synthetic person with one talk under way now on the conference's clock (whole minutes)."""
    now = dt.datetime.now(ZONE).replace(second=0, microsecond=0)
    start = max(now - dt.timedelta(minutes=TALK_BEFORE_MIN), now.replace(hour=0, minute=0))
    end = min(now + dt.timedelta(minutes=TALK_AHEAD_MIN), now.replace(hour=23, minute=59))
    if end <= dt.datetime.now(ZONE) + dt.timedelta(seconds=90):
        fail("setup: too close to midnight Pacific for a talk under way; run it again after midnight")
    talk = {"date": start.date().isoformat(), "start": f"{start:%H:%M}", "end": f"{end:%H:%M}",
            "title": "Tidal memory", "stage": "Stage 2"}
    path = folder / "people.json"
    path.write_text(json.dumps({"people": [{"name": "Mara Quillfeather", "slug": "mara-quillfeather",
                                            "one_line": "Studies tidal memory.", "talks": [talk]}]}))
    return path, start, end


def sessions(home: Path) -> list[Path]:
    found = [p.parent for p in home.glob("*/sessions/*/*/session.json")]
    return sorted(found, key=lambda d: json.loads((d / "session.json").read_text())["started_at"])


def judge_online(ui, relay: ScriptedRelay, session: Path, local_dir: Path | None, end: dt.datetime) -> str:
    events = read_jsonl(session / "events.jsonl")
    gate = ui.need("gate", "the badges' gate")
    after = ui.need("gate_after", "the look after the badge tap")
    if after.get("present"):
        fail("`badge.gate` stayed after BADGES SHOWING")
    badges = [e for e in events if e.get("kind") == "badge"]
    if len(badges) != 1 or badges[0].get("agents") != ["gregorovich", "phosphor"] or badges[0].get("shown") is not True:
        fail(f"want one `badge` event {{agents: [gregorovich, phosphor], shown: true}}; the server has {badges}")
    why = ui.need("notify_gate", "the look for the line of why about notifications")
    if not why.get("shown") or "lock screen" not in str(why.get("why")) or why.get("record") != "on":
        fail(f"after the badges' gate: `notify.gate` {why.get('shown')}, `notify.why` {why.get('why')!r}, record.state "
             f"{why.get('record')!r} (want the line of why, recording under it)")
    allowed = ui.need("notify_asked", "the system's question about notifications")
    if not allowed.get("asked") or allowed.get("gate"):
        fail(f"`notify.ask`: the system's question {'came' if allowed.get('asked') else 'never came'}, the line of why "
             f"{'stayed' if allowed.get('gate') else 'went'} (want the question, the line gone)")
    agent = ui.need("agent", "the look on the record")
    if agent.get("label") != "GregorOvich listening" or agent.get("record") != "on":
        fail(f"on the record `rules.agent` read {agent.get('label')!r} (record.state {agent.get('record')!r}); want "
             "'GregorOvich listening', on")

    said = next((r for r in relay.rows if r.get("said")), None)
    if said is None:
        fail(f"the relay never said the request: {relay.rows}")
    asked = ui.need("asked", f"the look once `{CARD}` showed")
    lag = ts(asked["at"]) - ts(said["at"])
    if lag > LEAVE_S:
        fail(f"`{CARD}` showed {lag:.1f} s after the relay said the request (want within {LEAVE_S:.0f} s)")
    judge_card(asked, "open", "the request heard")
    if asked.get("record") != "on" or asked.get("notice"):
        fail(f"the request heard: record.state {asked.get('record')!r}, notice {asked.get('notice')} (want still on "
             "the record, no notice: only his LEAVE leaves)")
    left = ui.need("left", "the look after LEAVE")
    judge_card(left, "left", "after LEAVE")
    if left.get("record") != "off" or left.get("notice_label") != "Off the record: a speaker asked for no AIs":
        fail(f"after LEAVE: record.state {left.get('record')!r}, notice {left.get('notice_label')!r}")
    if not str(left.get("left_at", "")).startswith("Left ") or str(left.get("back")).lower() != "back on the record":
        fail(f"after LEAVE: `rules.left_at` {left.get('left_at')!r} (want 'Left <time>'), `rules.back` "
             f"{left.get('back')!r} (want 'Back on the record')")

    outs = [e for e in events if e.get("kind") == "ai_out"]
    if len(outs) != 1:
        fail(f"want one `ai_out` event; the server has {len(outs)}: {outs}")
    out = outs[0]
    want_until = end.isoformat()
    problems = []
    if out.get("reason") != "no_ais" or out.get("by") != "phone":
        problems.append(f"reason {out.get('reason')!r} by {out.get('by')!r} (want no_ais by phone)")
    if "no ais" not in str(out.get("heard") or ""):
        problems.append(f"heard {out.get('heard')!r}")
    if not out.get("requested_at") or abs(ts(out["requested_at"]) - ts(said["at"])) > LEAVE_S:
        problems.append(f"requested_at {out.get('requested_at')!r} (the relay said it at {said['at']})")
    if (out.get("talk") or {}).get("until") != want_until:
        problems.append(f"talk {out.get('talk')!r} (want until {want_until})")
    tapped = ts(ui.need("leave", "the LEAVE tap")["start"])
    if ts(out["at"]) < tapped - SLACK_S:
        problems.append(f"at {out['at']}, before the LEAVE tap at {local(tapped)} (Familiar left on its own)")
    if problems:
        fail("the server's `ai_out`: " + "; ".join(problems))
    stays = [e for e in events if e.get("kind") in ("no_ais_stay", "no_ais_ask")]
    if stays:
        fail(f"want no `no_ais_stay` (he left) and no server card (its lines hold no request); the server has {stays}")

    ask = ui.need("ask", "BACK ON THE RECORD's question while the talk is on")
    if ask.get("label") != "A speaker asked for no AIs. Back on the record?" or ask.get("record") != "off":
        fail(f"BACK ON THE RECORD while the talk is on: `rules.ask` {ask.get('label')!r}, record.state "
             f"{ask.get('record')!r} (want the question, still off)")
    stayed = ui.need("stayed", "the look after STAY OFF")
    if stayed.get("record") != "off" or not stayed.get("notice") or not stayed.get("back") \
            or stayed.get("transcript") is not False:
        fail(f"after STAY OFF: record.state {stayed.get('record')!r}, notice {stayed.get('notice')}, key "
             f"{stayed.get('back')}, Transcript opened {stayed.get('transcript')} (want off, the notice and the key "
             "back, no Transcript: the words' tap layer must not take the face's keys)")
    key = ui.need("key_ask", "the record key's tap while the talk is on")
    if not key.get("asked") or key.get("record") != "off":
        fail(f"the record key while the talk is on: asked {key.get('asked')}, record.state {key.get('record')!r} "
             f"(want the same question, still off)")
    face = ui.need("face_tapped", "the look after a tap on the no-AIs face's notice")
    if face.get("transcript") is not False or not face.get("notice") or not face.get("back") \
            or face.get("record") != "off":
        fail(f"a tap on the no-AIs face's notice: Transcript opened {face.get('transcript')}, notice "
             f"{face.get('notice')}, key {face.get('back')}, record.state {face.get('record')!r} (want nothing opened: "
             "the face, its key and off the record as they were)")
    relaunched = ui.need("relaunched", "the look after the relaunch")
    if not relaunched.get("left_open") or not relaunched.get("notice") or relaunched.get("record") != "off" \
            or not relaunched.get("back") or relaunched.get("gate") or relaunched.get("card") != "left" \
            or not str(relaunched.get("answer", "")).startswith("LEFT · "):
        fail(f"after the relaunch: left open {relaunched.get('left_open')}, notice {relaunched.get('notice')}, "
             f"record.state {relaunched.get('record')!r}, key {relaunched.get('back')}, gate {relaunched.get('gate')}, "
             f"card {relaunched.get('card')!r} {relaunched.get('answer')!r} (want it left open, then at RESUME the "
             "notice and the key, off, no gate, the card as answered: LEFT)")
    ui.need("over", "the wait until the talk was over on the phone's clock")
    back = ui.need("back", "the tap on `rules.back` once the talk was over")
    back_on = ui.need("back_on", "the look after the tap back")
    if not back_on.get("on") or back_on.get("agent") != "GregorOvich listening" or back_on.get("notice") \
            or back_on.get("asked"):
        fail(f"after BACK ON THE RECORD once the talk was over: on {back_on.get('on')}, agent "
             f"{back_on.get('agent')!r}, notice {back_on.get('notice')}, asked {back_on.get('asked')} (want on at "
             "once, no question)")
    ins = [e for e in events if e.get("kind") == "ai_in"]
    if len(ins) != 1 or ts(ins[0]["at"]) < ts(back["start"]):
        fail(f"want one `ai_in`, after the tap back ({back['start']}); the server has {ins}")

    # (the Familiar Captain, Dec 3, 8:29 AM) Everything before the request stays a normal recording on the phone.
    if local_dir is None:
        fail("the app's own folder for the session was not found")
    kept = read_jsonl(local_dir / "transcript.jsonl") if (local_dir / "transcript.jsonl").exists() else []
    before = [r["id"] for r in kept if float(r["audio_end"]) * RATE <= int(out.get("samples") or 0)]
    if len(before) < 2:
        fail(f"the phone's kept transcript holds {len(before)} lines said before the request (sample "
             f"{out.get('samples')}): {[(r['id'], r['audio_end']) for r in kept]} (want every line before it kept, "
             "at least 2 in the clip's first seconds)")
    return (f"badge gate ({gate.get('label')!r}) then `badge`; the line of why, the system's question allowed; the "
            f"card {lag:.1f} s after the relay said it "
            f"({asked.get('text')!r}), still on the record; LEAVE, then the server's `ai_out` no_ais by phone "
            f"({out['heard']!r}, until {want_until[11:16]}) and the card {left.get('answer')!r}; BACK ON THE RECORD "
            f"and the record key asked while the talk was on and STAY OFF held; no Transcript from the face's key or "
            f"its notice; a relaunch kept it; after the talk one "
            f"tap back, the only `ai_in`; {len(before)} lines from before the leave kept on the phone")


def judge_card(look: dict, want: str, when: str) -> None:
    """The ask card in one look: its value (`open`, `left`, `stayed`); open, the head asks and both keys show; answered,
    the head no longer asks, no key shows and one line stands in their place."""
    head, keys, answer = str(look.get("head", "")), [str(k).lower() for k in look.get("keys") or []], \
        str(look.get("answer", ""))
    problems = []
    if look.get("value") != want:
        problems.append(f"value {look.get('value')!r} (want {want!r})")
    if not head.startswith("No AIs · "):
        problems.append(f"head {head!r}")
    if "no AIs" not in str(look.get("text", "")) or not look.get("line"):
        problems.append(f"text {look.get('text')!r}, line {look.get('line')!r} (want the words in quotes, a mono line)")
    if want == "open":
        if "leave?" not in head or keys != ["leave", "stay"] or answer:
            problems.append(f"head {head!r}, keys {keys}, answer {answer!r} (want 'leave?', LEAVE then STAY, no line)")
    else:
        line = {"left": "LEFT · ", "stayed": "STAYED · "}[want]
        if "leave?" in head or keys or not answer.startswith(line) \
                or (want == "left") != answer.endswith("OFF THE RECORD"):
            problems.append(f"head {head!r}, keys {keys}, answer {answer!r} (want no question, no keys, "
                            f"'{line}<time>{' · OFF THE RECORD' if want == 'left' else ''}')")
    if problems:
        fail(f"`{CARD}` {when}: " + "; ".join(problems))


def relay_rows(relay: ScriptedRelay) -> str:
    keys = ("opened", "fed", "closed")
    return "; ".join(f"run {r['run']} {next((k for k in keys if k in r), '?')} {r['at'][11:23]}" for r in relay.rows)


def judge_start(ui, relay: ScriptedRelay, before: set[Path], home: Path, run: IosRun) -> str:
    idle = ui.need("idle", "the start screen's look")
    idle_end = ui.need("idle_end", "the look after the wait on the start screen")
    if "session.start" not in idle.get("ids", []) or not idle_end.get("start_shown") or idle_end.get("record"):
        fail(f"launched with no session: ids {idle.get('ids')}, then start shown {idle_end.get('start_shown')}, "
             f"record.state {idle_end.get('record')!r} (want the start screen and no record state)")
    launches = [ts(r["at"]) for r in ui.all("launched")]
    if len(launches) != 3:
        fail(f"want 3 launches (fresh, resume, after the end); the UI test reported {len(launches)}")
    tapped = ts(ui.need("start", "the Start tap")["start"])
    fed = [ts(r["at"]) for r in relay.rows if "fed" in r]
    early = [t for t in fed if t < tapped - SLACK_S]
    if early:
        fail(f"audio was captured before Start: the relay was fed at {[local(t) for t in early]}, Start tapped at "
             f"{local(tapped)}")
    if not [t for t in fed if tapped - SLACK_S <= t < launches[1]]:
        fail(f"the relay was never fed after Start (so it proves nothing about before it): {relay_rows(relay)}")
    new = [d for d in sessions(home) if d not in before]
    if len(new) != 1:
        fail(f"want one server session from Start, resumed once; the server opened {len(new)}")
    opened = ts(json.loads((new[0] / "session.json").read_text())["started_at"])
    if opened < tapped - SLACK_S:
        fail(f"the server's session started {local(opened)}, before the Start tap at {local(tapped)}")
    root = run.sim.data_container() / "Library/Application Support/Familiar/sessions"
    kept = [json.loads(p.read_text()).get("started_at") for p in root.glob("*/session.json")]
    sooner = [k for k in kept if k and launches[0] <= ts(k) < tapped - SLACK_S]
    if sooner:
        fail(f"the app kept a session started before Start: {sooner}")

    look = ui.need("own_off_look", "the look after one tap on the record key")
    new_ids = look.get("new_ids") or []
    overlays = [i for i in new_ids if "menu" in i or i.startswith("rules.") or i.startswith("badge.")]
    if not look.get("off") or overlays or look.get("alerts") or look.get("sheets"):
        fail(f"one tap on the record key: off {look.get('off')}, new elements {new_ids}, alerts "
             f"{look.get('alerts')}, sheets {look.get('sheets')} (want off at once, nothing asked, no menu)")
    if not ui.need("own_on_look", "the look after the second tap").get("on"):
        fail("a second tap on the record key did not come back on the record")
    events = read_jsonl(new[0] / "events.jsonl")
    off_at = ts(ui.need("own_off", "the off tap")["start"])
    outs = [e for e in events if e.get("kind") == "ai_out"]
    if len(outs) != 1 or ts(outs[0]["at"]) < off_at or outs[0].get("reason") is not None:
        fail(f"want one `ai_out` with no reason after the tap at {local(off_at)}; the server has {outs}")
    ins = [e for e in events if e.get("kind") == "ai_in"]
    if len(ins) != 1 or ts(ins[0]["at"]) < ts(ui.need("own_on", "the on tap")["start"]):
        fail(f"want one `ai_in` after the second tap; the server has {ins}")

    resumed = ui.need("resumed", "the look after the relaunch with the session open")
    if not resumed.get("left_open") or not resumed.get("live") or resumed.get("record") != "on" \
            or resumed.get("start_shown"):
        fail(f"the relaunch with his session open: left open {resumed.get('left_open')}, live {resumed.get('live')}, "
             f"record.state {resumed.get('record')!r}, start shown {resumed.get('start_shown')} (want it left open, "
             f"then resumed at RESUME, on the record)")
    before_end = ui.need("before_end", "the look just before End")
    grew = float(before_end.get("time") or 0) - float(resumed.get("time") or 0)
    if before_end.get("record") != "on" or grew < 2:
        fail(f"the relaunch with his session open did not record: `record.time` {resumed.get('time')!r} then "
             f"{before_end.get('time')!r} over {RESUMED_S:.0f} s, record.state {before_end.get('record')!r}; "
             f"relay: {relay_rows(relay)}")
    after = ui.need("after_end", "the look after the relaunch once ended")
    if not after.get("start_shown") or after.get("record") or after.get("end_shown"):
        fail(f"the relaunch after End: start shown {after.get('start_shown')}, record.state {after.get('record')!r}, "
             f"End shown {after.get('end_shown')} (want the start screen, nothing recording)")
    late = [t for t in fed if t >= launches[2]]
    later = [e for e in events if ts(e["at"]) >= launches[2]]
    if late or later:
        fail(f"after End a relaunch captured: relay fed at {[local(t) for t in late]}, server events "
             f"{[e.get('kind') for e in later]}")
    return (f"nothing before Start ({IDLE_S:.0f} s on the start screen: no audio, no session), one tap off and one "
            f"on (new elements {new_ids or 'none'}), resumed after a relaunch ({grew:.0f} s recorded in "
            f"{RESUMED_S:.0f} s), and nothing after End")


class PhoneFolder:
    """Gate 1's view of the phone beside the UI test: every 0.25 s, the newest session in the app's folder (by its
    `started_at`), its recording's size and whether its metadata keeps the leave (an `ai_out` intent with reason
    no_ais) and `off_record`. Rows are (unix time, folder name, bytes, kept intent or None, off_record). The app's data
    container is looked up again every 2 s (the UI test installs the app as it starts)."""

    def __init__(self, run: IosRun) -> None:
        self.udid = run.sim.udid
        self.rows: list[tuple[float, str, int, dict | None, bool]] = []
        self.errors: list[str] = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def __enter__(self) -> "PhoneFolder":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop.set()
        self.thread.join(5)

    def _root(self) -> Path | None:
        cp = simctl("get_app_container", self.udid, BUNDLE_ID, "data", check=False)
        found = cp.stdout.strip() if cp.returncode == 0 else ""
        return Path(found) / LOCAL_SESSIONS if found else None

    def _loop(self) -> None:
        root, looked = None, 0.0
        while not self.stop.wait(0.25):
            try:
                if root is None or time.monotonic() - looked > 2:
                    root, looked = self._root() or root, time.monotonic()
                if root is not None:
                    self._look(root)
            except Exception as e:  # noqa: BLE001 - the watch keeps going; the judge names what it saw
                self.errors.append(f"{type(e).__name__}: {e}")

    def _look(self, root: Path) -> None:
        newest = None
        for meta_path in root.glob("*/session.json"):
            try:
                meta = json.loads(meta_path.read_text())
            except (OSError, ValueError):
                continue
            if newest is None or str(meta.get("started_at")) > str(newest[1].get("started_at")):
                newest = (meta_path.parent, meta)
        if newest is None:
            return
        folder, meta = newest
        audio = folder / "audio.pcm"
        try:
            size = audio.stat().st_size
        except OSError:
            size = 0
        leave = next((i for i in meta.get("intents") or [] if i.get("type") == "ai_out"), None)
        self.rows.append((time.time(), folder.name, size, leave, bool(meta.get("off_record"))))

    def describe(self) -> str:
        seen = sorted({r[1] for r in self.rows})
        return (f"{len(self.rows)} looks at {seen or 'no session'}"
                f"{f', errors {self.errors[:2]}' if self.errors else ''}")


def judge_locked(ui, relay: ScriptedRelay, phone: PhoneFolder, proxy_windows: list[tuple[float, float]],
                 session: Path, local_dir: Path) -> str:
    said = next((r for r in relay.rows if r.get("said")), None)
    if said is None:
        fail(f"gate 1: the relay never said the request: {relay.rows}")
    said_at = ts(said["at"])
    locked = ts(ui.need("locked", "the lock")["at"])
    unlocking = ts(ui.need("unlocking", "the unlock")["at"])
    if not locked < said_at < unlocking:
        fail(f"gate 1: the relay said it at {local(said_at)}, not while locked ({local(locked)} to {local(unlocking)})")
    if not proxy_windows or not proxy_windows[0][0] <= said_at < proxy_windows[0][1]:
        fail(f"gate 1: the relay said it at {local(said_at)}, not inside the outage {proxy_windows}")
    rows = [r for r in phone.rows if not r[1].startswith(".")]
    locked_rows = [r for r in rows if locked + 1 <= r[0] <= said_at]
    if len(locked_rows) < 2 or locked_rows[-1][2] <= locked_rows[0][2]:
        fail(f"gate 1: the phone's recording did not grow while locked before the request (the control): "
             f"{[(local(t)[11:23], n) for t, _, n, _, _ in locked_rows[:3] + locked_rows[-3:]]}; {phone.describe()}")
    # (Atin, Dec 3, 9:16 AM) A request only asks: the recording goes on after it, and nothing leaves.
    unlocking_rows = [r for r in rows if said_at + LEAVE_S <= r[0] <= unlocking]
    if len(unlocking_rows) < 2 or unlocking_rows[-1][2] <= unlocking_rows[0][2]:
        fail(f"gate 1: the phone stopped recording after the request (want it still on the record, a card asking): "
             f"{[(local(t)[11:23], n) for t, _, n, _, _ in unlocking_rows[:3] + unlocking_rows[-3:]]}")
    gone = next((r for r in rows if r[3] is not None or r[4]), None)
    if gone is not None:
        fail(f"gate 1: the phone's session left by itself at {local(gone[0])}: intent {gone[3]}, off_record {gone[4]}")
    asked = ui.need("asked", "the look once unlocked")
    if not asked.get("shown"):
        fail(f"gate 1: unlocked, `{CARD}` was not there: {asked}")
    judge_card(asked, "open", "gate 1, unlocked")
    if asked.get("record") != "on" or asked.get("notice") or asked.get("connection") == "live":
        fail(f"gate 1: unlocked: record.state {asked.get('record')!r}, notice {asked.get('notice')}, connection "
             f"{asked.get('connection')!r} (want still on the record, no notice, still offline)")
    stayed = ui.need("stayed", "the look after STAY")
    judge_card(stayed, "stayed", "gate 1, after STAY")
    if stayed.get("record") != "on" or stayed.get("notice"):
        fail(f"gate 1: after STAY: record.state {stayed.get('record')!r}, notice {stayed.get('notice')}")
    if not ui.need("relinked", "the look once the link came back").get("live"):
        fail("gate 1: the link never came back after the outage")
    events = read_jsonl(session / "events.jsonl")
    outs = [e for e in events if e.get("kind") == "ai_out"]
    if outs:
        fail(f"gate 1: he stayed, and the server has an `ai_out`: {outs}")
    stays = [e for e in events if e.get("kind") == "no_ais_stay"]
    if len(stays) != 1:
        fail(f"gate 1: want one `no_ais_stay` on the server once the link was back; it has {stays}")
    stay = stays[0]
    problems = []
    if stay.get("by") != "phone" or "no ais" not in str(stay.get("heard")):
        problems.append(f"by {stay.get('by')!r} heard {stay.get('heard')!r}")
    if not stay.get("requested_at") or abs(ts(stay["requested_at"]) - said_at) > LEAVE_S:
        problems.append(f"requested_at {stay.get('requested_at')!r} (the relay said it at {said['at']})")
    if problems:
        fail("gate 1: the server's `no_ais_stay`: " + "; ".join(problems))
    meta = json.loads((local_dir / "session.json").read_text())
    if meta.get("off_record") or any(i.get("type") == "ai_out" for i in meta.get("intents") or []):
        fail(f"gate 1: the phone's session went off the record: {meta.get('intents')}")
    return (f"locked and offline: the request heard, the recording went on ({unlocking_rows[0][2]} to "
            f"{unlocking_rows[-1][2]} bytes after it) and nothing left; unlocked, the card open on the record; STAY "
            f"{stayed.get('answer')!r}; the server's `no_ais_stay` by phone after the link came back, no `ai_out`")


def judge_page(ui, session: Path) -> str:
    """(R1) The record key on his own card's page, off the record for no AIs while the talk is on: the page closes and
    the question's YES shows, hittable; YES goes back on, with the session's one `ai_in` after it."""
    own = ui.need("own", "the look after his own card was typed")
    if not own.get("shown"):
        fail(f"R1: the line typed on CHAT's page made no card of his own (`card.y1`): {own}")
    ui.need("left", "the look after LEAVE")
    page = ui.need("page", "his own card's page off the record")
    if not page.get("open") or page.get("toggle") != "off":
        fail(f"R1: his own card's page off the record: open {page.get('open')}, `record.toggle` "
             f"{page.get('toggle')!r} (want the page open, off)")
    look = ui.need("key_on_page_look", "the look after the record key on the page")
    if not look.get("yes") or not look.get("hittable") or look.get("page") or look.get("toggle") != "off":
        fail(f"R1: the record key on a card's page while the talk is on: `rules.ask.yes` shown {look.get('yes')}, "
             f"hittable {look.get('hittable')}, page still open {look.get('page')}, `record.toggle` "
             f"{look.get('toggle')!r} (want the page closed and the question's YES there to tap, still off)")
    yes_on = ui.need("yes_on", "the look after YES")
    if not yes_on.get("on") or yes_on.get("transcript") is not False:
        fail(f"R1: YES did not put `record.toggle` on, or opened the Transcript (the words' tap layer took it): "
             f"{yes_on}")
    events = read_jsonl(session / "events.jsonl")
    outs = [e for e in events if e.get("kind") == "ai_out"]
    if len(outs) != 1 or outs[0].get("reason") != "no_ais":
        fail(f"R1: want one `ai_out` with reason no_ais (his LEAVE); the server has {outs}")
    yes_at = ts(ui.need("yes", "the YES tap")["start"])
    ins = [e for e in events if e.get("kind") == "ai_in"]
    if len(ins) != 1 or ts(ins[0]["at"]) < yes_at - SLACK_S:
        fail(f"R1: want exactly one `ai_in`, after YES at {local(yes_at)}; the server has {ins}")
    return (f"R1: the record key on his own card's page asked in sight (the page closed, YES hittable: "
            f"{look.get('label')!r}); YES back on, no Transcript, the one `ai_in`")


def take_shots(run: IosRun, ui, folder: Path) -> None:
    """A picture of the simulator's screen for each `shot` the UI test reports, while it holds still."""
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    while ui.running():
        rows = [row for k, row in list(ui.checks) if k == "shot"]
        for row in rows[done:]:
            quiet_simctl("io", run.sim.udid, "screenshot", str(folder / f"w15-{row['name']}.png"), timeout=10)
            done += 1
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="write pictures of the simulator's screen here")
    args = parser.parse_args()
    require_atlas(CHECK)
    if (REPO / "ios/Familiar/no_ais.json").read_bytes() != (REPO / "familiar/no_ais.json").read_bytes():
        fail("ios/Familiar/no_ais.json differs from familiar/no_ais.json: the phone and the server must hear the "
             "same list (copy the server's over the phone's)")
    parent = Path.home() / "swarm" / "familiar-ios" / "rules"
    parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="w15-", dir=parent))
    home = work / "home"
    home.mkdir()
    people, _, end = people_file(work)
    clip = write_wav(work / "room.wav", CLIP_S)
    relay = ScriptedRelay()
    pause = f"{SHOT_PAUSE_S}" if args.shots else "0"
    try:
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
        with server(env, "--stt", "fake", "--listener", "off", "--host", "127.0.0.1") as srv, IosRun(CHECK) as run:
            def during(ui) -> None:
                if args.shots:
                    take_shots(run, ui, args.shots.expanduser())

            steer = {"FAMILIAR_WORDS": f"relay:127.0.0.1:{relay.port}", "FAMILIAR_BADGE": "on", "FAMILIAR_NOTIFY": "on",
                     "CHECK_TALK_UNTIL": end.isoformat(), "CHECK_OFFER_LEAD": f"{OFFER_LEAD_S:.0f}",
                     "CHECK_SHOT_PAUSE": pause}
            ui = run.ui_test("W15Rules", "testLeavesOnNoAIs", app_env(srv["ws"], clip, **steer), timeout=150,
                             during=during)
            if not ui.ok and not ui.all("final"):
                fail(f"testLeavesOnNoAIs did not finish: {ui.why()}")
            found = sessions(home)
            if not found:
                fail("the server holds no session")
            sid = json.loads((found[0] / "session.json").read_text())["session_id"]
            local_dir = run.local_session(sid)
            online = judge_online(ui, relay, found[0], local_dir if local_dir.exists() else None, end)
            print(online)

            relay.close()
            relay = ScriptedRelay(say=False)
            before = set(sessions(home))
            ui3 = run.ui_test("W15Rules", "testCaptureOnlyAfterStart",
                              app_env(srv["ws"], clip, autostart=False, CHECK_IDLE_S=f"{IDLE_S:.0f}",
                                      CHECK_RESUMED_S=f"{RESUMED_S:.0f}",
                                      FAMILIAR_WORDS=f"relay:127.0.0.1:{relay.port}"), timeout=120)
            if not ui3.ok and not ui3.all("final"):
                fail(f"testCaptureOnlyAfterStart did not finish: {ui3.why()}")
            started = judge_start(ui3, relay, before, home, run)
            print(started)

            relay.close()
            relay = ScriptedRelay(after=PAGE_AFTER_S)
            before = set(sessions(home))
            ui4 = run.ui_test("W15Rules", "testTheRecordKeyOnAPageAsks",
                              app_env(srv["ws"], clip, FAMILIAR_WORDS=f"relay:127.0.0.1:{relay.port}",
                                      CHECK_SHOT_PAUSE=pause),
                              timeout=PAGE_AFTER_S + 70, during=during)
            if not ui4.ok and not ui4.all("final"):
                fail(f"testTheRecordKeyOnAPageAsks did not finish: {ui4.why()}")
            new = [d for d in sessions(home) if d not in before]
            if len(new) != 1:
                fail(f"R1: want one new server session; the server opened {len(new)}")
            on_page = judge_page(ui4, new[0])
            print(on_page)

            relay.close()
            relay = ScriptedRelay(after=LOCKED_AFTER_S)
            before = set(sessions(home))
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            with FlakyProxy(port, [(0.0, OUTAGE_S)]) as proxy, PhoneFolder(run) as phone:
                ui2 = run.ui_test("W15Rules", "testAsksLockedOffline",
                                  app_env(proxy.ws, clip, FAMILIAR_WORDS=f"relay:127.0.0.1:{relay.port}",
                                          CHECK_LOCKED_S=f"{LOCKED_S:.0f}", CHECK_RELINK_S=f"{RELINK_S:.0f}",
                                          CHECK_SHOT_PAUSE=pause),
                                  timeout=LOCKED_S + RELINK_S + 40, during=during)
                windows = proxy.windows()
            if not ui2.ok and not ui2.all("final"):
                fail(f"testAsksLockedOffline did not finish: {ui2.why()}")
            new = [d for d in sessions(home) if d not in before]
            if len(new) != 1:
                fail(f"gate 1: want one new server session once the link was back; the server opened {len(new)}")
            sid3 = json.loads((new[0] / "session.json").read_text())["session_id"]
            offline = judge_locked(ui2, relay, phone, windows, new[0], run.local_session(sid3))
            print(offline)
            print(run.summary())
    finally:
        relay.close()
    shutil.rmtree(work, ignore_errors=True)
    print(f"done at {local(time.time())}")
    passed(f"W15 Rules on the phone: {online}; {started}; {offline}; {on_page}")


if __name__ == "__main__":
    main()
