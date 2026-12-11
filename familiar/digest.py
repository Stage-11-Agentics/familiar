"""The day, kept (S8): `familiar digest --day YYYY-MM-DD`.

One digest per realm with sessions that day, at $FAMILIAR_HOME/<realm>/digests/<day>.md, with four sections:
What was said, People met, Questions worth chasing, Follow-ups. One model request per realm, on the one canon (the
private canon, in either realm), the canon verbatim as the system prompt (Hearth's `build_request`);
the digest frame and the day's sessions go in the user turn. The request is a row in <realm>/digests/requests.jsonl.
A company digest reads and writes only under company/.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import math
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from familiar import attended as fattended
from familiar import canon as fcanon
from familiar import capture as fcapture
from familiar import leave as fleave
from familiar import rules as frules
from familiar import speakers as fspeakers
from familiar import talks as ftalks
from familiar.protocol import (
    AFTERGLOW,
    EXIT_FAILED,
    EXIT_OK,
    HELP,
    MARK,
    NIGHT_KINDS,
    NOTED,
    NOTICE,
    REALMS,
    now_local,
)
from familiar.store import Session, append_jsonl, read_jsonl

SECTIONS = ("What was said", "People met", "Questions worth chasing", "Follow-ups")
DIGEST_CARD = "conversations"   # (w18) the key a conversation digest's card carries (familiar.conversations)
EMPTY = "- Nothing noted."
BUDGET_CHARS = 500_000  # about 140k tokens of sessions; past it, the long sessions' lines are thinned, gaps marked

FRAME = """<familiar_digest>
Today, {day}, you were in the room with Atin through Familiar. Below are the day's sessions: what the microphone
heard (speech-to-text: it has errors), the cards you put on his phone, what he typed to you, and the line on each
contact card he left with someone (a promise in it is a follow-up). A line of speech may begin with who its voice
was taken for: `Atin:`, a person who gave their name, or `Speaker 2:` for a voice with no name. That is a machine's
guess from the sound of the voice, least sure on short lines; a line with no name could be anyone's. Times are local.
Write the day's digest for Atin in Markdown: exactly these four sections, in this order, nothing before the first.
## What was said
## People met
## Questions worth chasing
## Follow-ups
Under each, short bullets. Name people only as they were heard, and mark a guess as a guess. A section with nothing
in it gets one bullet that says so.
A line "(left: a speaker asked for no AIs ...)" is the record that you left a session, as the conference's rules ask:
say so in one bullet under What was said, with its times, and nothing more. You heard nothing while you were out;
never guess at it, and never ask Atin to recount it.
</familiar_digest>"""


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "event": f"digest.{event}", **fields}), file=sys.stderr, flush=True)


def realm_home(realm: str) -> Path:
    return fcanon.familiar_home() / realm


def day_sessions(realm: str, day: str) -> list[Path]:
    """The realm's session folders for a local day, in start order."""
    found = []
    for meta in (realm_home(realm) / "sessions" / day).glob("*/session.json"):
        try:
            found.append((json.loads(meta.read_text()).get("started_at") or "", meta.parent))
        except (OSError, ValueError):
            log("skip_session", path=str(meta.parent), reason="unreadable session.json")
    return [d for _, d in sorted(found)]


def hhmm(ts: str | None) -> str:
    return ts[11:16] if ts and len(ts) >= 16 else "--:--"


def hhmmss(ts: str | None) -> str:
    return ts[11:19] if ts and len(ts) >= 19 else "--:--:--"


def gap_line(gap: frules.Gap) -> str:
    """(w15) A no_ais gap as the digest says it: the reason and its local times."""
    talk = f" during {gap.talk['title']}" if gap.talk and gap.talk.get("title") else ""
    back = f"back on the record at {hhmm(gap.end)}" if gap.back and gap.end else \
        "not back on the record before the session ended"
    return f"[{hhmmss(gap.start)}] (left: a speaker asked for no AIs{talk}, at {hhmm(gap.start)}; {back})"


