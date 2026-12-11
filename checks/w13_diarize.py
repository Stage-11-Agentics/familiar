"""W13 Who said what: every transcript line says who spoke, live, with the real models.

The conversation fixture is two people in an interview. The check enrols the one the reference gives the most
speech to, from that person's turns of 5 s or more in the first 240 s of the clip, as the voice `elder` ("Elder") in
a voices folder of its own (the model's weights from FAMILIAR_VOICES or the fixtures' `voices` folder, else made by
`scripts/voice-model` from the Hugging Face cache). The rest of the clip, never heard at enrolment, is replayed at
2x to a server with `--stt whisper --listener off` and FAMILIAR_VOICES set. Then, on the final lines:

- the server says its voices are on (`voices` in its log), and the voice model kept up: at most 3 lines went out
  without it (`voices_missed`);
- speakers are told: at least 85% of the lines' seconds carry `speaker` and `speaker_name`;
- the enrolled voice is itself: of the lines' time inside the enrolled person's reference turns of 4 s or more, at
  least 90% is `elder`, shown as `Elder`;
- the other voice is someone else, and one someone: of the lines' time inside the other person's turns that were
  read and are one voice (below), at most 5% is `elder`, and at least 80% is one voice of the session (`s2`, shown
  as `Speaker 2`); and of all its reference turns of 4 s or more, at most 25% is `elder`;
- the session hears at most 3 voices in all (the reference has 2), counted after its `speakers` events;
- it stays live: the median lag from speech to its line is under S2's bar.

The reference is a transcription service's offline diarization, and it is wrong in a way that matters here: it leaves
the interviewed man's quick answers inside the interviewer's turn. Of the interviewer's 11 turns of 4 s or more after
240 s, 7 hold words of both (read Dec 2: one turn holds a question and the interviewee's two-word answer), and the
voice model agrees with the words: the stretches the live transcript gives to the enrolled voice inside them are far
nearer his voice than hers (`docs/research/w13-diarize.md`). So the tight bar is measured on
the four turns that read as one voice (`READ_AS_ONE_VOICE`), and the reference as it stands gets a loose one that
only a gross failure crosses: the first run measured 14.2% there, nearly all of it the reference's own.

Run: `checks/on_atlas.sh w13_diarize.py`. Budget: about 200 s. No model spend.
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from familiar import diarize, speakers, voices
from lib import (
    FIXTURES,
    LAG_MEDIAN_S,
    RATE,
    REPO,
    check_env,
    decode_pcm,
    fail,
    familiar,
    fixture,
    last_json,
    parse_local,
    passed,
    read_jsonl,
    server,
    temp_home,
)

SPLIT_S = 240.0     # enrolled from before, tested after
SPEED = 2.0
ENROL_TURN_S = 5.0
LONG_TURN_S = 4.0
TOLD, OWN, MISTAKEN, ONE_VOICE, VOICES_MAX = 0.85, 0.90, 0.05, 0.80, 3
MISTAKEN_BY_REFERENCE = 0.25   # on every long turn of the other voice, the reference's own errors included
MISSED_MAX = 3                 # lines the voice model did not keep up with
NEWCOMER_S = 1.5               # what a newcomer says at the edge of the neighbour's span: "Hi, I'm ..."
EARLY_S = (0.3, 0.45)        # how early its words are timed, too: into the last of the voice before it
FOUNDED_CUT_BARS = (0.0, 0.20, 0.25, 0.30, 0.34, 0.38, 0.42, 0.50)   # (`edges`) candidates, 0.0 for no such bar
SLUG, NAME = "elder", "Elder"
# The other voice's reference turns that were read and are one voice from start to end, by their start (clip seconds).
READ_AS_ONE_VOICE = (312.0, 375.0, 516.6, 575.2)


def voice_model(into: Path) -> None:
    """The model's weights in `into`: a copy of the ones already made on this machine, else made now."""
    into.mkdir(parents=True, exist_ok=True)
    for root in (os.environ.get("FAMILIAR_VOICES"), FIXTURES / "voices"):
        made = Path(root).expanduser() / voices.WEIGHTS if root else None
        if made is not None and made.is_file():
            shutil.copy(made, into / voices.WEIGHTS)
            return
    cp = subprocess.run([sys.executable, str(REPO / "scripts" / "voice-model"), str(into)], capture_output=True,
                        text=True)
    if cp.returncode != 0 or not (into / voices.WEIGHTS).is_file():
        fail(f"no voice model: scripts/voice-model exited {cp.returncode}: {(cp.stderr or cp.stdout)[-400:]}")


