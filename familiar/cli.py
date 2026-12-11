"""The `familiar` command: every subcommand PROTOCOL.md names, with its flags.

Each subcommand dispatches to `<module>.<function>(args) -> exit code` in its own module, so no later piece edits
this file. A module that is not on the run branch yet exits 1 with "not built yet". `rehearse` belongs to the lead
(checks/s9_rehearse.py).
"""
from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
from pathlib import Path

from familiar.protocol import (
    AGENTS,
    CANON,
    CANON_REFUSED,
    DECIDE_BY,
    EXIT_FAILED,
    MODES,
    PROPOSAL_TTL,
    REALMS,
    TYPED_PROPOSAL_TTL,
)

REPO = Path(__file__).resolve().parent.parent

DISPATCH = {
    "serve": ("familiar.server", "serve_main"),
    "replay": ("familiar.replay", "replay_main"),
    "listen": ("familiar.listener", "cmd_listen"),
    "request": ("familiar.canon", "cmd_request"),
    "digest": ("familiar.digest", "digest_main"),
    "archive": ("familiar.archive", "archive_main"),
    "voice": ("familiar.voices", "main"),
    "pages": ("familiar.pages", "cmd"),
    "leave": ("familiar.leave", "leave_main"),
    "night": ("familiar.night", "night_main"),
    "attended": ("familiar.attended", "attended_main"),
    "compare": ("familiar.compare", "cmd_compare"),
    "afterglow": ("familiar.afterglow", "afterglow_main"),
    "conversations": ("familiar.conversations", "conversations_main"),
    "feedback": ("familiar.help", "feedback_main"),
    "marks": ("familiar.help", "marks_main"),
    "myday": ("familiar.myday", "myday_main"),
    "programme": ("familiar.programme", "cmd_programme"),
    "room-talk": ("familiar.room_talk", "cmd_room_talk"),   # (w22 T1)
    "promises": ("familiar.promises", "cmd_promises"),
    "met": ("familiar.promises", "cmd_met"),
    "note": ("familiar.notes", "notes_main"),
    "sessions": ("familiar.sessions", "sessions_main"),
    "stop": ("familiar.sessions", "stop_main"),
}


def percent(value: str) -> float:
    """`10%` or `10` to 0.10."""
    v = float(value.strip().rstrip("%"))
    if not 0 <= v < 100:
        raise argparse.ArgumentTypeError(f"{value!r} is not a share between 0% and 100%")
    return v / 100


def only_canon(value: str) -> str:
    """`--canon`: only `private` is accepted, and it changes nothing; anything else is refused (exit 2)."""
    if value != CANON:
        raise argparse.ArgumentTypeError(f"{CANON_REFUSED}: the only canon is {CANON}, not {value!r}")
    return value


def proposal_ttl(value: str) -> float:
    """`--proposal-ttl`: finite seconds above 0, at most the server's bound; 0, negatives, nan and inf are refused."""
    from familiar.server import PROPOSAL_TTL_MAX, proposal_ttl_valid
    try:
        ttl = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number of seconds") from None
    if not proposal_ttl_valid(ttl):
        raise argparse.ArgumentTypeError(f"{value!r}: seconds above 0 and at most {PROPOSAL_TTL_MAX:g}")
    return ttl


def stt_mode(value: str) -> str:
    """`--stt`: whisper, fake, off, or script:<ref.json>."""
    if value in ("whisper", "fake", "off") or (value.startswith("script:") and len(value) > len("script:")):
        return value
    raise argparse.ArgumentTypeError(f"{value!r} is not whisper, fake, off or script:<ref.json>")