def his_to_the_app(d: Path) -> set[str]:
    """(w12, w14) The ids of a session's lines that were his words to the app, never the room's (W14 Leave's
    `leave.app_lines`: W12's desk replayed on the session's clock, a line a label claimed later included, and every
    line a feedback item or a mark kept). Empty for a folder that is not a session."""
    try:
        session = Session.open(d)
    except (OSError, ValueError, KeyError):
        return set()
    return fleave.app_lines(session, read_jsonl(d / "transcript.jsonl"), read_jsonl(d / "events.jsonl"))


VOICE = ("speaker", "speaker_name")


def told(d: Path) -> list[dict[str, Any]]:
    """(w13) A session's transcript rows as a model may read who spoke: each with the `speaker` and `speaker_name` its
    voice ended the session with (the `speakers` events applied), and with neither when the line was heard under the
    Chatham House rule (`attended.nameless`: a span of W15 Rules', or a talk whose record is under the rule), or when
    that cannot be known: it fails closed. A session no voice was told in is read as it is, its rules never read."""
    rows = fspeakers.resolved(read_jsonl(d / "transcript.jsonl"), read_jsonl(d / "events.jsonl"))
    if not any(r.get("speaker_name") for r in rows):
        return rows
    try:
        spans = fattended.nameless(d)
        capture = fcapture.CaptureClock.of_session(d) if spans else None
        if spans and capture is None:                     # no clock to say when a line was heard: no one is named
            spans = None
        early = ftalks.began_early(json.loads((d / "session.json").read_text())) if spans else 0.0   # begun offline
    except Exception as e:                                # whatever failed, no one is named
        log("names_withheld", path=str(d), error=type(e).__name__)
        spans, capture, early = None, None, 0.0
    return [{k: v for k, v in r.items() if k not in VOICE}
            if r.get("speaker_name") and ftalks.heard_in(spans, r, capture, early) else r for r in rows]


def session_rows(d: Path) -> list[str]:
    """One session as dated lines: transcript (final lines, (w13) each as `Name: text` when its voice was told and the
    line was not heard under the Chatham House rule, `told`), cards and says, merged in time order. (w14) Never his
    words to the app, said or typed. (w15) A speaker's request for no AIs is one line of its own (`gap_line`), its
    `ai_out` and `ai_in` said by it."""
    return [text for _, text, _ in session_entries(d)]


LINE, CARD, TYPED, EVENT, GAP, LEFT = "line", "card", "typed", "event", "gap", "left"   # (w18) an entry's source


