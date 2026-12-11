"""W6 Words as he speaks: the phone's own words show while they are said, and Atlas's line takes their place.

Atin, Nov 30, 7:50 PM: "I want to have the words appear while I speak." The app runs SpeechTranscriber on the phone and
shows its words in what it hears (`hearing.live`) until Atlas's line for the same speech arrives. The iOS simulator on
Atlas has no speech model (SpeechTranscriber.isAvailable is false there), so this check runs the app's recognizer,
`SpeechWords` in `ios/Familiar/LiveWords.swift`, on Atlas itself: it compiles that file into `ios/words-relay` for
macOS and the app reaches it through the check seam FAMILIAR_WORDS=relay:127.0.0.1:<port> (Debug builds only), which
sends each recorded chunk with its session sample and takes back the same events the device's recognizer gives. The
app's own path on this simulator, without the relay, is the fallback, proved here too.

The clip is spoken by `say` (Samantha) here: six sentences, one of them about 10 s without a pause (where Atlas's
line lags most), each with a marker word and a first word said nowhere else, and silences between them; the fourth is
said while the app is off the record. Atlas's lines come from the real server: `familiar serve --stt whisper
--listener off` (large-v3, warmed before the build). Two UI tests on one simulator:

1. `testWordsBeforeLines` (FAMILIAR_WORDS the relay). It looks at the screen as often as it can. When `hearing.live`
   first holds the third sentence's first word it goes off the record, so the rest of that sentence and all of the
   fourth are said off it; it looks at once, reads the technical view, and goes back on in the silence after the
   fourth. Then, for every sentence said wholly on the record:
   - a look that ended before the sentence did (clip time, give or take 0.3 s) shows 3 of its words in
     `hearing.live`: the words appear while it is said;
   - its first word shows in `hearing.live` in an earlier look than any `hearing.line` holding it, and before the
     server emitted that line;
   - from the first look whose `hearing.line` holds its first word or its marker, `hearing.live` never holds that word
     again: Atlas's line took the words' place. (A sentence's last word may reach Atlas's line first: Whisper can
     finish a short sentence before the phone's next result, about once a second.)
   And off the record: the look right after the off tap has no `hearing.live` and `record.state` `off`; `tech.words`
   then reads `paused`; the relay closed the run within 1 s of the tap; the third and fourth sentences' markers show
   nowhere (no look, no relay result, no server line), and the off span covered them. At the end: the last look
   has no `hearing.live`; `hearing.live` sat in the newest `hearing.line`'s slot (same top, within its height: nothing
   moves); `tech.words` reads `listening`, by the relay.
2. `testFallbackShowsAtlasLines` (no FAMILIAR_WORDS, so the simulator's own recognizer, which is unavailable): no look
   ever has `hearing.live`, the lines show the first two sentences' markers, no text on the live screen speaks of a
   speech model or recognizer, and `tech.words` reads `unavailable`, naming SpeechTranscriber. (If a future simulator
   runtime ships the model, this part fails saying so, and the fallback needs another way to be proved.)

Not proved here (needs Hoplite 17): SpeechTranscriber's speed on the phone's own Neural Engine, the model download on
the phone, and whether iOS asks for speech recognition permission (the app asks only if the recognizer is refused).

Run: `checks/on_atlas.sh w6_words.py` (or on Atlas, `uv run --frozen python checks/w6_words.py`).
Budget: about 40 s for the clip, the relay build and Whisper's warm before the simulator; about 160 s after it.
"""
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, local, require_atlas, ts
from lib import REPO, check_env, fail, passed, read_jsonl, server

