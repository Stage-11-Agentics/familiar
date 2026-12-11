"""S2: the room becomes text. Streaming STT on the talk fixture: WER within 2x of offline whisper-large-v3,
median lag from speech to transcript under 5 s.

Usage: uv run --frozen python checks/s2_stt.py [clip]   (clip defaults to the talk fixture; its .ref.txt and
.offline-large-v3.txt must sit beside it)
"""
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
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

SPEED = 2.0


def main() -> None:
    clip = Path(sys.argv[1]) if len(sys.argv) > 1 else fixture("talk.flac")
    ref_txt = clip.with_suffix(".ref.txt")
    offline_txt = clip.with_suffix(".offline-large-v3.txt")
    for p in (clip, ref_txt, offline_txt):
        if not p.exists():
            fail(f"missing {p}")
    ref = ref_txt.read_text()
    baseline = wer(ref, offline_txt.read_text())

    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stt", "whisper", "--listener", "off") as srv:
            cp = familiar(["replay", str(clip), "--speed", str(SPEED), "--realm", "personal", "--canon", "private",
                           "--input", "file", "--server", srv["ws"]], env, timeout=420)
            if cp.returncode != 0:
                fail(f"replay exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
            session = Path(last_json(cp.stdout)["session_dir"])

        lines = [m for m in read_jsonl(session / "transcript.jsonl") if m.get("final")]
        if not lines:
            fail("no final transcript lines")
        hyp = " ".join(m["text"] for m in lines)
        stream = wer(ref, hyp)

        # Anchor: the session's `started` event marks when the replay began sending. Session audio second s
        # therefore arrived at started_at + s / SPEED (no pause in this run).
        started = [e for e in read_jsonl(session / "events.jsonl") if e.get("kind") == "started"]
        if not started:
            fail("no `started` event in events.jsonl")
        t0 = parse_local(started[0]["at"], "started.at")
        lags = []
        for m in lines:
            emitted = parse_local(m["emitted_at"], f"transcript {m.get('id')} emitted_at")
            lags.append((emitted - t0).total_seconds() - float(m["audio_end"]) / SPEED)
        lags.sort()
        median = statistics.median(lags)
        p90 = lags[min(len(lags) - 1, int(0.9 * len(lags)))]

    print(f"WER stream={stream:.4f} offline={baseline:.4f} bar={WER_FACTOR * baseline:.4f}")
    print(f"lag median={median:.2f}s p90={p90:.2f}s over {len(lags)} lines")
    if stream > WER_FACTOR * baseline:
        fail(f"streaming WER {stream:.4f} exceeds 2x offline ({WER_FACTOR * baseline:.4f})")
    if median >= LAG_MEDIAN_S:
        fail(f"median lag {median:.2f} s is not under {LAG_MEDIAN_S:.0f} s")
    passed(f"S2 WER {stream:.4f} <= {WER_FACTOR * baseline:.4f}, median lag {median:.2f} s")


if __name__ == "__main__":
    main()