def session_entries(d: Path) -> list[tuple[str, str, str]]:
    """(w18) `session_rows` with each row's time and source: `(at, text, what)`, `what` one of LINE (a transcript
    line), CARD (the agent's card), TYPED (his line to the agent), EVENT (`ai_out`, `ai_in`, `consent`), GAP (a no-AIs
    leave, `gap_line`) and LEFT (the line on a contact card he left). In time order, as `session_rows`. (w18) The
    conversation digest's own card is never one of the agent's."""
    rows: list[tuple[str, str, str]] = []
    his = his_to_the_app(d)
    events = read_jsonl(d / "events.jsonl")
    gaps = frules.gaps(events)
    for m in told(d):
        if m.get("final", True) and (m.get("text") or "").strip() and str(m.get("id")) not in his:
            who = f"{m['speaker_name']}: " if m.get("speaker_name") else ""
            rows.append((m.get("emitted_at") or "",
                         f"[{hhmmss(m.get('emitted_at'))}] {who}{m['text'].strip()}", LINE))
    cards = read_jsonl(d / "cards.jsonl")
    # (w13) the last card that names each id in `replaces`: a quick card the writer's card took the place of was the
    # same moment, so only the card that stood is the day's
    replaced_by = {c["replaces"]: i for i, c in enumerate(cards) if isinstance(c.get("replaces"), str)}
    for i, c in enumerate(cards):
        if replaced_by.get(c.get("id"), -1) > i:
            continue
        if c.get("kind") in (NOTICE, HELP, NOTED, MARK, "day"):
            continue                                      # (w8, w12) the server's or the app's, not the agent's; (w14)
        if c.get("kind") == "page":
            continue                                      # (w14) a talk page's card: the server's too
        if c.get("kind") == AFTERGLOW:
            continue                                      # (w14) only kept afterglows are the day's memory (below)
        if c.get("kind") in NIGHT_KINDS:
            continue                                      # (w14) Phosphor's night cards, not the agent's own
        if c.get(DIGEST_CARD):
            continue                                      # (w18) the conversation digest's card: the server's
        rows.append((c.get("emitted_at") or "", f"[{hhmmss(c.get('emitted_at'))}] (your card, {c.get('kind')}) "
                                                f"{(c.get('text') or '').strip()}", CARD))
    left_at = {g.left_at for g in gaps}
    back_at = {g.end for g in gaps if g.back}
    for e in events:
        if e.get("kind") == "say" and e.get("text") and not e.get("to") and str(e.get("id")) not in his:   # (w12)
            rows.append((e.get("at") or "", f"[{hhmmss(e.get('at'))}] (Atin typed) {e['text'].strip()}", TYPED))
        elif e.get("kind") == "ai_out" and e.get("at") in left_at \
                or e.get("kind") == "ai_in" and e.get("at") in back_at:
            continue                                      # (w15) said by its gap's line
        elif e.get("kind") in ("ai_out", "ai_in", "consent"):
            rows.append((e.get("at") or "", f"[{hhmmss(e.get('at'))}] ({e['kind']})", EVENT))
    rows += [(g.start, gap_line(g), GAP) for g in gaps]
    from familiar.leave import shown

    for left in shown(d):                                     # (w14) the line on each contact card he left
        if (left.get("line") or "").strip():
            who = f" with {left['with']}" if left.get("with") else ""
            rows.append((left.get("at") or "", f"[{hhmmss(left.get('at'))}] (Atin left his card{who}) "
                                               f"{left['line'].strip()}", LEFT))
    return sorted(rows, key=lambda r: r[0])


def thin(rows: list[str], budget: int, run: int = 20) -> list[str]:
    """Keep runs of `run` consecutive rows, evenly spaced, within a character budget; mark each gap. The last row
    is always kept."""
    total = sum(len(r) + 1 for r in rows)
    if total <= budget or not rows:
        return rows
    window = max(run + 1, math.ceil(run * total / budget))
    out: list[str] = []
    for start in range(0, len(rows), window):
        out += rows[start:start + run]
        skipped = len(rows[start + run:start + window])
        if skipped:
            out.append(f"[... {skipped} lines omitted ...]")
    if out[-1] != rows[-1]:
        out.append(rows[-1])
    return out


