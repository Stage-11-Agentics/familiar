"""`familiar promises` and `familiar met` (PROTOCOL.md, w14): the weekend's promises and the people met, and each
promise as a draft email, which the operator sends or not. Nothing here sends mail.

The drafts step has three parts, because the promises live on the server's machine and the mail tool may live on
another: `familiar promises --drafts` (on the server's machine) writes a draft for each promise that has none,
`familiar promises --push` (where the mail tool is) hands each draft not yet saved to the draft command
(FAMILIAR_DRAFT_COMMAND; unset, each draft is written as a text file to an outbox folder and nothing is saved), and
`familiar promises --mark` (on the server's machine) records the saved draft's id, so a second run drafts nothing
twice. `scripts/promise-drafts` runs all three.

The draft command is any program that saves a draft and never sends: it is called as
`<command> --to ADDR --subject TEXT --body-file -` (plus `--dry-run` with `--dry-run`), the body on stdin, and prints
`saved draft <ID>` and, if it has one, `open: <URL>`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from familiar import clock as fclock
from familiar import ledger as fledger
from familiar import people as fpeople
from familiar.protocol import EXIT_FAILED, EXIT_REFUSED, REALMS, now_local
from familiar.store import familiar_home, realm_root

DRAFT_MODEL = "claude-opus-5-5"     # FAMILIAR_DRAFT_MODEL; `template` writes them without a model
DRAFT_EFFORT = "low"
SELF_ADDRESS = "operator@example.com"  # a draft's To until Atin puts the person's address there (none guessed)
DRAFT_WITHIN = 90.0
SAVED = re.compile(r"saved draft (\S+)")
OPEN = re.compile(r"open:\s+(\S+)")
NO_DASH = str.maketrans({"—": ",", "–": "-"})
AT_12 = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?\s*[Mm]\.?\s*$")   # `3:42 PM`, `3 pm`
AT_24 = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")                                 # `15:42`
# (w14) Where `met add` finds the people file when FAMILIAR_PEOPLE is unset: the deploy's setting in its deploy.json,
# which sits beside the deployed app (`<root>/app-<sha>/familiar/promises.py`), then serve.sh's default under $HOME.
DEPLOY_ROOT = Path(__file__).resolve().parents[2]
SERVE_PEOPLE = Path("familiar-fixtures/people/people.json")


PUSHED_FILE = "promises-pushed.jsonl"   # on the machine that ran `--push`: every draft its draft command saved
OUTBOX_DIR = "promises-outbox"         # (no draft command) where `--push` writes each draft as a text file
DRAFT_COMMAND_ENV = "FAMILIAR_DRAFT_COMMAND"


def drafts_dir(home: Path, realm: str) -> Path:
    return home / realm / "promises" / "drafts"


def draft_path(home: Path, realm: str, key: str) -> Path:
    return drafts_dir(home, realm) / (re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")


def _when(row: dict[str, Any]) -> str:
    try:
        when = dt.datetime.fromisoformat(str(row.get("when")))
    except ValueError:
        return ""
    return f"{when.strftime('%a %b')} {when.day}, {fledger.clock_label(when)}"


# --- listing -------------------------------------------------------------------------------------------------------

def line(row: dict[str, Any]) -> str:
    who = row.get("person") or "someone"
    owes = "Atin owes" if row.get("owner") == "atin" else f"{who} owes"
    held = f" [card held: {row['held']}]" if row.get("held") and row.get("held") != "known" else ""
    source = {"leave": " (left with his card)", "digest": " (from the conversation digest)"}.get(
        str(row.get("source")), "")
    quote = f"{'':<20} “{row.get('quote', '')}”"
    also = "".join(f"\n{'':<20} also heard, from the conversation digest: {d.get('what', '')}"   # (w18)
                   for d in row.get("also_heard") or [])
    return f"{_when(row):<20} {who:<22} {owes:<14} {row.get('what', '')}{source}{held}\n{quote}{also}"


def cmd_promises(args: argparse.Namespace) -> int:
    home = familiar_home()
    realms = [args.realm] if args.realm else list(REALMS)
    if args.mark:
        return mark(home, realms, args.mark)
    if args.push:
        return push(sys.stdin.read(), dry_run=args.dry_run, command=args.command, to=args.to,
                    record=home / PUSHED_FILE, outbox=home / OUTBOX_DIR)
    # (w18) A digest follow-up a ledger row holds is listed under it as also heard, and never drafted.
    rows = [r for realm in realms for r in fledger.promise_rows(home, realm, args.day, also=not args.drafts)]
    if args.drafts:
        composer = composer_for(os.environ.get("FAMILIAR_DRAFT_MODEL") or DRAFT_MODEL)
        out = []
        for row in rows:
            out.append(draft_for(home, row, composer))
        if args.json:
            print(json.dumps(out, ensure_ascii=False))
        else:
            for d in out:
                state = f"saved ({d['saved']['draft_id']})" if d.get("saved") else "not yet saved"
                print(f"{d['key']}: {d['subject']}  [{state}, {d['composed_by']}]\n{d['body']}\n")
        return 0
    if args.json:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
        return 0
    if not rows:
        print("No promises" + (f" on {args.day}." if args.day else " yet."))
        return 0
    for r in rows:
        print(line(r))
    return 0


def cmd_met(args: argparse.Namespace) -> int:
    if getattr(args, "met_command", None) == "add":
        return cmd_met_add(args)
    home = familiar_home()
    realms = [args.realm] if args.realm else list(REALMS)
    rows = [r for realm in realms for r in fledger.met_rows(home, realm, args.day)]
    if args.json:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
        return 0
    if not rows:
        print("Nobody met" + (f" on {args.day}." if args.day else " yet."))
        return 0
    for r in rows:
        tag = "" if not r.get("file") else " (in the people file)"
        tag += f" (added by {r.get('by')})" if r.get("source") == fledger.MANUAL else ""
        tag += " (from the conversation digest)" if r.get("source") == "digest" else ""   # (w18)
        print(f"{_when(r):<20} {r.get('name', ''):<22} {r.get('does') or '(said nothing about it)'}{tag}")
    return 0


def met_time(text: str, now: dt.datetime) -> dt.datetime:
    """(w14) `--at`: `3:42 PM`, `3 PM` or `15:42` on `now`'s day, or ISO 8601 (without an offset, local time); local
    time. Raises ValueError."""
    if m := AT_12.match(text):
        if not 1 <= int(m[1]) <= 12:
            raise ValueError(text)
        hour, minute = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0), int(m[2] or 0)
    elif m := AT_24.match(text):
        hour, minute = int(m[1]), int(m[2])
    else:
        return dt.datetime.fromisoformat(text.strip()).astimezone()
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def people_path() -> Path | None:
    """(w14) The people file `met add` reads: FAMILIAR_PEOPLE; else the one the deploy's server reads (the
    `FAMILIAR_PEOPLE` of deploy.json's `env`); else serve.sh's default, `$HOME/familiar-fixtures/people/people.json`,
    when it is there. None: no people file found."""
    named = os.environ.get("FAMILIAR_PEOPLE") or ""
    if not named:
        try:
            env = json.loads((DEPLOY_ROOT / "deploy.json").read_text()).get("env") or {}
            named = str(env.get("FAMILIAR_PEOPLE") or "") if isinstance(env, dict) else ""
        except (OSError, ValueError, AttributeError):
            named = ""
    if named:
        return Path(named).expanduser()
    default = Path.home() / SERVE_PEOPLE
    return default if default.is_file() else None


def cmd_met_add(args: argparse.Namespace) -> int:
    """(w14) `familiar met add "<name>"`: someone Atin met, recorded by hand or by an agent (PROTOCOL.md). The name
    or slug is looked up in the people file (`people_path()`), attendees and agents included: an exact slug is that
    entry; else one entry of that name is that person (`file` true), none mints `met-<name>`, two or more refuse (exit
    2). With no people file found it refuses (exit 2) unless `--stranger` says the person is not in it; `--stranger`
    with a name the file has refuses too. Prints one JSON line."""
    name = " ".join(args.name.split())
    if not fledger.folded(name):
        print("familiar met add: the name has no letters or digits", file=sys.stderr)
        return EXIT_REFUSED
    try:
        now = fclock.now()
    except ValueError as exc:
        print(f"familiar met add: FAMILIAR_CLOCK cannot be read: {exc}", file=sys.stderr)
        return EXIT_FAILED
    try:
        when = met_time(args.at, now) if args.at else now
    except ValueError:
        print(f"familiar met add: --at {args.at!r} is not a time: `3:42 PM`, `15:42` or ISO 8601", file=sys.stderr)
        return EXIT_REFUSED
    path = people_path()
    if path is None and not args.stranger:
        print("familiar met add: no people file found (FAMILIAR_PEOPLE, the deploy's deploy.json, or "
              f"~/{SERVE_PEOPLE}): set FAMILIAR_PEOPLE, or pass --stranger for someone not in it", file=sys.stderr)
        return EXIT_REFUSED
    try:
        people = fpeople.load(path) if path is not None else None
    except ValueError as exc:
        print(f"familiar met add: {exc}", file=sys.stderr)
        return EXIT_FAILED
    hits = fledger.file_people_named(people, name)
    if hits and args.stranger:
        slugs = ", ".join(str(p.get("slug")) for p in hits)
        print(f"familiar met add: {name!r} is in the people file ({slugs}); leave out --stranger", file=sys.stderr)
        return EXIT_REFUSED
    if len(hits) > 1:
        slugs = ", ".join(str(p.get("slug")) for p in hits)
        print(f"familiar met add: {name!r} is {len(hits)} people in the people file ({slugs}); give the slug",
              file=sys.stderr)
        return EXIT_REFUSED
    if hits:
        slug, file, name = str(hits[0]["slug"]), True, " ".join(str(hits[0]["name"]).split())
    else:
        slug, file = fledger.slug_for(name), False
    realm = getattr(args, "realm", None) or REALMS[0]
    action, row, path = fledger.add_manual(realm_root(realm, familiar_home()), name, slug, file, when, now_local(),
                                           note=args.note, by=args.by, keep_when=args.at is None)
    print(json.dumps({"ok": True, "action": action, "slug": slug, "file": file, "name": row["name"],
                      "day": row["day"], "path": str(path)}, ensure_ascii=False))
    return 0


# --- composing drafts ----------------------------------------------------------------------------------------------

DRAFT_FRAME = """[familiar: a draft email for Atin]
At {event} Atin made or heard the promise below, in conversation, and wants a draft email in his drafts \
that he will read and then send or not. Write the email he would send about it.

