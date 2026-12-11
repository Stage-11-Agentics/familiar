"""W13 The words with speakers on: telling who speaks costs neither the transcript's words nor its pace.

S2's run and S2's bars, with FAMILIAR_VOICES set (the voice model, nobody enrolled): the talk fixture is replayed at
2x to a server with `--stt whisper --listener off`. With speakers on, Whisper also times each word and a chunk is cut
into a line per voice, so this is the run that would show a word lost or moved by either. Then, on the final lines:

- the words are S2's: WER against the reference within 2x of offline whisper-large-v3 on the same clip;
- the pace is S2's: the median lag from speech to its line is under S2's bar;
- speakers were in fact on: the server says so (`voices` in its log), at most 3 lines went out without the voice
  model (`voices_missed`), and at least 85% of the lines' seconds carry `speaker` and `speaker_name`;
- the talk is mostly one voice (the reference gives one speaker 94% of it): one voice of the session holds at least
  85% of the seconds that carry a speaker, and at most 6 voices are heard in all.

Run: `checks/on_atlas.sh w13_words.py`. Budget: about 240 s. No model spend.
"""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from familiar import speakers
from lib import (
    LAG_MEDIAN_S,
    WER_FACTOR,
    check_env,
    fail,
    familiar,
    fixture,
    last_json,
    parse_local,
    passed,
    read_jsonl,
    server,
    temp_home,
    wer,
)
from w13_diarize import MISSED_MAX, TOLD, voice_model

SPEED = 2.0
MAIN_VOICE, VOICES_MAX = 0.85, 6


def main() -> None:
    clip = fixture("talk.flac")
    ref_txt, offline_txt = clip.with_suffix(".ref.txt"), clip.with_suffix(".offline-large-v3.txt")
    for p in (ref_txt, offline_txt):
        if not p.exists():
            fail(f"missing {p}")
    ref = ref_txt.read_text()
    baseline = wer(ref, offline_txt.read_text())

    with temp_home() as home:
        folder = home / "voices"
        voice_model(folder)
        env = check_env(home, extra={"FAMILIAR_VOICES": str(folder)})
        with server(env, "--stt", "whisper", "--listener", "off") as srv:
            cp = familiar(["replay", str(clip), "--speed", str(SPEED), "--realm", "personal", "--canon", "private",
                           "--input", "file", "--server", srv["ws"]], env, timeout=420)
            if cp.returncode != 0:
                fail(f"replay exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
            session = Path(last_json(cp.stdout)["session_dir"])
        events = read_jsonl(session / "events.jsonl")
        lines = [m for m in speakers.resolved(read_jsonl(session / "transcript.jsonl"), events) if m.get("final")]
        log = (home / "serve.log").read_text(errors="replace")

    if not lines:
        fail("no final transcript lines")
    if "speakers_error" in log:
        fail("the server logged speakers_error")
    said = [json.loads(row) for row in log.splitlines() if row.startswith("{") and '"event": "voices' in row]
    state = next((r for r in said if r.get("event") == "voices"), None)
    if state is None or state.get("on") is not True:
        fail(f"the server did not say its voices are on: {state}")
    missed = [r for r in said if r.get("event") == "voices_missed"]
    if len(missed) > MISSED_MAX:
        fail(f"{len(missed)} lines went out without the voice model ({sorted({str(r.get('why')) for r in missed})}), "
             f"over {MISSED_MAX}")

    stream = wer(ref, " ".join(m["text"] for m in lines))
    started = [e for e in events if e.get("kind") == "started"]
    if not started:
        fail("no `started` event in events.jsonl")
    t0 = parse_local(started[0]["at"], "started.at")
    lags = sorted((parse_local(m["emitted_at"], f"transcript {m.get('id')} emitted_at") - t0).total_seconds()
                  - float(m["audio_end"]) / SPEED for m in lines)
    median = statistics.median(lags)
    held: dict[str, float] = {}
    seconds = 0.0
    for m in lines:
        length = float(m["audio_end"]) - float(m["audio_start"])
        seconds += length
        if m.get("speaker"):
            held[m["speaker"]] = held.get(m["speaker"], 0.0) + length
    told = sum(held.values())
    if seconds <= 0 or told <= 0:
        fail(f"{len(lines)} lines hold {seconds:.1f} s, {told:.1f} s of it with a speaker")
    main_voice = max(held, key=lambda k: held[k], default=None)

    print(f"WER with speakers on={stream:.4f} offline={baseline:.4f} bar={WER_FACTOR * baseline:.4f}")
    print(f"lag median={median:.2f}s p90={lags[min(len(lags) - 1, int(0.9 * len(lags)))]:.2f}s over {len(lags)} lines")
    print(f"a speaker on {100 * told / seconds:.1f}% of the lines' seconds; voices heard: "
          + ", ".join(f"{k} {v:.0f}s" for k, v in sorted(held.items(), key=lambda kv: -kv[1]))
          + f"; {len(missed)} lines without the voice model")
    if stream > WER_FACTOR * baseline:
        fail(f"WER with speakers on {stream:.4f} exceeds 2x offline ({WER_FACTOR * baseline:.4f})")
    if median >= LAG_MEDIAN_S:
        fail(f"median lag {median:.2f} s is not under {LAG_MEDIAN_S:.0f} s")
    if told / seconds < TOLD:
        fail(f"a speaker on {100 * told / seconds:.1f}% of the lines' seconds, under {100 * TOLD:.0f}%")
    if main_voice is None or held[main_voice] / told < MAIN_VOICE:
        fail(f"the talk's main voice ({main_voice}) holds {100 * held.get(main_voice, 0.0) / max(told, 1e-9):.1f}% of "
             f"the seconds that carry a speaker, under {100 * MAIN_VOICE:.0f}%")
    if len(held) > VOICES_MAX:
        fail(f"{len(held)} voices heard in a talk of mostly one; the bar is {VOICES_MAX}")
    passed(f"W13 words: WER {stream:.4f} <= {WER_FACTOR * baseline:.4f} with speakers on, median lag {median:.2f} s, "
           f"{main_voice} holds {100 * held[main_voice] / told:.1f}% of {len(held)} voices")


if __name__ == "__main__":
    main()