CHECK = "w6_words.py"
VOICE = "Samantha"
RATE = 16000
LEAD_S = 1.0
GAP_S = 1.6
OFF_GAP_S = 5.0            # the silence before and after the sentence said off the record
TAIL_S = 5.0
# (sentence, its marker): each marker and each first word is said once in the whole clip. The second sentence runs
# about 10 s without a pause, where Atlas's line lags most. The third is cut by the off tap: its first word is the cue,
# and its marker comes after the tap. The fourth is said off the record. The last ends on short words, which the
# phone's words must still give up to Atlas's line.
SENTENCES = [
    ("Good morning, and welcome to the session on the future of farming.", "farming"),
    ("Our first speaker grows sweet and juicy strawberries on the flat roof of an old parking garage in the middle of "
     "the city and sells every one of them at the market on Saturday mornings.", "strawberries"),
    ("She started the whole project with an old bicycle, a ladder and a box of tools from her grandmother's garden "
     "shed.", "grandmother"),
    ("This part is said off the record, about the volcano.", "volcano"),
    ("Next, we will hear how a seed library grew inside a lighthouse.", "lighthouse"),
    ("Please bring your questions about pancakes to me.", "pancakes"),
]
LONG = 1                   # the long sentence
CLOCK_SLACK = 0.3          # seconds: the clip clock read from the relay's first chunk
CHUNK_S = 4096 / RATE      # the app's first chunk of a 16 kHz file ends this far into it
OFF = 3                    # the sentence said off the record
CUT = 2                    # the sentence the off tap cuts: its first word is the cue, its marker is said after it
FALLBACK = 2               # the fallback test's clip: the first two sentences
CLOSE_S = 1.0              # the relay's run closes this soon after the off tap
SLOT_SLACK = 1.0           # points
SLOT_H = 52.0              # the newest slot's height (LiveView.swift, HearingBand)


def sh(cmd: list[str], what: str, timeout: float = 120) -> None:
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if cp.returncode != 0:
        fail(f"{what} failed ({cp.returncode}): {(cp.stderr or cp.stdout).strip()[-400:]}")


def make_clip(folder: Path, name: str, sentences: list[tuple[str, str]]) -> tuple[Path, list[tuple[float, float]]]:
    """The sentences spoken by `say`, as one 16 kHz mono WAV with silences between; returns it and each sentence's
    span (seconds)."""
    pcm = bytearray(int(LEAD_S * RATE) * 2)
    spans = []
    for i, (text, _) in enumerate(sentences):
        aiff, wav = folder / f"{name}-{i}.aiff", folder / f"{name}-{i}.wav"
        sh(["say", "-v", VOICE, "-o", str(aiff), text], f"`say` for sentence {i + 1}")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-i", str(aiff), "-ar", str(RATE), "-ac", "1", "-sample_fmt", "s16",
            str(wav)], f"ffmpeg for sentence {i + 1}")
        with wave.open(str(wav)) as w:
            frames = w.readframes(w.getnframes())
        start = len(pcm) / 2 / RATE
        pcm += frames
        spans.append((start, len(pcm) / 2 / RATE))
        after = TAIL_S if i == len(sentences) - 1 else OFF_GAP_S if i in (OFF - 1, OFF) else GAP_S
        pcm += bytes(int(after * RATE) * 2)
    clip = folder / f"{name}.wav"
    with wave.open(str(clip), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(pcm))
    return clip, spans


def build_relay(folder: Path) -> Path:
    out = folder / "words-relay"
    sh(["swiftc", "-swift-version", "6", "-O", str(REPO / "ios/Familiar/LiveWords.swift"),
        str(REPO / "ios/words-relay/main.swift"), "-o", str(out)], "building ios/words-relay", timeout=300)
    return out


@contextlib.contextmanager
def relay(binary: Path, folder: Path):
    """`words-relay serve`; yields (port, its log). SIGTERM by PID on exit."""
    ready, log = folder / "relay-ready.json", folder / "relay.log"
    with open(log, "wb") as out:
        proc = subprocess.Popen([str(binary), "serve", "--ready", str(ready)], stdout=out, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 20
        while not (ready.exists() and ready.read_text().strip()):
            if proc.poll() is not None or time.monotonic() > deadline:
                fail(f"the words relay did not start: {log.read_text()[-400:]}")
            time.sleep(0.1)
        yield int(json.loads(ready.read_text())["port"]), log
    finally:
        if proc.poll() is None:
            os.kill(proc.pid, signal.SIGTERM)
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                os.kill(proc.pid, signal.SIGKILL)


def words_of(text: str | None) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def has(text: str | None, word: str) -> bool:
    return bool(text) and re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE) is not None