def shares(sizes: list[int], budget: int) -> list[int]:
    """Each session's part of the budget, by its size: smallest first, a session that fits in an even share of what is
    left keeps all of it, and the rest is shared evenly among the longer ones. So the short sessions of a day lose
    nothing to a long one, and a long one gets every character they leave."""
    out = [0] * len(sizes)
    left, n = budget, len(sizes)
    for i in sorted(range(len(sizes)), key=lambda i: sizes[i]):
        out[i] = min(sizes[i], left // n)
        left -= out[i]
        n -= 1
    return out


def sessions_block(sessions: list[Path]) -> str:
    parts = []
    rows_of = [session_rows(d) for d in sessions]
    budgets = shares([sum(len(r) + 1 for r in rows) for rows in rows_of], BUDGET_CHARS)
    for d, all_rows, budget in zip(sessions, rows_of, budgets, strict=True):
        meta = json.loads((d / "session.json").read_text())
        head = (f"<session id=\"{meta.get('session_id')}\" from=\"{hhmm(meta.get('started_at'))}\" "
                f"to=\"{hhmm(meta.get('stopped_at'))}\" input=\"{meta.get('input')}\">")
        rows = thin(all_rows, budget)
        parts.append(head + "\n" + ("\n".join(rows) if rows else "(nothing was heard)") + "\n</session>")
    return "\n\n".join(parts)


def user_turn(day: str, sessions: list[Path], realm: str | None = None) -> str:
    """The frame, the day's sessions and, (w14) with `realm`, the afterglows Atin kept that day."""
    from familiar.afterglow import kept_block
    kept = kept_block(realm, day) if realm else ""
    return (FRAME.format(day=day) + "\n\n<sessions>\n" + sessions_block(sessions) + "\n</sessions>"
            + (f"\n\n{kept}" if kept else ""))


def parse_sections(text: str) -> dict[str, str]:
    """The model's Markdown split by its `## ` headings, matched to SECTIONS leniently (case, punctuation)."""
    def key(s: str) -> str:
        return "".join(ch for ch in s.lower() if ch.isalnum())

    wanted = {key(s): s for s in SECTIONS}
    out: dict[str, list[str]] = {}
    current: str | None = None
    for line in (text or "").splitlines():
        if line.startswith("## "):
            current = wanted.get(key(line[3:]))
            if current is not None:
                out.setdefault(current, [])
                continue
        if current is not None:
            out[current].append(line)
    return {s: "\n".join(lines).strip() for s, lines in out.items()}


def render(day: str, realm: str, sessions: list[Path], sections: dict[str, str], row: dict[str, Any]) -> str:
    spans = []
    for d in sessions:
        meta = json.loads((d / "session.json").read_text())
        spans.append(f"{hhmm(meta.get('started_at'))} to {hhmm(meta.get('stopped_at'))}")
    head = [f"# Digest, {day} ({realm})", "",
            f"Written {now_local()} from {len(sessions)} session{'s' if len(sessions) != 1 else ''}: "
            f"{', '.join(spans)}. Model {row['model']}, ${row['usd']:.4f}.", ""]
    body = []
    for s in SECTIONS:
        body += [f"## {s}", "", sections.get(s) or EMPTY, ""]
    return "\n".join(head + body)


def request_row(model: str, usage: dict[str, Any], system_sha256: str | None = None) -> dict[str, Any]:
    from familiar.listener import est_usd

    usd = est_usd(model, usage)
    return {"at": now_local(), "model": model, "trigger": "digest",
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0),
            "cache_read_input_tokens": int(usage.get("cache_read_input_tokens") or 0),
            "cache_creation_input_tokens": int(usage.get("cache_creation_input_tokens") or 0),
            "usd": round(usd, 6), "card_id": None, "system_sha256": system_sha256}


LOCK_WAIT_S = 30.0       # (d3) how long a digest being written waits for the digests folder's lock
STRIKE_WAIT_S = 2.0      # (d3) how long a strike waits for it (a writer holds it only while it writes one file)


class StruckWhileWritten(RuntimeError):
    """(d3; Astra on 9ea22921, item 9) A strike took from a session the digest read while its model wrote."""


