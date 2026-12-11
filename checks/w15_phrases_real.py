"""W15 Phrases, real: the no-AIs phrase list against what Atin's rooms really said (on Atlas, read only, in place).

Every real transcript on this machine goes through `rules.Watch` in order, one session at a time, as the server hears
it: Atin's sessions (`~/.familiar/<realm>/sessions/<date>/<id>/transcript.jsonl`, final lines) and the transcript-like
fixtures under `~/familiar-fixtures` (session copies, `*.ref.json` turns, `*segments.json`, a `*.ref.txt` with no
`.ref.json` beside it). None of them is a request for no AIs, so the statement is: zero leaves.

The room's words stay private: this prints only counts and, for a leave, the session and the line's id, never a word of
the text and never the words matched. Tune by reasoning about the corpora in tests/test_w15_phrases.py, not by reading
the line. Also printed, never a failure: talk descriptions that mark a talk (schedule ids), and how many lines would
leave on a word prefix (the phone reads its recognizer's volatile results, which are prefixes of the final line).
No model, no network, no writes. Run it with `checks/on_atlas.sh w15_phrases_real.py`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Iterable, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
from familiar import rules  # noqa: E402
from lib import FIXTURES, fail, passed  # noqa: E402

HOME = Path.home() / ".familiar"
Line = tuple[str, str]          # (line id, text)


def say(msg: str) -> None:
    print(msg, flush=True)


def _rows(path: Path) -> list[dict]:
    out = []
    for raw in path.read_text(errors="replace").splitlines():
        if raw.strip():
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            if isinstance(row, dict):
                out.append(row)
    return out


def transcript_lines(path: Path) -> list[Line]:
    """A session's final transcript lines, in the order they were written."""
    return [(str(r.get("id", i)), str(r.get("text") or "")) for i, r in enumerate(_rows(path))
            if r.get("type", "transcript") == "transcript" and r.get("final", True) is not False]


def ref_lines(path: Path) -> list[Line]:
    data = json.loads(path.read_text())
    turns = data.get("turns", []) if isinstance(data, dict) else data
    return [(f"t{i}", str(t.get("text") or "")) for i, t in enumerate(turns) if isinstance(t, dict)]


def segment_lines(path: Path) -> list[Line]:
    data = json.loads(path.read_text())
    segs = data.get("segments", []) if isinstance(data, dict) else data
    return [(f"s{s.get('id', i)}", str(s.get("text") or "")) for i, s in enumerate(segs) if isinstance(s, dict)]


def text_lines(path: Path) -> list[Line]:
    return [(f"l{i + 1}", x) for i, x in enumerate(path.read_text(errors="replace").splitlines()) if x.strip()]


def sources() -> Iterator[tuple[str, list[Line]]]:
    """(session label, lines): Atin's sessions by id, fixtures by their path under the fixtures folder."""
    for path in sorted(HOME.glob("*/sessions/*/*/transcript.jsonl")):
        yield f"{path.parts[-5]}/{path.parent.name}", transcript_lines(path)
    if not FIXTURES.is_dir():
        return
    for path in sorted(FIXTURES.rglob("transcript.jsonl")):
        yield f"fixtures/{path.parent.relative_to(FIXTURES)}", transcript_lines(path)
    for path in sorted(FIXTURES.rglob("*.ref.json")):
        yield f"fixtures/{path.relative_to(FIXTURES)}", ref_lines(path)
    for path in sorted(FIXTURES.rglob("*segments.json")):
        yield f"fixtures/{path.relative_to(FIXTURES)}", segment_lines(path)
    for path in sorted(FIXTURES.rglob("*.ref.txt")):
        if not path.with_name(path.name[: -len(".txt")] + ".json").exists():
            yield f"fixtures/{path.relative_to(FIXTURES)}", text_lines(path)


def leaves(lines: Iterable[Line]) -> list[str]:
    """The ids of the lines the server's Watch would leave on."""
    watch = rules.Watch()
    return [line_id for line_id, text in lines if watch.feed(text) is not None]


def prefix_leaves(lines: Iterable[Line]) -> list[str]:
    """The ids of the lines where a word prefix (a volatile result) would leave though the final line does not."""
    out, tail = [], ""
    for line_id, text in lines:
        words = rules.normalize(text).split()
        whole = rules.heard(f"{tail} {' '.join(words)}".strip())
        if whole is None:
            for k in range(1, len(words)):
                found = rules.heard(f"{tail} {' '.join(words[:k])}".strip())
                if found is not None and (not tail or rules.heard(tail) != found):
                    out.append(line_id)
                    break
        tail = " ".join(words[-rules.TAIL_WORDS:])
    return out


def descriptions() -> Iterator[tuple[str, str]]:
    """(talk id, description) from the room's schedule and people files."""
    people = FIXTURES / "people"
    sched = people / "schedule.json"
    if sched.exists():
        for i, s in enumerate(json.loads(sched.read_text()).get("sessions", [])):
            if isinstance(s, dict) and s.get("description"):
                yield f"schedule:{s.get('id', i)}", str(s["description"])
    pfile = people / "people.json"
    if pfile.exists():
        for i, p in enumerate(json.loads(pfile.read_text()).get("people", [])):
            for j, t in enumerate((p.get("talks") or []) if isinstance(p, dict) else []):
                if isinstance(t, dict) and t.get("description"):
                    yield f"people:{i}.talks.{j}", str(t["description"])


def main() -> None:
    sessions = lines_read = 0
    left: list[str] = []
    early: list[str] = []
    for label, lines in sources():
        sessions += 1
        lines_read += len(lines)
        left += [f"{label}#{x}" for x in leaves(lines)]
        early += [f"{label}#{x}" for x in prefix_leaves(lines)]
    if sessions == 0:
        fail(f"no real transcripts found under {HOME} or {FIXTURES} (this check runs on Atlas)")
    talks = list(descriptions())
    marked = [tid for tid, text in talks if rules.marks_no_ais(text)]
    say(f"descriptions: {len(talks)} read, {len(marked)} mark a talk without AIs"
        + (f": {', '.join(marked)}" if marked else ""))
    say(f"prefixes (the phone's volatile results): {len(early)} lines would leave on a word prefix"
        + (f": {', '.join(early)}" if early else ""))
    say(f"transcripts: {sessions} sessions, {lines_read} lines read, {len(left)} leaves")
    if left:
        fail(f"{len(left)} real lines leave (session#line): {', '.join(left)}")
    passed(f"{sessions} sessions, {lines_read} real lines through rules.Watch, 0 leaves")


if __name__ == "__main__":
    main()
