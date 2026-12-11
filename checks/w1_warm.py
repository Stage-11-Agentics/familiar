"""W1 Warm at serve: `familiar serve --stt whisper` loads and warms the speech-to-text model before it reports ready,
so the first final line of a fresh server arrives within S2's lag bar of its audio end.

Runs on Atlas only (MLX): `checks/on_atlas.sh w1_warm.py`. A fresh server (its own process, a temporary home, the
listener off) reports ready; then the first 40 s of the talk fixture are replayed in real time. Asserts: the ready
file names the seconds spent warming (`warm_s`, above zero); the first final line is emitted at most LAG_MEDIAN_S
after its audio end reached the server (session audio second s arrives at the `started` event plus s, in real time).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    LAG_MEDIAN_S,
    check_env,
    fail,
    familiar,
    fixture,
    last_json,
    on_atlas,
    parse_local,
    passed,
    read_jsonl,
    server,
    temp_home,
)

SECONDS = 40


def main() -> None:
    if not on_atlas():
        fail("W1 runs where MLX runs: `checks/on_atlas.sh w1_warm.py`")
    clip = fixture("talk.flac")
    with temp_home(prefix="familiar-w1-") as home:
        env = check_env(home)
        with server(env, "--stt", "whisper", "--listener", "off", ready_timeout=200) as srv:
            cp = familiar(["replay", str(clip), "--realtime", "--stop-after", str(SECONDS), "--realm", "personal",
                           "--input", "file", "--server", srv["ws"]], env, timeout=SECONDS + 120)
            if cp.returncode != 0:
                fail(f"replay exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
            session = Path(last_json(cp.stdout)["session_dir"])
        started = [e for e in read_jsonl(session / "events.jsonl") if e.get("kind") == "started"]
        lines = [m for m in read_jsonl(session / "transcript.jsonl") if m.get("final")]
        if not started or not lines:
            fail(f"the session has no `started` event or no final line ({len(lines)} lines)")
        t0 = parse_local(started[0]["at"], "started.at")
        first = min(lines, key=lambda m: m["emitted_at"])
        lag = (parse_local(first["emitted_at"], "emitted_at") - t0).total_seconds() - float(first["audio_end"])
        if lag > LAG_MEDIAN_S:
            fail(f"the first final line of a fresh server came {lag:.1f} s after its audio end (bar "
                 f"{LAG_MEDIAN_S:.0f} s): the model was not warm when the server reported ready")
        warm = srv.get("warm_s")
        if not isinstance(warm, (int, float)) or isinstance(warm, bool) or warm <= 0:
            fail(f"the ready file names no seconds spent warming speech-to-text: {json.dumps(srv, default=str)}")
    passed(f"warm at serve: {warm:.1f} s warming before ready; the first final line came {lag:.2f} s after its audio "
           f"end (bar {LAG_MEDIAN_S:.0f} s)")


if __name__ == "__main__":
    main()
