"""W16 Wake Words: how often a real room's final transcript lines wake an agent (run on Atlas, where the sessions are:
`checks/on_atlas.sh w16_wake_rate.py`). Reads every session's transcript.jsonl under FAMILIAR_HOME (default
~/.familiar), never copies one, and prints the counts, then each line that woke (agent, its session's short id, the
first words of what he asked) and each "hey" + name line that did not, so a person can say which were his addresses.
Passes when it read lines; the verdict on each line is a person's.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from familiar import wake  # noqa: E402

WORDS = 8                 # of each line printed: no more than this many words


def short(text: str) -> str:
    words = text.split()
    return " ".join(words[:WORDS]) + (" ..." if len(words) > WORDS else "")


def main() -> None:
    home = Path(os.environ.get("FAMILIAR_HOME") or Path.home() / ".familiar").expanduser()
    files = sorted(home.glob("*/sessions/*/*/transcript.jsonl"))
    lines = woke = 0
    out, near = [], []
    for f in files:
        for raw in f.read_text(errors="replace").splitlines():
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            text = str(row.get("text") or "")
            if not text or row.get("final") is False:
                continue
            lines += 1
            w = wake.read(text)
            if w is not None:
                woke += 1
                out.append(f"  woke {w.agent:<11} {f.parent.name[-6:]}  {short(w.words or '(alone)')}")
            elif any(h.agent for h in wake._hits(wake._plain(text))):
                near.append(f"  not  {f.parent.name[-6:]}  {short(text)}")
    print(f"{len(files)} sessions, {lines} final lines: {woke} woke, {len(near)} 'hey' + a name that did not")
    print("\n".join(out + near))
    if not lines:
        print("FAIL: no lines read")
        sys.exit(1)
    print("PASS: w16 wake rate measured")


if __name__ == "__main__":
    main()