def vouching(embed, neighbour: list[np.ndarray], newcomer: list[np.ndarray]) -> tuple[int, int, int, int, int]:
    """(the Merge Captain's review, Dec 3) The sound side of naming, with the real model: one voice talks, and the
    other says a second and a half at the end of its chunk, too short to be a voice of its own. Heard again alone
    (`Diarizer.own_words`), that second and a half must not vouch as the voice the chunk's words were given to, so
    an "I'm ..." in it could never name the neighbour: tried as the end of the neighbour's line and as a line of
    its own, and with its words timed 0.3 and 0.45 s early, into the neighbour's last (speech-to-text's error at a
    change of voice). The neighbour's own second and a half is heard too, at three places in its own five seconds,
    to show the bar is not shut to everyone. Returns (splices where the neighbour's words were given a voice; the
    newcomer's stretches tried, and those that vouched as the neighbour; the neighbour's own tried, and those that
    vouched)."""
    told = tried = wrong = own = right = 0
    short, lead = int(NEWCOMER_S * RATE), int(0.3 * RATE)
    for k, hers in enumerate(newcomer):
        d = diarize.Diarizer(embed, [])
        last = (k + 1) % len(neighbour)
        at = 0.0
        for j, turn in enumerate(neighbour):                  # the neighbour becomes a voice of the session
            if j != last:
                d.spans(turn[:20 * RATE], at)
                at += min(len(turn), 20 * RATE) / RATE
        second = neighbour[last][:5 * RATE]
        chunk = np.concatenate([second, hers[lead:lead + short]])
        middle = at + len(second) / RATE / 2
        voice = next((sp.speaker for sp in d.spans(chunk, at) if sp.start <= middle < sp.end), None)
        if voice is None:
            continue
        told += 1
        edge = (len(second), len(chunk))
        for line in ((0, len(chunk)), edge):                  # at the end of the neighbour's line; a line of its own
            tried += 1
            wrong += d.own_words(chunk, voice, edge, line)
        for early in EARLY_S:                                 # ... and with its words timed into the neighbour's last
            tried += 1
            wrong += d.own_words(chunk, voice, (len(second) - int(early * RATE), len(chunk)), (0, len(chunk)))
        for start in (0.5, 1.75, 3.0):                        # the neighbour's own words, in its own line
            if int((start + NEWCOMER_S) * RATE) <= len(second):
                own += 1
                right += d.own_words(chunk, voice, (int(start * RATE), int(start * RATE) + short), (0, len(second)))
    return told, tried, wrong, own, right