def sessions(home: Path) -> list[Path]:
    found = [p.parent for p in home.glob("*/sessions/*/*/session.json")]
    return sorted(found, key=lambda d: json.loads((d / "session.json").read_text())["started_at"])


def judge_words(ui: UiResult, relay_rows: list[dict], session: Path, spans: list[tuple[float, float]]) -> str:
    looks = ui.all("look")
    if len(looks) < 20:
        fail(f"the UI test looked {len(looks)} times; {ui.why()}")
    off = ui.need("off", "the off tap: the third sentence's first word never showed in hearing.live")
    on = ui.need("on", "the tap back on the record")
    off_end, on_start = ts(off["end"]), ts(on["start"])
    lines = read_jsonl(session / "transcript.jsonl")

    # The relay's runs: the first from the start, closed at the off tap; the next opened after the tap back on.
    opened = [r for r in relay_rows if "fed" in r]
    closed = [r for r in relay_rows if r.get("closed")]
    if len(opened) < 2:
        fail(f"the relay was fed by {len(opened)} runs (want one before the off tap and one after it): {opened}")
    first, second = opened[0], opened[1]
    close1 = next((ts(r["at"]) for r in closed if r["conn"] == first["conn"]), None)
    if close1 is None or not off_end - 2.0 <= close1 <= off_end + CLOSE_S:
        fail(f"the relay's first run closed at {local(close1) if close1 else 'never'}; the off tap ended "
             f"{local(off_end)} (it must stop at once, within {CLOSE_S:.0f} s)")
    if ts(second["at"]) < on_start:
        fail(f"the relay's second run was fed at {second['at']}, before the tap back on ({on['start']})")

    # The off span (clip time: the first run's first chunk ends CHUNK_S into the clip) covers the second half of the
    # sentence it cuts (its marker) and the whole sentence said off the record, and none of the others.
    t0 = ts(first["at"])
    clip0 = t0 - CHUNK_S
    off_clip, on_clip = off_end - clip0, on_start - clip0
    cut, said = spans[CUT], spans[OFF]
    if not (off_clip < (cut[0] + cut[1]) / 2 and on_clip > said[1] + 0.3):
        fail(f"setup: off the record from clip {off_clip:.1f} s to {on_clip:.1f} s does not cover the second half of "
             f"sentence {CUT + 1} ({cut[0]:.1f} to {cut[1]:.1f} s) and sentence {OFF + 1} ({said[0]:.1f} to "
             f"{said[1]:.1f} s)")
    for i, (a, _) in enumerate(spans[OFF + 1:], start=OFF + 1):
        if a - 0.3 < on_clip:
            fail(f"setup: back on the record at clip {on_clip:.1f} s, after sentence {i + 1} began ({a:.1f} s)")

    # Right after the off tap: no words, off the record; the technical view says paused.
    after = ui.need("after_off", "the look right after the off tap")
    if after["live"] is not None or after["record"] != "off":
        fail(f"right after the off tap the screen showed hearing.live {after['live']!r}, record.state "
             f"{after['record']!r} (the words must leave at once)")
    tech_off = ui.need("tech_off", "the technical view while off the record")
    if tech_off["value"] != "paused":
        fail(f"off the record tech.words read {tech_off['value']!r} ({tech_off['label']!r}), want paused")

    # Nothing said off the record shows anywhere.
    for hidden in (SENTENCES[CUT][1], SENTENCES[OFF][1]):
        for row in looks:
            if has(row["live"], hidden) or any(has(ln["text"], hidden) for ln in row["lines"]):
                fail(f"`{hidden}`, said off the record, showed at {row['start']}: {row}")
        for row in relay_rows:
            if "result" in row and has(" ".join(w["text"] for w in row["result"]["words"]), hidden):
                fail(f"the relay heard `{hidden}`, said off the record: {row}")
        if any(has(ln["text"], hidden) for ln in lines):
            fail(f"the server's transcript holds `{hidden}`, said off the record")

    # Each sentence said on the record: its words show while it is said, its opener before any line holding it, and
    # once a line holds a word, the phone's words never show it again.
    began_lags, line_lags, leads = [], [], []
    for i, (text, marker) in enumerate(SENTENCES):
        if i in (CUT, OFF):
            continue
        said = (clip0 + spans[i][0], clip0 + spans[i][1])
        keys = set(words_of(text))
        during = [r for r in looks
                  if ts(r["end"]) <= said[1] + CLOCK_SLACK and len(keys & set(words_of(r["live"]))) >= 3]
        if not during:
            fail(f"no look before sentence {i + 1} ended (clip {spans[i][1]:.1f} s) showed 3 of its words in "
                 f"hearing.live: the words must appear while it is said")
        opener = words_of(text)[0]
        for word in (opener, marker):
            line_i = next((k for k, r in enumerate(looks) if any(has(ln["text"], word) for ln in r["lines"])), None)
            if line_i is None:
                fail(f"`{word}` (sentence {i + 1}) never showed in a hearing.line (Atlas's line)")
            live_i = next((k for k, r in enumerate(looks) if has(r["live"], word)), None)
            if word == opener and (live_i is None or live_i >= line_i):
                fail(f"`{word}`, sentence {i + 1}'s first word, showed in Atlas's line at {looks[line_i]['start']} "
                     f"before the phone's words held it")
            late = next((r for r in looks[line_i:] if has(r["live"], word)), None)
            if late is not None:
                fail(f"`{word}` was still in hearing.live at {late['start']}, after Atlas's line held it "
                     f"({looks[line_i]['start']}): the line must take the words' place")
            if word == opener:
                began_lags.append(ts(looks[live_i]["end"]) - said[0])
                server_line = next((ln for ln in lines if has(ln["text"], word)), None)
                if server_line is None or ts(looks[live_i]["end"]) >= ts(server_line["emitted_at"]):
                    fail(f"`{word}` showed in hearing.live at {looks[live_i]['end']}, not before the server emitted "
                         f"its line ({server_line and server_line['emitted_at']})")
            else:
                line_lags.append(ts(looks[line_i]["end"]) - said[1])
                if live_i is not None:
                    leads.append((i, ts(looks[line_i]["start"]) - ts(looks[live_i]["start"])))

    final = ui.need("final", "the last look")
    if final["live"] is not None:
        fail(f"after the last line hearing.live still held {final['live']!r}")
    # An element's frame is its text's bounds, so the slot is told by its top: the words' top is the newest line's.
    live_frame, line_frame = ui.need("live_frame", "hearing.live's frame"), ui.need("line_frame", "the newest line's")
    if abs(live_frame["y"] - line_frame["y"]) > SLOT_SLACK or live_frame["h"] > SLOT_H + SLOT_SLACK:
        fail(f"hearing.live's frame {live_frame} is not in the newest hearing.line's slot (frame {line_frame}, "
             f"{SLOT_H:.0f} points high): the words must sit in the newest slot")
    tech = ui.need("tech", "the technical view at the end")
    if tech["value"] != "listening" or "relay" not in tech["label"]:
        fail(f"at the end tech.words read {tech['value']!r} ({tech['label']!r}), want listening by the relay")

    def median(xs: list[float]) -> float:
        return sorted(xs)[len(xs) // 2]

    long_lead = next((lead for i, lead in leads if i == LONG), None)
    return (f"{len(began_lags)} sentences each showed while said: words from {median(began_lags):.1f} s after a "
            f"sentence began, Atlas's line {median(line_lags):.1f} s after it ended (medians); the "
            f"{spans[LONG][1] - spans[LONG][0]:.0f} s sentence's `{SENTENCES[LONG][1]}` showed "
            + (f"{long_lead:.1f} s before its line" if long_lead is not None else "only in its line")
            + f"; {len(leads)} of {len(began_lags)} last words showed before their line; each line took the words' "
            f"place; off the record the words left at once (the relay's run closed {close1 - off_end:+.2f} s from "
            f"the tap) and `{SENTENCES[CUT][1]}` and `{SENTENCES[OFF][1]}`, said off it, showed nowhere")


def judge_fallback(ui: UiResult) -> str:
    looks = ui.all("look")
    if not looks:
        fail(f"the fallback test never looked; {ui.why()}")
    shown = [r for r in looks if r["live"] is not None]
    if shown:
        fail(f"with no recognizer, hearing.live showed {shown[0]['live']!r} at {shown[0]['start']}")
    texts = [ln["text"] for r in looks for ln in r["lines"]]
    for _, marker in SENTENCES[:FALLBACK]:
        if not any(has(t, marker) for t in texts):
            fail(f"with no recognizer, Atlas's lines never showed `{marker}`; lines seen: {sorted(set(texts))}")
    face = ui.need("in_face", "texts on the live screen")
    if face["count"]:
        fail(f"with no recognizer, {face['count']} texts on the live screen speak of it (only the technical view may)")
    tech = ui.need("tech", "the technical view")
    if tech["value"] == "listening":
        fail("this simulator runs SpeechTranscriber now, so it no longer proves the fallback; prove it another way")
    if tech["value"] != "unavailable" or "SpeechTranscriber" not in tech["label"]:
        fail(f"with no recognizer, tech.words read {tech['value']!r} ({tech['label']!r}), want unavailable naming "
             "SpeechTranscriber")
    return f"no recognizer: Atlas's lines only, nothing in his face, tech.words `unavailable` ({tech['label']})"


def main() -> None:
    require_atlas(CHECK)
    for tool in ("say", "ffmpeg", "swiftc"):
        if shutil.which(tool) is None:
            fail(f"`{tool}` is not on PATH")
    parent = Path.home() / "swarm" / "familiar-ios" / "words"
    parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="w6-", dir=parent))
    ok = False
    try:
        clip, spans = make_clip(work, "clip", SENTENCES)
        short, _ = make_clip(work, "short", SENTENCES[:FALLBACK])
        binary = build_relay(work)
        home = work / "home"
        home.mkdir()
        clip_s = spans[-1][1] + TAIL_S
        print(f"clip {clip_s:.1f} s, sentences at " + ", ".join(f"{a:.1f}-{b:.1f}" for a, b in spans))
        with relay(binary, work) as (port, relay_log), \
                server(check_env(home), "--stt", "whisper", "--listener", "off", "--host", "127.0.0.1",
                       ready_timeout=240) as srv:
            print(f"server ready (warm {srv.get('warm_s', 0):.1f} s), relay on :{port}")
            with IosRun(CHECK) as run:
                # The off tap lands about 2 s into the cut sentence (its first word shown, a look, a tap); back on
                # midway through the silence after the sentence said off the record.
                steer = {"FAMILIAR_WORDS": f"relay:127.0.0.1:{port}",
                         "CHECK_OFF_MARKER": words_of(SENTENCES[CUT][0])[0],
                         "CHECK_OFF_S": f"{spans[OFF][1] - spans[CUT][0] + OFF_GAP_S / 2 - 1.9:.2f}",
                         "CHECK_WATCH_S": f"{clip_s + 6:.0f}"}
                ui = run.ui_test("W6Words", "testWordsBeforeLines", app_env(srv["ws"], clip, **steer),
                                 timeout=clip_s + 90)
                if not ui.ok and not ui.all("final"):
                    fail(f"testWordsBeforeLines did not finish: {ui.why()}")
                found = sessions(home)
                if not found:
                    fail("the server holds no session")
                words = judge_words(ui, read_jsonl(relay_log), found[0], spans)
                ui2 = run.ui_test("W6Words", "testFallbackShowsAtlasLines",
                                  app_env(srv["ws"], short, CHECK_WATCH_S="22"), timeout=90)
                if not ui2.ok and not ui2.all("tech"):
                    fail(f"testFallbackShowsAtlasLines did not finish: {ui2.why()}")
                fallback = judge_fallback(ui2)
                print(words)
                print(fallback)
                print(run.summary())
        ok = True
    finally:
        if ok:
            shutil.rmtree(work, ignore_errors=True)
        else:
            print(f"kept for diagnosis: {work}")
    passed(f"W6 words as he speaks: {words}; {fallback}")


if __name__ == "__main__":
    main()
