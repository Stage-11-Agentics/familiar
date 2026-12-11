"""S1 Audio is never lost: a realtime replay with 10% dropouts stores audio sample-identical to the source."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    audio_matches,
    check_env,
    decode_pcm,
    fail,
    familiar,
    fixture,
    last_json,
    one_session,
    passed,
    read_jsonl,
    server,
    sha,
    temp_home,
)


def main() -> None:
    clip = Path(sys.argv[1]) if len(sys.argv) > 1 else fixture("talk-2min.flac")
    source = decode_pcm(clip)
    with temp_home() as home:
        env = check_env(home)
        with server(env, "--stt", "off", "--listener", "off") as info:
            cp = familiar(["replay", str(clip), "--server", info["ws"], "--realtime", "--drop", "10%",
                           "--realm", "personal", "--canon", "private", "--input", "file"], env,
                          timeout=len(source) / 32000 * 1.6 + 60, check=True)
        out = last_json(cp.stdout)
        d = one_session(home, "personal")
        stored = (d / "audio.pcm").read_bytes() if (d / "audio.pcm").exists() else b""
        reconnects = [e for e in read_jsonl(d / "events.jsonl") if e.get("kind") == "reconnect"]
        print(f"source {len(source)} bytes {sha(source)[:12]}; stored {len(stored)} bytes {sha(stored)[:12]}; "
              f"reconnects: replay {out.get('reconnects')}, events {len(reconnects)}")
        problem = audio_matches(stored, source, read_jsonl(d / "events.jsonl"))
        if problem:
            fail(f"stored audio: {problem}")
        if (out.get("reconnects") or 0) < 3 or len(reconnects) < 3:
            fail("fewer than three dropouts were injected and recorded as `reconnect` events")
    passed(f"{len(source) / 32000:.0f} s replayed at realtime with dropouts; stored PCM is sample-identical")


if __name__ == "__main__":
    main()