The promise, heard {when}{with_whom}:
- who owes it: {owes}
- what: {what}
- the words heard: "{quote}"{met}

Rules: from Atin, in his own plain voice, short and warm: two to five sentences. No em-dashes. Say nothing that the \
promise and the words heard do not say: no invented details, links, titles or plans. Where Atin must add something \
(a link, an attachment, a name or a date he did not give), write it in square brackets, like [link to the paper]. \
Open with "Hi {greet}," and sign "Atin". When the other party owes it, the email is a light, friendly reminder; when \
it is a suggestion that he meet someone, it asks the person who suggested it for the introduction.

Reply with one JSON object and nothing else: {{"subject": "...", "body": "..."}}"""


def frame(row: dict[str, Any], met_does: str = "") -> str:
    person = str(row.get("person") or "")
    first = person.split()[0] if person else "[name]"
    return DRAFT_FRAME.format(
        event=os.environ.get("FAMILIAR_EVENT") or "the conference", when=_when(row) or "this weekend",
        with_whom=f", talking with {person}" if person else "",
        owes="Atin" if row.get("owner") == "atin" else (person or "the other person"),
        what=row.get("what", ""), quote=str(row.get("quote", "")).replace('"', "'"),
        met=f"\n- what {person} said they do: {met_does}" if met_does else "", greet=first)


def template(row: dict[str, Any]) -> tuple[str, str]:
    """A draft with no model: the promise in plain words, with brackets for what Atin adds."""
    person = str(row.get("person") or "")
    first = person.split()[0] if person else "[name]"
    what = str(row.get("what") or "").rstrip(".")
    subject = "Following up from the conference"
    if row.get("owner") == "atin":
        body = f"Hi {first},\n\nGood to meet you. Following up as promised: {what}.\n\n[details]\n\nAtin"
    else:
        body = f"Hi {first},\n\nGood to meet you. A friendly reminder of what we talked about: {what}.\n\nAtin"
    return subject, body


FALLBACK = "template (the model failed)"   # a draft a later `--drafts` writes again, until it is saved
Composer = Callable[[dict[str, Any], str], tuple[str, str, str, dict[str, Any] | None]]


def composer_for(model: str) -> Composer:
    """(row, frame) -> (subject, body, composed_by, request row). `template` writes without a model; a model that
    fails or replies with something unreadable falls back to the template, so every promise gets a draft."""
    if model == "template":
        return lambda row, text: (*template(row), "template", None)

    state: dict[str, Any] = {}

    def compose(row: dict[str, Any], text: str) -> tuple[str, str, str, dict[str, Any] | None]:
        from familiar import canon as fcanon
        from familiar import listener as flistener
        try:
            if "backend" not in state:
                state["backend"] = flistener.LiveBackend(flistener._client(), model)
            realm, agent = str(row.get("realm") or "personal"), "gregorovich"
            canon = state.get("canon") or fcanon.load(fcanon.resolve_canon(realm, agent=agent))
            state["canon"] = canon
            config = fcanon.ListenerConfig(model=model, effort=DRAFT_EFFORT, max_output_tokens=4000)
            request = flistener.hour_cache(fcanon.build(canon, [{"role": "user", "content": text}], config))
            t0, at = time.monotonic(), now_local()
            answer = state["backend"].call(request, DRAFT_WITHIN)
            usage = {k: int((answer.usage or {}).get(k) or 0) for k in flistener.USAGE_KEYS}
            req = {"at": at, "model": model, "trigger": "draft", "step": "draft", **usage,
                   "usd": flistener.est_usd(model, usage, flistener.priced_usage(request, usage)),
                   "system_sha256": fcanon.system_sha256(canon), "latency_s": round(time.monotonic() - t0, 3),
                   "ok": answer.ok, "key": row.get("key")}
        except Exception as e:  # noqa: BLE001 - no model: the template still drafts it
            print(f"familiar promises: drafting {row.get('key')} with the template: {e!r}", file=sys.stderr)
            return (*template(row), FALLBACK, None)
        obj = _object(answer.text if answer.ok else "")
        subject = " ".join(str((obj or {}).get("subject") or "").split())
        body = str((obj or {}).get("body") or "").strip()
        if not subject or not body:
            return (*template(row), FALLBACK, req)
        return subject.translate(NO_DASH), body.translate(NO_DASH), model, req

    return compose


def _object(text: str) -> dict[str, Any] | None:
    for brace in re.finditer(r"\{", text or ""):
        try:
            obj, _ = json.JSONDecoder().raw_decode(text, brace.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and "body" in obj:
            return obj
    return None


def draft_for(home: Path, row: dict[str, Any], composer: Composer) -> dict[str, Any]:
    """The promise's draft: the one already written, else a new one, written to its file before it is returned. A
    draft the template wrote because the model failed is written again, until it is saved."""
    realm = str(row.get("realm") or "personal")
    path = draft_path(home, realm, str(row["key"]))
    if path.exists():
        old = json.loads(path.read_text())
        if old.get("composed_by") != FALLBACK or old.get("saved"):
            return old
    met = next((m for m in fledger.met_rows(home, realm) if row.get("slug") and m.get("slug") == row.get("slug")
                and m.get("source") not in (fledger.MANUAL, "digest")), {})   # (w14) a note written by hand, and
    # (w18) the digest's summary of what was said, are not their own words
    subject, body, by, req = composer(row, frame(row, str(met.get("does") or "")))
    person = str(row.get("person") or "")
    draft = {"key": row["key"], "realm": realm, "promise": row, "subject": subject, "body": body,
             "for": person, "composed_by": by, "composed_at": now_local(), "saved": None}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(draft, ensure_ascii=False, indent=1))
    os.replace(tmp, path)
    if req is not None:
        fledger.append_jsonl(drafts_dir(home, realm) / "requests.jsonl", req)
    return draft


# --- to the draft command, and back -----------------------------------------------------------------------------

def _outbox_file(outbox: Path, d: dict[str, Any], to: str, body: str) -> Path:
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{d.get('realm') or 'personal'}-{d.get('key')}") + ".txt"
    path = outbox / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"To: {to}\nSubject: {d.get('subject') or ''}\n\n{body}\n")
    os.replace(tmp, path)
    return path


def push(drafts_json: str, *, dry_run: bool = False, command: str | None = None, to: str = SELF_ADDRESS,
         record: Path | None = None, outbox: Path | None = None) -> int:
    """Each draft not yet saved, handed to the draft command (`command`, else FAMILIAR_DRAFT_COMMAND; the module's
    docstring gives its contract), To the operator's own address, and the first line says whom it is for: no address
    is guessed. Prints one JSON line per draft: {key, draft_id, open} or {key, error}; with `dry_run`, the command's
    `--dry-run` saves nothing. Never sends. With no draft command, each draft is written as a text file to `outbox`
    (default `<FAMILIAR_HOME>/promises-outbox`) and its line says `written`: nothing is saved or recorded. `record`
    (this machine's PUSHED_FILE): each save is written there the moment it is made, and a draft found there is never
    saved again (its line says `recorded`), so an interrupted run or a lost `--mark` costs nothing twice."""
    try:
        drafts = json.loads(drafts_json or "[]")
    except ValueError as e:
        print(f"familiar promises --push: the drafts are not JSON: {e}", file=sys.stderr)
        return 1
    cmd = shlex.split(command or os.environ.get(DRAFT_COMMAND_ENV) or "")
    if not cmd:
        outbox = outbox or familiar_home() / OUTBOX_DIR
    if cmd and record is not None and not dry_run:
        try:                                          # the record is writable before any draft is saved
            record.parent.mkdir(parents=True, exist_ok=True)
            with open(record, "a"):
                pass
        except OSError as e:
            print(f"familiar promises --push: cannot keep the record of saves at {record}: {e}", file=sys.stderr)
            return 1
    saved_before = {(r.get("realm"), r.get("key")): r for r in fledger.read_jsonl(record)} if record and cmd else {}
    failed = 0
    for d in drafts if isinstance(drafts, list) else []:
        if not isinstance(d, dict) or d.get("saved"):
            continue
        if d.get("composed_by") == FALLBACK:          # the next `--drafts` writes it again with the model
            print(json.dumps({"key": d.get("key"), "realm": d.get("realm"), "skipped": FALLBACK}), flush=True)
            continue
        before = saved_before.get((d.get("realm"), d.get("key")))
        if before is not None:
            print(json.dumps({"key": d.get("key"), "realm": d.get("realm"), "dry_run": dry_run, "recorded": True,
                              "draft_id": before.get("draft_id"), "open": before.get("open")}), flush=True)
            continue
        who = d.get("for") or "the person you promised"
        body = f"[For {who}: put their address in To, then delete this line.]\n\n{d.get('body', '')}"
        if not cmd:
            assert outbox is not None
            try:
                path = _outbox_file(outbox, d, to, body)
            except OSError as e:
                print(json.dumps({"key": d.get("key"), "error": repr(e)}), flush=True)
                failed += 1
                continue
            print(json.dumps({"key": d.get("key"), "realm": d.get("realm"), "dry_run": dry_run, "draft_id": None,
                              "written": str(path)}), flush=True)
            continue
        argv = [*cmd, "--to", to, "--subject", str(d.get("subject") or ""), "--body-file", "-"]
        if dry_run:
            argv.append("--dry-run")
        try:
            cp = subprocess.run(argv, input=body, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            print(json.dumps({"key": d.get("key"), "error": repr(e)}), flush=True)
            failed += 1
            continue
        saved, link = SAVED.search(cp.stdout or ""), OPEN.search(cp.stdout or "")
        if cp.returncode != 0 or (not dry_run and saved is None):
            print(json.dumps({"key": d.get("key"), "error": (cp.stderr or cp.stdout).strip()[-300:]}), flush=True)
            failed += 1
            continue
        got = {"key": d.get("key"), "realm": d.get("realm"), "dry_run": dry_run,
               "draft_id": saved.group(1) if saved else None, "open": link.group(1) if link else None}
        if record is not None and not dry_run:
            fledger.append_jsonl(record, {**got, "at": now_local()})
        print(json.dumps(got), flush=True)
    return 1 if failed else 0


def mark(home: Path, realms: list[str], pairs: list[str]) -> int:
    """`KEY=DRAFT_ID`: the promise's draft is saved, so no later run saves it again."""
    bad = 0
    for pair in pairs:
        key, _, draft_id = pair.partition("=")
        path = next((draft_path(home, r, key) for r in realms if draft_path(home, r, key).exists()), None)
        if path is None or not draft_id:
            print(f"familiar promises --mark: no draft for {key!r}", file=sys.stderr)
            bad += 1
            continue
        draft = json.loads(path.read_text())
        draft["saved"] = {"draft_id": draft_id, "at": now_local()}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(draft, ensure_ascii=False, indent=1))
        os.replace(tmp, path)
    return 1 if bad else 0
