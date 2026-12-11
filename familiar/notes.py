"""(w21) Notes on people: what Atin writes about anyone, met or not (PROTOCOL.md, w21).

He writes a note about a person from the phone (the NOTE key on any person card: the `note` message), from CHAT (a
typed line that is a note: "Note on Wren van Halloway: ..." or "Note: Ben Okafor: ..."), or on Atlas
(`familiar note add`). Every note is a row of the realm's `notes.jsonl` (`$FAMILIAR_HOME/<realm>/notes.jsonl`),
append-only: read once and kept in memory, read again when the file changes underneath. A person card carries the
person's notes; `GET /people` lists everyone met and everyone noted; the listener's, the composer's and the deeper
look's user turns carry a short block of the notes of the people in the room. Never the people file, never a canon's
system prompt. Notes are private: they stay in FAMILIAR_HOME (and its nightly archive), and a log line names a note by
its id alone.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

from familiar import ledger as fledger
from familiar import people as fpeople
from familiar.protocol import EXIT_FAILED, EXIT_REFUSED, REALMS, now_local
from familiar.store import familiar_home, realm_root

ENV = "FAMILIAR_NOTES"
FILE = "notes.jsonl"
SLUG = "note-"                # someone in neither the people file nor the people met: `note-<name>`
KIND = "noted"                # such a person's `person.kind` on a card, and their `kind` in the People list
FILE_KIND, MET_KIND = "file", fledger.MET_KIND
SOURCES = ("key", "chat", "cli")   # what Familiar writes
FILE_SOURCE = "file"          # (Captain, 2:42 PM) the people file's own `atin_note`: read, never written or removed
FILE_ID = "file-"             # its id: `file-<slug>`
TEXT_MAX = 1000               # characters of a note
NAME_MAX = 120                # characters of a name as given
NAME_WORDS = 5                # a name in a typed note has at most this many words
CARD_NOTES = 5                # a card carries the newest this many
PICK_MAX = 6                  # a typed note whose name is several people shows at most this many of their cards
FEED_PEOPLE = 8               # a request's block names at most this many people
FEED_NOTES = 3                # and at most this many notes of each, the newest
FEED_CHARS = 300              # each cut to this many characters
NOTED_LISTED = "Noted, not met"
ON, OFF = ("on", "1", "yes", "true"), ("off", "0", "no", "false", "")
ID = re.compile(r"^n-[0-9a-z]{4,32}$")
FEED_HEAD = ("[familiar: his notes on people here] His own notes, written for himself about people in this room, "
             "named here or met today. Use one when that person is near or named (to remind him, or to connect); "
             "never read a note out as written, and never tell anyone he wrote it.")


# --- the switch ------------------------------------------------------------------------------------------------------

def setting() -> bool:
    """FAMILIAR_NOTES: `on` (also `1`, `yes`, `true`) or `off` (also unset, `0`, `no`, `false`). Raises ValueError on
    anything else, which stops `serve` at start."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in ON:
        return True
    if raw in OFF:
        return False
    raise ValueError(f"{ENV}={raw!r} is not on or off")


def on() -> bool:
    try:
        return setting()
    except ValueError:
        return False


def check() -> None:
    setting()


# --- the store -------------------------------------------------------------------------------------------------------

def path(realm: str, home: Path | None = None) -> Path:
    return realm_root(realm, home) / FILE


def slug_for(name: str) -> str:
    """`note-<name>`: the name's words, lower case, accents gone, joined by hyphens."""
    return SLUG + "-".join(fledger.folded(name))


def new_id() -> str:
    return "n-" + secrets.token_hex(5)


def clean_name(name: Any) -> str:
    return " ".join(str(name or "").split())[:NAME_MAX].strip()