def since_arg(value: str):
    """`familiar feedback --since`, `familiar marks --since`: a date or a time, read by `familiar.help.since_arg`."""
    from familiar.help import since_arg as read_since
    return read_since(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="familiar", description="An agent's presence in the room.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="the server: /ws, the panel at /, the session store")
    p.add_argument("--host", action="append", help="an address to listen on, again for each more (all on one port; "
                   "127.0.0.1 when none; serve.sh gives loopback and Atlas's tailnet address)")
    p.add_argument("--port", type=int, default=8790, help="0 binds a free port")
    p.add_argument("--ready-file", type=Path, help="receives {url, ws, pid, warm_s} once ready")
    p.add_argument("--tls-cert", type=Path)
    p.add_argument("--tls-key", type=Path)
    p.add_argument("--stt", type=stt_mode, default="whisper", metavar="whisper|fake|off|script:<ref.json>")
    p.add_argument("--listener", choices=("live", "fake", "off"), default="live")
    p.add_argument("--energy", choices=("live", "fake", "off"), default=os.environ.get("FAMILIAR_ENERGY") or "off",
                   help="(w14) the room's energy every few minutes of talk: a model (live), no network (fake), or "
                        "none; default $FAMILIAR_ENERGY, else off")
    p.add_argument("--stub", action="store_true", help="the S0 stub: fake STT, fake listener, no other dependency")
    p.add_argument("--proposal-ttl", type=proposal_ttl, default=PROPOSAL_TTL, metavar="S",
                   help="seconds a proposal waits for Atin's accept before it expires")
    p.add_argument("--typed-proposal-ttl", type=proposal_ttl, default=TYPED_PROPOSAL_TTL, metavar="S",
                   help="(w16) the same, for a proposal that answers a line he typed")

    p = sub.add_parser("replay", help="stream a clip to a server as a client would")
    p.add_argument("clip", type=Path)
    p.add_argument("--server", required=True, help="ws(s)://host:port/ws")
    pace = p.add_mutually_exclusive_group()
    pace.add_argument("--realtime", action="store_true", help="same as --speed 1")
    pace.add_argument("--speed", type=float, help="times realtime; omitted: as fast as acks allow")
    p.add_argument("--drop", type=percent, default=0.0, help="share of the stream's duration spent disconnected")
    p.add_argument("--realm", choices=REALMS)
    p.add_argument("--canon", type=only_canon, help="private only (the default); anything else is refused")
    p.add_argument("--agent", choices=AGENTS, default="gregorovich")
    p.add_argument("--mode", choices=MODES, help="talk (the default) or casual")
    p.add_argument("--input", default="file")
    p.add_argument("--consent-at", type=float, metavar="S", help="send consent at clip second S")
    p.add_argument("--pause-at", type=float, metavar="S", help="send ai_out at clip second S")
    p.add_argument("--resume-at", type=float, metavar="S", help="send ai_in at clip second S")
    p.add_argument("--stop-after", type=float, metavar="S", help="stop the session at clip second S")

    p = sub.add_parser("listen", help="the listener over a reference transcript, on a simulated clock")
    p.add_argument("ref", type=Path, help='{"turns": [{"start", "end", "text"}]}')
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--realm", choices=REALMS, default=None, help="required: a session without a realm is refused")
    p.add_argument("--mode", choices=MODES, default="talk")
    p.add_argument("--people", type=Path, help="the people file for person cards (default: FAMILIAR_PEOPLE)")
    p.add_argument("--listener", choices=("live", "fake"), default="live")

    p = sub.add_parser("request", help="print the listener's request JSON; no network")
    p.add_argument("--realm", required=True)
    p.add_argument("--transcript", type=Path, required=True)

    p = sub.add_parser("digest", help="the day's digest from its sessions")
    p.add_argument("--day", required=True, metavar="YYYY-MM-DD")

    p = sub.add_parser("archive", help="copy sessions to FAMILIAR_ARCHIVE_DEST")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--day", metavar="YYYY-MM-DD", help="the day's sessions")
    which.add_argument("--due", action="store_true",
                       help="(w11) every session up to --until whose verified copy is missing or older; verified")
    which.add_argument("--session", metavar="FOLDER",
                       help="(w18) one session folder (<realm>/sessions/<day>/<id> under FAMILIAR_HOME); verified")
    p.add_argument("--until", metavar="YYYY-MM-DD", help="with --due: the last day (default yesterday)")
    p.add_argument("--verify", action="store_true", help="compare sha256 of every file on both sides")

    p = sub.add_parser("voice", help="(w13) the voices the transcript knows by name (FAMILIAR_VOICES)")
    p.add_argument("--voices", metavar="FOLDER", help="the voices folder (default FAMILIAR_VOICES)")
    voice = p.add_subparsers(dest="voice_command", required=True)
    voice.add_parser("list", help="the model and the enrolled voices")
    e = voice.add_parser("enroll", help="enrol a voice from transcript lines it spoke")
    e.add_argument("slug", help="the voice's id on transcript lines (atin)")
    e.add_argument("name", help="the name its lines show under (Atin)")
    e.add_argument("--from", dest="source", action="append", required=True, metavar="SESSION:LINES",
                   help="a session id and the numbers of lines the voice spoke alone (t7 is 7): <id>:1-42,127")

    p = sub.add_parser("pages", help="(w14) talk pages: list, make one from a record, share, take down, mark seen")
    p.add_argument("action", nargs="?", choices=("list", "due", "make", "share", "down", "seen", "sweep"),
                   default="list")
    p.add_argument("target", nargs="?", help="make: an attended record (path or id); share, down, seen: a page id")
    p.add_argument("--model", help="make: the model (default FAMILIAR_PAGES_MODEL, else claude-opus-5-5; fake: none)")
    p.add_argument("--changes", type=int, default=0, help="seen: how many changes the speaker asked for")
    p.add_argument("--again", action="store_true", help="make: make a failed or skipped page again")

    p = sub.add_parser("leave", help="(w14) the leave-behind's line for the last conversation of a session")
    p.add_argument("--session", default="latest", help="a session id, or latest (the default)")
    p.add_argument("--with", dest="with_", metavar="NAME", help="the person Atin is leaving his card with")
    p.add_argument("--minutes", type=int, default=10, choices=range(1, 31), metavar="1-30",
                   help="the transcript read, before its newest line (default 10)")
    p.add_argument("--tz", help="the zone whose clock the head reads (default: the line's own)")

    p = sub.add_parser("night", help="(w14) the Undertow and the Morning Star: what stands, or write one by hand")
    p.add_argument("what", choices=("status", "undertow", "morning-star"))
    p.add_argument("--day", metavar="YYYY-MM-DD",
                   help="the Undertow's day (default today); the Morning Star's morning (default the next one: today "
                        "before noon, else tomorrow); status: the day to report")
    p.add_argument("--again", action="store_true", help="write it anew though one is written; the new one shows")
    p.add_argument("--print", dest="dry", action="store_true", help="write the request and print the card; no file")

    p = sub.add_parser("attended", help="(w14) the talks he attended; with an id, that talk's transcript")
    p.add_argument("id", nargs="?", help="a record's id, as listed (2026-12-06-1400-main-hall)")
    p.add_argument("--day", metavar="YYYY-MM-DD", help="that day's talks only")
    p.add_argument("--all", action="store_true", help="the ones he said were not his too")
    p.add_argument("--json", action="store_true", help="the records as JSON (a list without their lines; one whole)")
    p = sub.add_parser("compare", help="where the model and Jev differed in a session, and what each cost")
    p.add_argument("session_dir", type=Path, help="a session folder with a decisions.jsonl")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--html", type=Path, metavar="FILE", help="also write the report as one HTML page")
    p.add_argument("--replay", type=Path, metavar="REF",
                   help="first make session_dir: a reference transcript, or a past session's folder, through the "
                        "gated listener with the live models (needs Jev's client, not included in this release)")
    p.add_argument("--by", choices=DECIDE_BY, help="with --replay: who decides (default FAMILIAR_DECIDE_BY)")
    p.add_argument("--switch", action="append", metavar="SECONDS:BY",
                   help="with --replay: at that session second, decide by BY (may repeat)")
    p.add_argument("--speed", type=float, default=50.0, help="with --replay: the simulated clock's speed")
    p.add_argument("--realm", choices=REALMS, default="personal", help="with --replay")
    p.add_argument("--mode", choices=MODES, default="talk", help="with --replay")
    from familiar import afterglow
    afterglow.add_parser(sub)                             # (w14)
    from familiar import conversations
    conversations.add_parser(sub)                         # (w18)
    p = sub.add_parser("feedback", help="(w12) every feedback item Atin logged, newest first, across sessions")
    p.add_argument("--since", type=since_arg, metavar="DATE",
                   help="only items at or after DATE: YYYY-MM-DD (from its local start) or an ISO 8601 time")
    p.add_argument("--json", action="store_true", help="one JSON object per item, with its realm and session_id")

    p = sub.add_parser("marks", help='(w12) every moment Atin marked ("mark that"), newest first, across sessions')
    p.add_argument("--since", type=since_arg, metavar="DATE",
                   help="only marks at or after DATE: YYYY-MM-DD (from its local start) or an ISO 8601 time")
    p.add_argument("--json", action="store_true",
                   help="one JSON object per mark, with its realm, session_id and the lines heard just after it")
    p = sub.add_parser("sessions", help="(w12) every open session on this machine, newest first, from the files only")
    p.add_argument("--json", action="store_true", help="one JSON object per session, with its last audio and `live`")
    p = sub.add_parser("stop", help="(w12) ask this machine's running server to stop a live session")
    p.add_argument("session_id")
    p.add_argument("--port", type=int, help="the server's port (default FAMILIAR_PORT, else 8795)")
    p = sub.add_parser("promises", help="(w14) every promise heard, oldest first; and their drafts (never sent)")
    p.add_argument("--day", metavar="YYYY-MM-DD", help="only the promises of that day")
    p.add_argument("--realm", choices=REALMS, help="one realm (default every realm)")
    p.add_argument("--json", action="store_true", help="one JSON object per promise (with --drafts, one JSON list)")
    step = p.add_mutually_exclusive_group()
    step.add_argument("--drafts", action="store_true",
                      help="write a draft email for each promise without one (FAMILIAR_DRAFT_MODEL)")
    step.add_argument("--push", action="store_true",
                      help="save each draft (the JSON of --drafts --json, on stdin) not yet saved, with the draft "
                           "command (unset: write each to an outbox folder); never sends")
    step.add_argument("--mark", nargs="+", metavar="KEY=DRAFT_ID", help="record drafts the draft command saved")
    p.add_argument("--dry-run", action="store_true", help="with --push: the draft command's --dry-run, saves nothing")
    p.add_argument("--command", help="with --push: the draft command (default FAMILIAR_DRAFT_COMMAND; unset: off, "
                                     "each draft written to <FAMILIAR_HOME>/promises-outbox)")
    p.add_argument("--to", default="operator@example.com",
                   help="with --push: the drafts' To until the operator edits it")

    p = sub.add_parser("met", help="(w14) everyone who introduced themself, oldest first")
    p.add_argument("--day", metavar="YYYY-MM-DD", help="only those met that day")
    p.add_argument("--realm", choices=REALMS, help="one realm (default every realm)")
    p.add_argument("--json", action="store_true", help="one JSON object per meeting")
    met = p.add_subparsers(dest="met_command", metavar="add")
    a = met.add_parser("add", help="(w14) record someone Atin met: one row a person a day, a second updates it")
    a.add_argument("name", help="their name, or their slug in the people file")
    a.add_argument("--note", help="what to remember about them: their card's line (an update keeps it when unset)")
    a.add_argument("--by", help="who records it, an agent's name (default manual; an update keeps it when unset)")
    a.add_argument("--at", help="when: `3:42 PM` or `15:42` today on FAMILIAR_CLOCK, or ISO 8601 (default now)")
    a.add_argument("--realm", choices=REALMS, default=argparse.SUPPRESS, help="the realm (default personal)")
    a.add_argument("--stranger", action="store_true",
                   help="the person is not in the people file: record them even when no people file is found")

    from familiar import myday
    myday.add_parser(sub)
    from familiar import notes
    notes.add_parser(sub)                                 # (w21) familiar note add | list | rm
    from familiar import programme
    programme.add_parser(sub)
    from familiar import room_talk
    room_talk.add_parser(sub)                             # (w22 T1) familiar room-talk replay <session-id>

    p = sub.add_parser("rehearse", help="replay a fixture end to end (checks/s9_rehearse.py)")
    p.add_argument("clip", nargs="?")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "rehearse":
        cmd = [sys.executable, str(REPO / "checks" / "s9_rehearse.py")] + ([args.clip] if args.clip else [])
        return subprocess.call(cmd, cwd=REPO)
    if args.command == "compare" and args.replay:         # (w13) make the session first, then report on it
        from familiar import gate
        made = gate.cmd_replay(args)
        if made:
            return made
    module, name = DISPATCH[args.command]
    try:
        mod = importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name != module:
            raise
        mod = None
    fn = getattr(mod, name, None)
    if fn is None:
        print(f"familiar {args.command}: not built yet ({module}.{name})", file=sys.stderr)
        return EXIT_FAILED
    return int(fn(args) or 0)