@contextlib.contextmanager
def _locked(folder: Path, wait_s: float) -> Iterator[None]:
    """(d3) The digests folder's lock (a flock on the folder itself: no file of its own), held while a digest is
    written and while a strike writes over one. Polled, never a blocking wait (as `conversations._locked`); OSError
    after `wait_s`."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise OSError(f"{folder.name} stayed locked for {wait_s:g} s") from None
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)                                      # its lock with it


def strikes_of(sessions: list[Path]) -> dict[str, int]:
    """(d3) The spans struck so far in each session (`strikes` in its session.json), to tell a strike that came while
    a digest of them was written. A session.json that cannot be read counts as -1: it is not known to be unchanged."""
    out: dict[str, int] = {}
    for d in sessions:
        try:
            out[str(d)] = len(json.loads((d / "session.json").read_text()).get("strikes") or [])
        except (OSError, ValueError, AttributeError):
            out[str(d)] = -1
    return out


def strike_day(realm_dir: Path, day: str, since: dt.datetime) -> bool:
    """(d3; Astra on 9ea22921, item 9) A strike in a session of `day`: the realm's digest of that day, when it was
    written since the span began (`since`, when its first audio came; one written before cannot hold it), is written
    over with a line that says it was struck and how to make it again. A digest is the model's whole text, and no part
    of it is known to be free of the span; it is never deleted, so the nightly copy to Vela, which deletes nothing,
    takes this over its old one. Under the digests folder's lock: a digest being written then checks the session's
    strikes as it is kept (`digest_realm`), and the strike is in session.json before this runs. Returns whether it
    was written over."""
    path = realm_dir / "digests" / f"{day}.md"
    if not path.exists():
        return False
    with _locked(path.parent, STRIKE_WAIT_S):
        try:
            if path.stat().st_mtime < since.timestamp():
                return False
        except FileNotFoundError:
            return False
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(f"# Digest, {day} ({realm_dir.name})\n\nStruck {now_local()}: a span of a session it read was "
                       f"struck at his word, and nothing of this digest is kept. Make it again from the sessions as "
                       f"they stand: `familiar digest --day {day}`.\n")
        os.replace(tmp, path)
    log("struck", realm=realm_dir.name, day=day)
    return True


def digest_realm(realm: str, day: str, backend, config) -> Path | None:
    """Write one realm's digest for the day; None when the realm had no sessions. Raises on a failed request. *(d3;
    Astra on 9ea22921, item 9)* A strike in a session it read while its model wrote: it is kept nowhere (its request's
    row stays, paid), logged `digest.struck_while_written`, and raises StruckWhileWritten; made again, it reads the
    sessions as they stand."""
    sessions = day_sessions(realm, day)
    if not sessions:
        return None
    struck = strikes_of(sessions)                         # (d3) before a word of them is read
    canon = fcanon.load(fcanon.resolve_canon(realm))
    request = fcanon.build(canon, [{"role": "user", "content": user_turn(day, sessions, realm)}], config)
    answer = backend.call(request)
    row = request_row(backend.model, answer.usage or {}, fcanon.system_sha256(canon))
    out_dir = realm_home(realm) / "digests"
    out_dir.mkdir(parents=True, exist_ok=True)
    append_jsonl(out_dir / "requests.jsonl", row)
    if not answer.ok:
        raise RuntimeError(f"the digest request failed: {answer.reason}")
    path = out_dir / f"{day}.md"
    with _locked(out_dir, LOCK_WAIT_S):
        if strikes_of(sessions) != struck:
            log("struck_while_written", realm=realm, day=day)
            raise StruckWhileWritten("a strike took from a session it read while it was written: make it again")
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(render(day, realm, sessions, parse_sections(answer.text), row))
        os.replace(tmp, path)
    log("written", realm=realm, path=str(path), sessions=len(sessions), usd=row["usd"])
    return path


def live_backend(config):
    from familiar.listener import LiveBackend, load_key
    from hearth import client as hclient

    return LiveBackend(hclient.make_client(load_key()), config.model)


def digest_main(args: argparse.Namespace, backend=None) -> int:
    day = args.day
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        print(f"familiar digest: --day must be YYYY-MM-DD, not {day!r}", file=sys.stderr)
        return EXIT_FAILED
    pending = [r for r in REALMS if day_sessions(r, day)]
    if not pending:
        log("nothing", day=day)
        print(json.dumps({"day": day, "digests": []}))
        return EXIT_OK
    try:
        config = fcanon.listener_config()
        backend = backend or live_backend(config)
    except Exception as e:  # noqa: BLE001 - no key or no config: say so and fail
        print(f"familiar digest: {e}", file=sys.stderr)
        return EXIT_FAILED
    written, failed = [], []
    for realm in pending:
        try:
            p = digest_realm(realm, day, backend, config)
            if p:
                written.append(str(p))
        except Exception as e:  # noqa: BLE001 - one realm's failure never hides the other's digest
            log("failed", realm=realm, error=str(e))
            failed.append(realm)
    print(json.dumps({"day": day, "digests": written, "failed": failed}))
    return EXIT_FAILED if failed else EXIT_OK