def clean_text(text: Any) -> str:
    """His words as written: spaces in each line collapsed, at most one blank line in a row, at most TEXT_MAX."""
    lines = [" ".join(x.split()) for x in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    joined = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return joined[:TEXT_MAX].rstrip()


def local_at(value: Any) -> str | None:
    """An ISO 8601 time with its offset, as local time to the millisecond; None when it is not one."""
    try:
        when = dt.datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return when.astimezone().isoformat(timespec="milliseconds")


def log(event: str, **fields: Any) -> None:
    """One JSON line on stderr, as the server's: a note's id or a line number only, never a note's words."""
    print(json.dumps({"at": now_local(), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def _stamp(row: dict[str, Any]) -> float:
    try:
        return dt.datetime.fromisoformat(str(row.get("at"))).timestamp()
    except (TypeError, ValueError):
        return 0.0


class Store:
    """One realm's notes.jsonl, kept in memory and read again whenever the file changes underneath (another process:
    `familiar note add`). Safe from threads; appends hold an exclusive lock on the file."""

    def __init__(self, file: Path):
        self.path = file
        self._lock = threading.RLock()
        self._sig: tuple[int, int, int] | None = None
        self._read = False
        self._rows: list[dict[str, Any]] = []
        self._live: dict[str, dict[str, Any]] = {}
        self._refs: dict[str, dict[str, Any]] = {}
        self._file_rows: list[dict[str, Any]] = []      # the people file's `atin_note`s (`use_people`)

    def use_people(self, people: fpeople.People | None) -> None:
        """The people file's own notes: each entry's `atin_note` (a string, Atin's words, kept in the file by the
        event seat) is a note on that person, read-only: id `file-<slug>`, `source` `file`, `at` null. Each
        caller that reads the people file hands it here; the newest read stands."""
        rows = []
        for p in people.people if people is not None else []:
            slug, note = p.get("slug"), p.get("atin_note")
            if not isinstance(slug, str) or not slug or not isinstance(note, str) or people.by_slug.get(slug) is not p:
                continue
            text = clean_text(note)
            if text:
                rows.append({"at": None, "id": FILE_ID + slug, "slug": slug, "name": clean_name(p.get("name")) or slug,
                             "text": text, "source": FILE_SOURCE, "session_id": None, "deleted": False})
        with self._lock:
            self._file_rows = rows

    def _signature(self) -> tuple[int, int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return st.st_ino, st.st_size, st.st_mtime_ns

    def _fresh(self) -> None:
        sig = self._signature()
        if self._read and sig == self._sig:
            return
        rows: list[dict[str, Any]] = []
        if sig is not None:
            try:
                data = self.path.read_bytes()
            except OSError:
                return                                    # kept as last read; read again at the next look
            skipped = []
            for number, raw in enumerate(data.split(b"\n"), 1):
                if not raw.strip():
                    continue
                try:                                      # line by line: a torn or half-written line costs itself
                    row = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    skipped.append(number)
                    continue
                if isinstance(row, dict) and isinstance(row.get("id"), str):
                    rows.append(row)
            if skipped:
                log("notes_lines_skipped", lines=skipped[:20], count=len(skipped))
        self._sig, self._read, self._rows = sig, True, rows
        self._live, self._refs = {}, {}
        for row in rows:
            if row.get("deleted") is True:
                self._live.pop(row["id"], None)
            elif isinstance(row.get("slug"), str) and row["slug"] and isinstance(row.get("text"), str):
                self._live[row["id"]] = row
                if isinstance(row.get("ref"), str):
                    self._refs[row["ref"]] = row

    def rows(self) -> list[dict[str, Any]]:
        with self._lock:
            self._fresh()
            return list(self._rows)

    def live(self) -> list[dict[str, Any]]:
        """Every note not removed, the people file's first, then in the order written."""
        with self._lock:
            self._fresh()
            return self._file_rows + list(self._live.values())

    def notes(self, slug: str) -> list[dict[str, Any]]:
        """A person's notes, newest first."""
        rows = [r for r in self.live() if r.get("slug") == slug]
        return [r for _, r in sorted(enumerate(rows), key=lambda x: (_stamp(x[1]), x[0]), reverse=True)]

    def get(self, note_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._fresh()
            return self._live.get(note_id)

    def by_ref(self, ref: str) -> dict[str, Any] | None:
        """The note a `note` message with this `ref` stored (removed since included): a resend stores nothing."""
        with self._lock:
            self._fresh()
            return self._refs.get(ref)

    def names(self) -> dict[str, str]:
        """Every noted slug and the name its newest note gives."""
        out: dict[str, tuple[float, str]] = {}
        for r in self.live():
            at = _stamp(r)
            if r["slug"] not in out or at >= out[r["slug"]][0]:
                out[r["slug"]] = (at, clean_name(r.get("name")) or r["slug"])
        return {slug: name for slug, (_, name) in out.items()}

    def add(self, *, slug: str, name: str, text: str, source: str, session_id: str | None = None,
            at: str | None = None, ref: str | None = None, say_id: str | None = None) -> dict[str, Any]:
        """A note, appended. `text` is cut to TEXT_MAX. `ref`: the `note` message's (a resend keeps nothing);
        `say_id`: the `say` event of a note typed in CHAT (a restart while off the record finds it kept)."""
        return self.keep(slug=slug, name=name, text=text, source=source, session_id=session_id, at=at, ref=ref,
                         say_id=say_id)[0]

    def keep(self, *, slug: str, name: str, text: str, source: str, session_id: str | None = None,
             at: str | None = None, ref: str | None = None, say_id: str | None = None) -> tuple[dict[str, Any], bool]:
        """`add`, telling a resend: (the row, False) when appended; (the note this `ref` kept before, True) when one
        was, and nothing is written. The look for the ref and the append are one step, under the thread lock and the
        file's, so two links sending the same note at once keep it once."""
        assert source in SOURCES, source
        row = {"at": at or now_local(), "id": new_id(), "slug": slug, "name": clean_name(name) or slug,
               "text": clean_text(text), "source": source, "session_id": session_id, "deleted": False,
               **({"ref": ref} if ref else {}), **({"say_id": say_id} if say_id else {})}
        old = self._append(row, ref)
        return (old, True) if old is not None else (row, False)

    def kept(self, session_id: str, say_id: str) -> dict[str, Any] | None:
        """The note a session's typed line (its `say` event) kept, removed since included; None when none."""
        return next((r for r in self.rows() if r.get("session_id") == session_id and r.get("say_id") == say_id
                     and r.get("deleted") is not True), None)

    def remove(self, note_id: str) -> dict[str, Any] | None:
        """A note taken back: a later row with its id and `deleted: true`. The note it removed, or None when no note
        of that id stands. The people file's notes are never removed here."""
        if note_id.startswith(FILE_ID):
            return None
        with self._lock:
            old = self.get(note_id)
            if old is None:
                return None
            self._append({"at": now_local(), "id": note_id, "slug": old["slug"], "name": old.get("name") or "",
                          "deleted": True})
            return old

    def typed(self, session_id: str, say_ids: Iterable[str]) -> list[str]:
        """(d3; Astra on 1a756d96, item 6) The ids of the notes session `session_id`'s typed lines `say_ids` kept in
        CHAT (taken back since included): what `strike` takes, read first and changing nothing, so the strike's event
        can name them to the phone, which drops its copies (its notes cache)."""
        says = {str(x) for x in say_ids}
        if not says:
            return []
        from familiar.strike import STRIKE_LOCK_S
        if not self._lock.acquire(timeout=STRIKE_LOCK_S):  # (Astra on f5fcb1bc, item 1) on the server's loop, under
            raise OSError("the notes store is held by another writer")   # its lock, as `strike`: a second at most
        try:
            self._fresh()
            return sorted(self._typed(session_id, says))
        finally:
            self._lock.release()

    def _typed(self, session_id: str, says: set[str]) -> set[str]:
        return {str(r["id"]) for r in self._rows if r.get("session_id") == session_id and r.get("source") == "chat"
                and str(r.get("say_id")) in says}

    def strike(self, session_id: str, say_ids: Iterable[str]) -> int:
        """(d3; Astra on 9ea22921, item 8) The notes he typed in CHAT as lines a strike took (their `say` events,
        `say_ids`, of session `session_id`) out of notes.jsonl: every row of each (the note, and a later row of its id
        that took it back, which names the person), so nothing of the line stays. A note from the NOTE key or
        `familiar note add` was no line of the session and stays. The file is rewritten whole and atomically
        (`strike.rewrite`) under the store's lock and the file's, so no append is lost (`_append` looks again at the
        file it locked); the store reads it again. Returns the rows removed."""
        says = {str(x) for x in say_ids}
        if not says:
            return 0
        from familiar.strike import STRIKE_LOCK_S, rewrite
        deadline = time.monotonic() + STRIKE_LOCK_S       # (Astra on 1a756d96, item 12) on the server's loop, under
        if not self._lock.acquire(timeout=STRIKE_LOCK_S):  # the session's lock: waited for a second at most, then
            raise OSError("the notes store is held by another writer")   # OSError, never every session's audio
        try:
            try:
                fd = os.open(self.path, os.O_RDWR)        # never made here: no file, no note
            except FileNotFoundError:
                return 0
            try:
                while True:                               # polled, never a blocking wait
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise OSError("notes.jsonl is held by another writer") from None
                        time.sleep(0.002)
                self._read = False                        # read under the lock: another process may have written
                self._fresh()
                gone = self._typed(session_id, says)
                n = rewrite(self.path, lambda r: None if str(r.get("id")) in gone else r) if gone else 0
            finally:
                os.close(fd)                              # its lock with it
            self._read = False
            self._fresh()
        finally:
            self._lock.release()
        if n:
            log("notes_struck", notes=len(gone), rows=n)
        return n

    def _append(self, row: dict[str, Any], ref: str | None = None) -> dict[str, Any] | None:
        """One row, appended under an exclusive lock on the file. With `ref`, the file is read again under the lock
        first, and a note already kept with that ref is returned instead, nothing written. A file whose last line was
        cut short (a crash mid-append) gets a newline first, so that line never swallows this one. *(d3)* A file a
        strike replaced while this waited for its lock (`strike`) is let go and the new one opened, so the row is
        never written to the old."""
        line = (json.dumps(row, ensure_ascii=False) + "\n").encode()
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            while True:
                f = open(self.path, "a+b", buffering=0)
                try:
                    fcntl.flock(f, fcntl.LOCK_EX)
                    if os.fstat(f.fileno()).st_ino == os.stat(self.path).st_ino:
                        break
                except FileNotFoundError:
                    pass
                except BaseException:
                    f.close()
                    raise
                f.close()                                 # (d3) replaced meanwhile: its lock goes with it
            with f:
                try:
                    if ref:
                        self._read = False                # read under the lock: another process may have kept it
                        self._fresh()
                        old = self._refs.get(ref)
                        if old is not None:
                            return old
                    start = os.fstat(f.fileno()).st_size
                    torn = start > 0 and os.pread(f.fileno(), 1, start - 1) != b"\n"
                    data = memoryview((b"\n" if torn else b"") + line)
                    try:
                        while data:
                            data = data[f.write(data):]
                    except OSError:
                        f.truncate(start)                 # never half a row
                        raise
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)
            self._fresh()
        return None


_STORES: dict[str, Store] = {}
_STORES_LOCK = threading.Lock()


def store(realm: str, home: Path | None = None) -> Store:
    """The realm's store, one per file in a process."""
    file = path(realm, home or familiar_home())
    with _STORES_LOCK:
        key = str(file)
        if key not in _STORES:
            _STORES[key] = Store(file)
        return _STORES[key]


# --- who a note is about ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Who:
    """A person a note can be about: in the people file (`file`), met (`met`), or only noted (`noted`)."""

    slug: str
    name: str
    kind: str
    person: dict[str, Any] | None = None   # the people file's entry
    entry: Any = None                      # the ledger's Entry, for someone met


def _file_who(person: dict[str, Any]) -> Who:
    name = fpeople.text_field(person, "shown_as") or " ".join(str(person.get("name") or "").split())
    return Who(str(person["slug"]), name, FILE_KIND, person=person)


def known(slug: str, people: fpeople.People | None, weekend: fledger.Weekend | None, notes: Store | None) -> Who | None:
    """The person a slug names exactly: the people file's, someone met, or someone noted; None when none."""
    if not slug:
        return None
    person = people.by_slug.get(slug) if people is not None else None
    if person is not None:
        return _file_who(person)
    entry = weekend.entries.get(slug) if weekend is not None else None
    if entry is not None:
        return Who(slug, entry.name, MET_KIND, entry=entry)
    name = notes.names().get(slug) if notes is not None else None
    return Who(slug, name, KIND) if name is not None else None


def resolve(name: str, people: fpeople.People | None, weekend: fledger.Weekend | None,
            notes: Store | None) -> list[Who]:
    """Everyone a typed name may be, with no speech rules: the entry whose slug it is; else everyone whose whole name it
    is (case, accents and punctuation aside), in the people file (attendees and agents included, as `familiar met
    add` reads it), among the people met, and among the people noted; else, for one word, everyone whose first name it
    is, except attendees and agents (named only by the exact full name, w12, w14)."""
    typed = clean_name(name)
    key = fledger.folded(typed)
    if not key:
        return []
    exact = known(typed, people, weekend, notes)
    if exact is not None:
        return [exact]
    found: dict[str, Who] = {}
    for p in fledger.file_people_named(people, typed):
        found.setdefault(str(p["slug"]), _file_who(p))
    entries = list(weekend.entries.values()) if weekend is not None else []
    noted = notes.names() if notes is not None else {}
    for e in entries:
        if fledger.folded(e.name) == key:
            found.setdefault(e.slug, known(e.slug, people, weekend, notes) or Who(e.slug, e.name, MET_KIND, entry=e))
    for slug, nm in noted.items():
        if fledger.folded(nm) == key:
            found.setdefault(slug, known(slug, people, weekend, notes) or Who(slug, nm, KIND))
    if found or len(key) > 1:
        return list(found.values())
    for p in people.people if people is not None else []:
        if fpeople.kept_apart(p) or not p.get("slug") or people.by_slug.get(str(p["slug"])) is not p:
            continue
        if fledger.folded(fpeople.said_name(str(p.get("name") or "")))[:1] == key:
            found.setdefault(str(p["slug"]), _file_who(p))
    for e in entries:
        if not e.file and fledger.folded(e.name)[:1] == key:
            found.setdefault(e.slug, Who(e.slug, e.name, MET_KIND, entry=e))
    for slug, nm in noted.items():
        if slug.startswith(SLUG) and fledger.folded(nm)[:1] == key:
            found.setdefault(slug, Who(slug, nm, KIND))
    return list(found.values())


def for_new(name: str) -> Who:
    """Someone in neither the people file nor the people met: a new `note-` slug, the name as given."""
    name = clean_name(name)
    return Who(slug_for(name), name, KIND)


# --- a typed line that is a note (CHAT) ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Typed:
    """A typed line that may be a note: the name as typed and his words. `new_ok`: a name nobody is known by makes a
    new person (`note-<name>`) only when true: "Note on/about <Name>:" with two or more capitalised words of a name.
    Otherwise (`Note: <Name>:`, a lower-case or one-word name) it is a note only about someone already known, and
    else a line to the agents (decided once the name is looked up: `Live.read_note`)."""

    name: str
    text: str
    new_ok: bool


# (w21 repair 2, ruled by Merge and the Captain) Only the explicit forms make a note: "Note on <Name>: ...", "Note
# about <Name>: ..." and "Note: <Name>: ...", after at most a greeting ("Hey Familiar,") or "a quick". (w21 repair 3,
# B1) "Note:" needs its second colon right after the name: "Note: <words>" without one is never a note ("Note: Mark
# the time the keynote started" is the agents', whoever is called Mark). "Remember that ..." is no trigger at all:
# every such line is the agents', as before w21.
_LEAD = r"^\s*(?:(?:hey|hi|ok|okay|so|oh|familiar)[\s,.!:;]+)*(?:(?:a|my)\s+)?(?:quick\s+)?"
NOTE_ON = re.compile(_LEAD + r"note\s+(?:on|about)\s+(?P<rest>\S.*)$", re.I | re.S)
NOTE_COLON = re.compile(_LEAD + r"note\s*:\s*(?P<rest>\S.*)$", re.I | re.S)
# A name, an aside in brackets (`(@wrenhal)`), then a colon, a dash between spaces, or a comma, then his words.
SPLIT = re.compile(r"^(?P<name>[^:\n()–—,?]{1,120}?)\s*(?P<aside>\([^()\n]{0,80}\))?\s*"
                   r"(?P<mark>:|–|—|\s-\s|,)\s*(?P<text>\S.*)$", re.S)
_EDGE = "\"'“”‘’()[]{}.,;:!?"
_I_FORMS = frozenset({"i", "i'm", "im", "i'd", "i'll", "ill", "i've"})


def _capitalised(word: str) -> bool:
    w = word.lstrip(_EDGE)
    return bool(w) and w[0].isupper()


def _name_word(word: str) -> bool:
    """A capitalised word that may be part of a new person's name: two letters or more, or an initial (`W.`)."""
    letters = [c for c in word if c.isalpha()]
    return _capitalised(word) and (len(letters) >= 2 or (len(letters) == 1 and word.endswith(".")))


def _new_name(name: str) -> bool:
    """Whether a name nobody is known by may be a new person's: two or more capitalised name words (a particle
    between them aside), no possessive, no `I`."""
    words = name.split()
    if len(words) < 2 or not _name_word(words[0]) or not _name_word(words[-1]):
        return False
    for w in words:
        if re.search(r"['’]s$", w) or w.lower() in _I_FORMS:
            return False
        if not _name_word(w) and w.lower() not in fpeople.PARTICLES:
            return False
    return True


def read_typed(line: str) -> Typed | None:
    """The note a typed line may be, or None (a line to the agents): "Note on <name>: <words>" or "Note about <name>:
    <words>", the name ended by a colon, a dash between spaces, a comma or an aside in brackets (kept at the head of
    the words); or "Note: <name>: <words>", the name (and its aside) ended by a colon alone. Anything else, "Note:
    <words>" without that second colon and "Remember that ..." included, is a line to the agents as before w21; so is a
    line with a question mark in its name part (`Note on Wren? No, Sam: ...`), which is no explicit form. An explicit
    form is always a note, whatever question or bid its text holds, in any sentence (Captain, Dec 5)."""
    s = str(line or "").strip()
    for rx in (NOTE_ON, NOTE_COLON):
        m = rx.match(s)
        if m is None:
            continue
        split = SPLIT.match(m["rest"].strip())
        if split is None or not 1 <= len(split["name"].split()) <= NAME_WORDS:
            return None
        if rx is NOTE_COLON and split["mark"] != ":":
            return None                                    # (w21 repair 3, B1) "Note: Mark, the time ...": no note
        name, text = split["name"], split["text"]          # "Wren van Halloway (@wrenhal): ...", or lower case
        if split["aside"]:
            text = f"{split['aside']} {text}"
        new_ok = rx is NOTE_ON and _new_name(clean_name(name))
        name, text = clean_name(name), clean_text(text)
        if not fledger.folded(name) or not text:
            return None
        return Typed(name, text, new_ok)
    return None


# --- cards -------------------------------------------------------------------------------------------------------

def card_notes(rows: list[dict[str, Any]], n: int | None = CARD_NOTES) -> list[dict[str, Any]]:
    return [{"id": r["id"], "at": r.get("at"), "text": r.get("text") or ""} for r in (rows if n is None else rows[:n])]


def person_fields(notes: Store, slug: str) -> dict[str, Any]:
    """What a person card's `person` carries: `notes` (the newest CARD_NOTES, newest first) and `notes_count`."""
    rows = notes.notes(slug)
    return {"notes": card_notes(rows), "notes_count": len(rows)}


def which_text(name: str, n: int) -> str:
    """The answer to a typed note whose name is several people: its cards follow, each with NOTE."""
    return (f"{n} people are called {name}. Your note is not kept yet: tap NOTE on the right card below and send it "
            "there.")


def noted_person(who: Who) -> dict[str, Any]:
    return {"slug": who.slug, "name": who.name, "kind": KIND, "one_line": "", "listed_as": NOTED_LISTED}


def card(who: Who, notes: Store, people: fpeople.People | None, weekend: fledger.Weekend | None,
         heard: str = "mentioned") -> dict[str, Any]:
    """A person card's fields (`People.card`'s) for anyone a note can be about, its `person` carrying `notes` and
    `notes_count`. Someone only noted has `person.kind` `noted`, no photo, talks or links, and the text is their name
    and the newest note."""
    if who.kind == FILE_KIND and who.person is not None and people is not None:
        person = weekend.overlay(who.person) if weekend is not None else who.person
        out = people.card(person, heard, None)
    elif who.entry is not None and weekend is not None:
        out = weekend.card(who.entry, heard)
    else:
        person = noted_person(who)
        out = fpeople.People([person]).card(person, heard)
        out["person"]["kind"] = KIND
    fields = person_fields(notes, who.slug)
    out["person"].update(fields)
    if out["person"].get("kind") == KIND and fields["notes"]:
        words = f"{who.name}. Note: {fields['notes'][0]['text']}".split()
        out["text"] = " ".join(words[:fpeople.MAX_CARD_WORDS])
    return out


# --- the agents' block -----------------------------------------------------------------------------------------------

def names_in(text: str, names: dict[str, str]) -> list[str]:
    """The slugs whose whole name (two words or more) `text` says, in any case, word for word."""
    said = fpeople.words(text)
    out = []
    for slug, name in names.items():
        key = fledger.folded(name)
        if len(key) < 2:
            continue
        if any(tuple(said[i:i + len(key)]) == key for i in range(len(said) - len(key) + 1)):
            out.append(slug)
    return out


def _cut(text: str, n: int = FEED_CHARS) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[:n - 1].rstrip() + "…"


def _when(at: Any) -> str:
    try:
        when = dt.datetime.fromisoformat(str(at)).astimezone()
    except (TypeError, ValueError):
        return ""
    return f"{when:%a} {fledger.clock_label(when)}"


def block(notes: Store, slugs: Iterable[str], carried: Iterable[str] = ()) -> tuple[str, list[str]]:
    """The block a request's user turn carries: for each of `slugs` in order (named first, then met today, then the
    roster), the newest FEED_NOTES of their notes not already `carried` in the conversation, each cut to FEED_CHARS,
    for at most FEED_PEOPLE people. Returns the block ("" when there is nothing new) and the ids it carries."""
    done, skip = set(), set(carried)
    names = notes.names()
    lines: list[str] = []
    ids: list[str] = []
    for slug in slugs:
        if slug in done or slug not in names:
            continue
        done.add(slug)
        rows = [r for r in notes.notes(slug) if r["id"] not in skip][:FEED_NOTES]
        if not rows:
            continue
        said = "; ".join(f"\"{_cut(r.get('text') or '')}\"" + (f" ({_when(r['at'])})" if _when(r.get("at")) else "")
                         for r in rows)
        lines.append(f"- {names[slug]}: {said}")
        ids += [r["id"] for r in rows]
        if len(lines) >= FEED_PEOPLE:
            break
    return ("\n".join([FEED_HEAD, *lines]), ids) if lines else ("", [])


# --- the People list (GET /people) -----------------------------------------------------------------------------------

def people_list(notes: Store, people: fpeople.People | None, weekend: fledger.Weekend | None) -> list[dict[str, Any]]:
    """Everyone met and everyone noted, the newest first (by the later of their first meeting and newest note): `slug`,
    `name`, `kind` (`file`, `met` or `noted`), `met` and `met_at` (their first meeting, or null), `one_line`,
    `photo_url`, every note (`notes`, newest first) and `notes_count`."""
    out: dict[str, dict[str, Any]] = {}
    noted = notes.names()
    entries = list(weekend.entries.values()) if weekend is not None else []
    for e in entries:
        first = next((n.get("when") for n in e.notes if n.get("when")), None)
        out[e.slug] = {"slug": e.slug, "name": e.name, "kind": FILE_KIND if e.file else MET_KIND, "met": True,
                       "met_at": first, "one_line": e.line()}
    for slug, name in noted.items():
        if slug not in out:
            who = known(slug, people, None, notes) or Who(slug, name, KIND)
            out[slug] = {"slug": slug, "name": who.name, "kind": who.kind if who.kind == FILE_KIND else
                         (MET_KIND if slug.startswith(fledger.MET_SLUG) else KIND), "met": False, "met_at": None,
                         "one_line": fpeople.text_field(who.person, "one_line") if who.person else ""}
    for slug, row in out.items():
        person = people.by_slug.get(slug) if people is not None else None
        if person is not None:
            row["name"] = _file_who(person).name
            row["one_line"] = row["one_line"] if row["met"] and fledger.thin(person) else \
                fpeople.text_field(person, "one_line") or row["one_line"]
        row["photo_url"] = f"/people/{quote(slug, safe='')}/photo" if people is not None and people.photo_path(slug) \
            else None
        rows = notes.notes(slug)
        row["notes"], row["notes_count"] = card_notes(rows, None), len(rows)

    def newest(row: dict[str, Any]) -> float:
        stamps = [_stamp({"at": row.get("met_at")})] + [_stamp(n) for n in row["notes"][:1]]
        return max(stamps)

    return sorted(out.values(), key=newest, reverse=True)


def add_routes(app: Any) -> None:
    """`GET /people` (the People list) and `GET /people/<slug>/notes` (every note of one person), behind
    FAMILIAR_NOTES: off, both answer 404 `{"reason": "off"}`."""
    from aiohttp import web

    def realm_of(request: Any) -> str | None:
        realm = request.query.get("realm") or REALMS[0]
        return realm if realm in REALMS else None

    def context(realm: str) -> tuple[Store, fpeople.People | None, fledger.Weekend]:
        try:
            people = fpeople.from_env()
        except ValueError:
            people = None
        notes = store(realm)
        notes.use_people(people)
        return notes, people, fledger.Weekend.load(realm_root(realm), people)

    async def people_handler(request: Any) -> Any:
        if not on():
            return web.json_response({"reason": "off"}, status=404, headers={"Cache-Control": "no-store"})
        realm = realm_of(request)
        if realm is None:
            return web.json_response({"reason": "realm_invalid"}, status=400, headers={"Cache-Control": "no-store"})
        notes, people, weekend = context(realm)       # on the loop: the weekend's entries are the sessions' too
        return web.json_response({"people": people_list(notes, people, weekend)},
                                 headers={"Cache-Control": "no-store"})

    async def notes_handler(request: Any) -> Any:
        if not on():
            return web.json_response({"reason": "off"}, status=404, headers={"Cache-Control": "no-store"})
        realm = realm_of(request)
        if realm is None:
            return web.json_response({"reason": "realm_invalid"}, status=400, headers={"Cache-Control": "no-store"})
        notes, people, weekend = context(realm)
        slug = request.match_info["slug"]
        rows = notes.notes(slug)
        who = known(slug, people, weekend, notes)
        if who is None and not rows:
            return web.json_response({"reason": "unknown"}, status=404, headers={"Cache-Control": "no-store"})
        return web.json_response({"slug": slug, "name": who.name if who else slug, "notes": card_notes(rows, None),
                                  "notes_count": len(rows)}, headers={"Cache-Control": "no-store"})

    app.router.add_get("/people", people_handler)
    app.router.add_get("/people/{slug}/notes", notes_handler)


# --- the CLI: familiar note add | list | rm --------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    p = sub.add_parser("note", help="(w21) notes on people, met or not: add, list, rm")
    notes = p.add_subparsers(dest="note_command", metavar="add|list|rm", required=True)
    a = notes.add_parser("add", help="a note about someone, by name or slug")
    a.add_argument("name", help="their name, or their slug (the people file's, a met- or a note- slug)")
    a.add_argument("text", help="the note")
    a.add_argument("--realm", choices=REALMS, default=REALMS[0])
    a.add_argument("--new", action="store_true", help="someone in neither the people file nor the people met: a new "
                   "note- slug even when the name is a first name others share")
    ls = notes.add_parser("list", help="every note, newest first; with a name or slug, that person's")
    ls.add_argument("name", nargs="?")
    ls.add_argument("--realm", choices=REALMS, default=REALMS[0])
    ls.add_argument("--json", action="store_true", help="one JSON object per note")
    rm = notes.add_parser("rm", help="take a note back, by its id")
    rm.add_argument("id")
    rm.add_argument("--realm", choices=REALMS, default=REALMS[0])


def _cli_context(realm: str) -> tuple[Store, fpeople.People | None, fledger.Weekend]:
    from familiar import promises as fpromises  # the people file `familiar met add` reads
    found = fpromises.people_path()
    people = fpeople.load(found) if found is not None else None
    notes = store(realm)
    notes.use_people(people)
    return notes, people, fledger.Weekend.load(realm_root(realm), people)


def notes_main(args: argparse.Namespace) -> int:
    try:
        notes, people, weekend = _cli_context(args.realm)
    except ValueError as exc:
        print(f"familiar note: {exc}", file=sys.stderr)
        return EXIT_FAILED
    if args.note_command == "add":
        text = clean_text(args.text)
        if not fledger.folded(args.name) or not text:
            print("familiar note add: give a name (or slug) and the note's words", file=sys.stderr)
            return EXIT_REFUSED
        found = [] if args.new else resolve(args.name, people, weekend, notes)
        if len(found) > 1:
            slugs = ", ".join(w.slug for w in found)
            print(f"familiar note add: {clean_name(args.name)!r} is {len(found)} people ({slugs}); give the slug, or "
                  "--new for someone else", file=sys.stderr)
            return EXIT_REFUSED
        who = found[0] if found else for_new(args.name)
        row = notes.add(slug=who.slug, name=who.name, text=text, source="cli")
        print(json.dumps({"ok": True, "id": row["id"], "slug": who.slug, "name": who.name, "kind": who.kind,
                          "path": str(notes.path)}, ensure_ascii=False))
        return 0
    if args.note_command == "rm":
        if args.id.startswith(FILE_ID):
            print(f"familiar note rm: {args.id!r} is the people file's own note (`atin_note`); Familiar never removes "
                  "it: the event seat keeps that file", file=sys.stderr)
            return EXIT_REFUSED
        old = notes.remove(args.id)
        if old is None:
            print(f"familiar note rm: no note {args.id!r} stands", file=sys.stderr)
            return EXIT_REFUSED
        print(json.dumps({"ok": True, "id": args.id, "slug": old["slug"], "removed": True}, ensure_ascii=False))
        return 0
    rows = notes.live()
    if args.name:
        found = resolve(args.name, people, weekend, notes)
        slugs = {w.slug for w in found} | {args.name.strip()}
        rows = [r for r in rows if r["slug"] in slugs]
    rows = [r for _, r in sorted(enumerate(rows), key=lambda x: (_stamp(x[1]), x[0]), reverse=True)]
    if args.json:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
        return 0
    if not rows:
        print("No notes" + (f" on {args.name}." if args.name else " yet."))
        return 0
    for r in rows:
        print(f"{_when(r.get('at')):<16} {r.get('name', ''):<24} {r['id']:<14} {_cut(r.get('text') or '', 200)}")
    return 0