def edges(embed, neighbour: list[np.ndarray], newcomer: list[np.ndarray], label: str) -> None:
    """(`w13_diarize.py edges`, for whoever tunes the bars of `Diarizer.own_words`) The cosines behind vouching on
    the real model, a row per stretch, staged as `vouching` stages it. `newcomer`: the other voice's 1.5 s at the end
    of the neighbour's five seconds, its words timed `early` seconds into the neighbour (speech-to-text's error at a
    change of voice). `own`: the neighbour's own 1.5 s in its own line. Each window is given as the lower of its
    cosine to the voice before the chunk and to the rest of its line: `whole` (and to the span that opened the
    voice), then with `cut` seconds off its left edge, its right edge, and both; after each cut's `/`, its cosine to
    the span that opened the voice, which is what `FOUNDED_CUT` is a bar for."""
    short, lead = int(NEWCOMER_S * RATE), int(0.3 * RATE)

    def opened_to(d, chunk, voice, a, b) -> float:
        vec = embed(chunk[a:b])
        if vec is None or voice not in d.founded:
            return float("nan")
        return float(voices.unit(vec) @ d.founded[voice])

    def low(d, chunk, voice, a, b, la, lb) -> float:
        vec = embed(chunk[a:b])
        if vec is None or voice not in d.before:
            return float("nan")
        vec = voices.unit(vec)
        refs = [d.before[voice]]
        if (a - la) + (lb - b) >= RATE:
            rest = embed(np.concatenate([chunk[la:a], chunk[b:lb]]))
            if rest is not None:
                refs.append(voices.unit(rest))
        return min(float(vec @ r) for r in refs)

    def row(kind: str, d, chunk, voice, a, b, la, lb) -> None:
        opened = opened_to(d, chunk, voice, a, b)
        cuts = []
        for cut in (0.2, 0.3, 0.4):
            x = int(cut * RATE)
            left = low(d, chunk, voice, a + x, b, la, lb) if a > la else float("nan")
            right = low(d, chunk, voice, a, b - x, la, lb) if b < lb else float("nan")
            both = low(d, chunk, voice, a + x * (a > la), b - x * (b < lb), la, lb)
            left_o = opened_to(d, chunk, voice, a + x, b) if a > la else float("nan")
            right_o = opened_to(d, chunk, voice, a, b - x) if b < lb else float("nan")
            cuts.append(f"cut {cut:.1f}: left {left:.2f}/{left_o:.2f} right {right:.2f}/{right_o:.2f} both {both:.2f}")
        print(f"edges {label} {kind} | whole {low(d, chunk, voice, a, b, la, lb):.2f} opened {opened:.2f} | "
              + " | ".join(cuts), flush=True)

    for k, hers in enumerate(newcomer):
        d = diarize.Diarizer(embed, [])
        last = (k + 1) % len(neighbour)
        at = 0.0
        for j, turn in enumerate(neighbour):
            if j != last:
                d.spans(turn[:20 * RATE], at)
                at += min(len(turn), 20 * RATE) / RATE
        second = neighbour[last][:5 * RATE]
        chunk = np.concatenate([second, hers[lead:lead + short]])
        middle = at + len(second) / RATE / 2
        voice = next((sp.speaker for sp in d.spans(chunk, at) if sp.start <= middle < sp.end), None)
        if voice is None:
            continue
        for early in (0.0, 0.15, 0.3, 0.45):
            row(f"newcomer {k} early {early:.2f}", d, chunk, voice, len(second) - int(early * RATE), len(chunk), 0,
                len(chunk))
        for start in (0.5, 1.75, 3.0):
            if int((start + NEWCOMER_S) * RATE) <= len(second):
                row(f"own {k} at {start:.2f}", d, chunk, voice, int(start * RATE), int(start * RATE) + short, 0,
                    len(second))


def overlap(lines: list[dict], turns: list[dict], offset: float) -> dict[str | None, float]:
    """Seconds of the lines' time inside `turns` (clip seconds; the lines' are `offset` less), by the line's voice."""
    held: dict[str | None, float] = {}
    for m in lines:
        a, b = float(m["audio_start"]) + offset, float(m["audio_end"]) + offset
        inside = sum(max(0.0, min(b, float(t["end"])) - max(a, float(t["start"]))) for t in turns)
        if inside > 0:
            held[m.get("speaker")] = held.get(m.get("speaker"), 0.0) + inside
    return held


def main() -> None:
    clip = fixture("conversation.flac")
    turns = json.loads(clip.with_suffix(".ref.json").read_text())["turns"]
    early = [t for t in turns if float(t["end"]) <= SPLIT_S and float(t["end"]) - float(t["start"]) >= ENROL_TURN_S]
    by_voice: dict[str, float] = {}
    for t in early:
        by_voice[t["speaker"]] = by_voice.get(t["speaker"], 0.0) + float(t["end"]) - float(t["start"])
    if not by_voice:
        fail(f"the reference has no turn of {ENROL_TURN_S:.0f} s in the first {SPLIT_S:.0f} s")
    known = max(by_voice, key=lambda k: by_voice[k])
    late = [t for t in turns if float(t["start"]) >= SPLIT_S and float(t["end"]) - float(t["start"]) >= LONG_TURN_S]
    own = [t for t in late if t["speaker"] == known]
    other = [t for t in late if t["speaker"] != known]
    read = [t for t in other if any(abs(float(t["start"]) - s) <= 0.15 for s in READ_AS_ONE_VOICE)]
    if not own or len(read) != len(READ_AS_ONE_VOICE):
        fail(f"the reference is not the one this check was written for: {len(own)} long turns of the enrolled voice "
             f"and {len(read)} of the {len(READ_AS_ONE_VOICE)} turns read as one voice, after {SPLIT_S:.0f} s")

    with temp_home() as home:
        folder = home / "voices"
        voice_model(folder)
        embedder = voices.load_embedder(folder)
        if embedder is None:
            fail(f"the voice model in {folder} did not load")
        head = np.frombuffer(decode_pcm(clip, 0, SPLIT_S), dtype="<i2").astype(np.float32) / 32768.0
        spans = [(float(t["start"]), float(t["end"])) for t in early if t["speaker"] == known]
        clips = [head[int(a * RATE): int(b * RATE)] for a, b in spans]
        vectors = [v for v in map(embedder.embed, clips) if v is not None]
        voices.write_voice(folder, SLUG, NAME, vectors, [f"{clip.name} before {SPLIT_S:.0f} s"], "check")
        # the other voice's turns read as one voice, and the enrolled voice's long turns: each the newcomer in turn
        hers = [np.frombuffer(decode_pcm(clip, float(t["start"]), float(t["end"]) - float(t["start"])),
                              dtype="<i2").astype(np.float32) / 32768.0 for t in read]
        his = [c for c in clips if len(c) >= 6 * RATE]
        if len(his) < 2:
            fail(f"the reference has {len(his)} turns of 6 s of the enrolled voice before {SPLIT_S:.0f} s, not 2")
        if "edges" in sys.argv[1:]:                           # the numbers behind the vouching, and nothing else
            heard: dict[tuple[int, int], np.ndarray | None] = {}

            def embed(samples: np.ndarray) -> np.ndarray | None:   # each stretch through the model once
                key = (len(samples), hash(samples.tobytes()))
                if key not in heard:
                    heard[key] = embedder.embed(samples)
                return heard[key]

            edges(embed, his, hers, "enrolled")
            edges(embed, hers, his[:len(hers)], "other")
            # What each bar for a cut stretch against the span that opened its voice would leave of `vouching`.
            standing = diarize.FOUNDED_CUT
            try:
                for bar in FOUNDED_CUT_BARS:
                    diarize.FOUNDED_CUT = bar
                    a, b = vouching(embed, his, hers), vouching(embed, hers, his[:len(hers)])
                    mark = " (the bar in the code)" if abs(bar - standing) < 1e-9 else ""
                    print(f"edges FOUNDED_CUT {bar:.2f}{mark} | the other voice's {NEWCOMER_S} s vouched in "
                          f"{a[2] + b[2]} of {a[1] + b[1]} | a voice's own in {a[4] + b[4]} of {a[3] + b[3]} "
                          f"(enrolled {a[4]} of {a[3]}, other {b[4]} of {b[3]})", flush=True)
            finally:
                diarize.FOUNDED_CUT = standing
            print("PASS: W13 edges printed (a diagnostic: nothing was judged)")
            return
        vouched = [vouching(embedder.embed, his, hers), vouching(embedder.embed, hers, his[:len(hers)])]

        tail = home / "tail.wav"
        with wave.open(str(tail), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(decode_pcm(clip, SPLIT_S))
        env = check_env(home, extra={"FAMILIAR_VOICES": str(folder)})
        with server(env, "--stt", "whisper", "--listener", "off") as srv:
            cp = familiar(["replay", str(tail), "--speed", str(SPEED), "--realm", "personal", "--canon", "private",
                           "--input", "file", "--server", srv["ws"]], env, timeout=420)
            if cp.returncode != 0:
                fail(f"replay exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
            session = Path(last_json(cp.stdout)["session_dir"])
        events = read_jsonl(session / "events.jsonl")
        first_told = [m for m in read_jsonl(session / "transcript.jsonl") if m.get("final")]
        lines = [m for m in speakers.resolved(read_jsonl(session / "transcript.jsonl"), events) if m.get("final")]
        log = (home / "serve.log").read_text(errors="replace")

    if not lines:
        fail("no final transcript lines")
    if "speakers_error" in log:
        fail("the server logged speakers_error")
    said = [json.loads(row) for row in log.splitlines() if row.startswith("{") and '"event": "voices' in row]
    state = next((r for r in said if r.get("event") == "voices"), None)
    if state is None or state.get("on") is not True or state.get("enrolled") != [SLUG]:
        fail(f"the server did not say its voices are on with {SLUG} enrolled: {state}")
    missed = [r for r in said if r.get("event") == "voices_missed"]
    if len(missed) > MISSED_MAX:
        fail(f"{len(missed)} lines went out without the voice model ({sorted({str(r.get('why')) for r in missed})}), "
             f"over {MISSED_MAX}")
    seconds = sum(float(m["audio_end"]) - float(m["audio_start"]) for m in lines)
    told = sum(float(m["audio_end"]) - float(m["audio_start"]) for m in lines if m.get("speaker"))
    for m in first_told:
        if bool(m.get("speaker")) != bool(m.get("speaker_name")):
            fail(f"line {m.get('id')} has one of speaker and speaker_name without the other")
        if m.get("speaker") == SLUG and m.get("speaker_name") != NAME:
            fail(f"line {m.get('id')} of {SLUG} shows as {m.get('speaker_name')!r}")
    heard = sorted({m["speaker"] for m in lines if m.get("speaker")})
    session_voices = [v for v in heard if v != SLUG]
    mine, theirs = overlap(lines, own, SPLIT_S), overlap(lines, read, SPLIT_S)
    by_reference = overlap(lines, other, SPLIT_S)
    own_s, other_s, reference_s = sum(mine.values()), sum(theirs.values()), sum(by_reference.values())
    if own_s <= 0 or other_s <= 0:
        fail("no line falls inside the long reference turns")
    own_share = mine.get(SLUG, 0.0) / own_s
    mistaken = theirs.get(SLUG, 0.0) / other_s
    mistaken_by_reference = by_reference.get(SLUG, 0.0) / reference_s
    main_other = max((k for k in theirs if k not in (None, SLUG)), key=lambda k: theirs[k], default=None)
    one_voice = theirs.get(main_other, 0.0) / other_s if main_other else 0.0

    started = [e for e in events if e.get("kind") == "started"]
    if not started:
        fail("no `started` event in events.jsonl")
    t0 = parse_local(started[0]["at"], "started.at")
    lags = sorted((parse_local(m["emitted_at"], f"transcript {m.get('id')} emitted_at") - t0).total_seconds()
                  - float(m["audio_end"]) / SPEED for m in lines)
    median = statistics.median(lags)
    changes = [e for e in events if e.get("kind") == "speakers"]

    print(f"{len(lines)} lines, {seconds:.0f} s; a speaker on {100 * told / seconds:.1f}% of their seconds; voices "
          f"heard: {', '.join(heard)}; {len(changes)} speakers events")
    print(f"the enrolled voice's long turns ({own_s:.0f} s of lines): {100 * own_share:.1f}% given to {SLUG}")
    print(f"the other voice's turns read as one voice ({other_s:.0f} s of lines): {100 * mistaken:.1f}% given to "
          f"{SLUG}, {100 * one_voice:.1f}% to {main_other}; every long turn the reference gives it "
          f"({reference_s:.0f} s): {100 * mistaken_by_reference:.1f}% given to {SLUG}; {len(missed)} lines without "
          f"the voice model")
    for m in lines:                                       # what a failure below is made of
        a, b = float(m["audio_start"]) + SPLIT_S, float(m["audio_end"]) + SPLIT_S
        if m.get("speaker") == SLUG and any(min(b, float(t["end"])) > max(a, float(t["start"])) for t in read):
            print(f"   {m.get('id')} {a:.1f}-{b:.1f} s of the clip is given to {SLUG} inside a turn read as the "
                  f"other voice's")
    print(f"lag median={median:.2f}s p90={lags[min(len(lags) - 1, int(0.9 * len(lags)))]:.2f}s over {len(lags)} lines")
    for who, (splices, tried, wrong, own, right) in zip(("the enrolled voice", "the other voice"), vouched,
                                                        strict=True):
        print(f"{NEWCOMER_S} s of another voice at the end of a chunk of {who} ({splices} chunks): heard as {who}'s "
              f"own in {wrong} of {tried}; {who}'s own {NEWCOMER_S} s in {right} of {own}")
    if any(v[2] for v in vouched):
        fail("a second and a half of another voice vouched as the voice beside it: its words could name that voice")
    if not all(v[0] and v[3] for v in vouched):
        fail("a voice's own turns did not make it a voice of the session: the vouching was not tried")
    if not any(v[4] for v in vouched):
        fail("no voice's own second and a half vouched for it: no introduction could ever name a voice")
    if told / seconds < TOLD:
        fail(f"a speaker on {100 * told / seconds:.1f}% of the lines' seconds, under {100 * TOLD:.0f}%")
    if own_share < OWN:
        fail(f"the enrolled voice is {SLUG} on {100 * own_share:.1f}% of its long turns, under {100 * OWN:.0f}%")
    if mistaken > MISTAKEN:
        fail(f"the other voice is taken for {SLUG} on {100 * mistaken:.1f}% of its turns read as one voice, over "
             f"{100 * MISTAKEN:.0f}%")
    if mistaken_by_reference > MISTAKEN_BY_REFERENCE:
        fail(f"the other voice is taken for {SLUG} on {100 * mistaken_by_reference:.1f}% of the reference's long "
             f"turns, over {100 * MISTAKEN_BY_REFERENCE:.0f}%")
    if one_voice < ONE_VOICE:
        fail(f"the other voice is one voice ({main_other}) on {100 * one_voice:.1f}% of its turns read as one "
             f"voice, under {100 * ONE_VOICE:.0f}%")
    if len(session_voices) + 1 > VOICES_MAX:
        fail(f"{len(heard)} voices heard ({', '.join(heard)}); the reference has 2 and the bar is {VOICES_MAX}")
    names = {m["speaker"]: m["speaker_name"] for m in lines if m.get("speaker")}
    if main_other and names.get(main_other) != f"Speaker {main_other[1:]}":
        fail(f"{main_other} shows as {names.get(main_other)!r}")
    if median >= LAG_MEDIAN_S:
        fail(f"median lag {median:.2f} s is not under {LAG_MEDIAN_S:.0f} s")
    passed(f"W13 {SLUG} {100 * own_share:.1f}% of its long turns, the other voice {100 * one_voice:.1f}% one voice and "
           f"{100 * mistaken:.1f}% mistaken, {len(heard)} voices, median lag {median:.2f} s")


if __name__ == "__main__":
    main()
