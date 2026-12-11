"""(w22 C) Conversation mode, the server's side: a guest talks with the session's agent through Atin's phone.

Atin's rulings (Sat Dec 5, 1:02 AM): the guest reads the answers on the phone's screen and nothing is spoken; the agent
is the full instance, the session agent's own canon verbatim as the system prompt, with the context a question of his
gets (where he is, the programme, the room's last lines), and one frame line in the user turn: a guest is speaking
through Atin's phone, and Atin is present.

The phone opens a conversation (`converse` {id, on: true, agent?, at?}), sends each turn as a `say` with `converse`
(and `heard` when its recognizer heard it), and ends it (`on: false`). Each turn goes to the model at once with the
conversation so far; turns that come while an answer is being written go together in the next request. The answer
comes back as an `answer` card carrying `converse` and `who`, to every client. A conversation ends on END, on the
guest's goodbye (after that turn's answer), after IDLE_S with no turn and no answer under way, off the record, or when
the session stops; one opened in its place closes it too. While one is open the room's listener, gate and deeper look
hold their cards (`Live._apply_reply`, held `converse`) and a wake word heard asks nothing; the transcript records as
always. Every row is in the session's converse.jsonl; each model call is a requests.jsonl row with trigger `converse`.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from familiar import canon as fcanon
from familiar import clock as fclock
from familiar import listener as fl
from familiar import strike as fstrike
from familiar import wake as fwake
from familiar.protocol import (
    BAD_MESSAGE,
    CARD,
    CONVERSE,
    LONG_MAX_WORDS,
    NO_ANSWER,
    NOTICE,
    error,
    message,
    now_local,
    ref_valid,
)
from familiar.store import CARDS, REQUESTS
from hearth import canon as hcanon
from hearth import stones

if TYPE_CHECKING:                                         # the server imports this module, never the other way
    from familiar.server import Conn, Live

SWITCH = "FAMILIAR_CONVERSE"            # `on`: the phone may open a conversation (the deploy's); off when unset
MODEL_ENV = "FAMILIAR_CONVERSE_MODEL"   # the model that answers (default Claude Opus 5.5), at FAMILIAR_COMPOSE_EFFORT
MODEL = "claude-opus-5-5"
FILE = "converse.jsonl"                 # the session's file: every open, turn, answer and close
IDLE_S = 90.0                           # seconds with no turn and no answer under way that end a conversation
ANSWER_WORDS = LONG_MAX_WORDS           # an answer's words at most: it is read on the screen, so it may run long
WHO_GUEST = "guest"                     # `who` of a turn's row; an answer's is the agent's name
# Why a conversation is closed: END, the guest's goodbye, IDLE_S, off the record, the session's stop, another opened
# in its place; and, answering an open or a turn it cannot take: switched off, no model, an id the server does not hold.
REASONS = ("end", "goodbye", "idle", "off_record", "stopped", "replaced", "off", "unavailable", "unknown")
OPEN, CLOSED = "open", "closed"
CLOSED_CODE = "converse_closed"         # the `error` code of a turn for a conversation that is not open (with its ref)
STRUCK = "struck"                       # (d3) an answer written from what a strike took: no card, no words kept
WHY = {**NO_ANSWER, STRUCK: "that stretch was struck"}   # what the guest's notice says, by reason

FRAME = ("[familiar: A guest is speaking with you through Atin's phone, and Atin is present. The guest reads your "
         "answers on its screen; nothing is spoken aloud. Their words come by speech-to-text (expect misheard words, "
         "names especially) or typed. Answer them in your own voice, plainly, in a few sentences unless they ask for "
         "more, and reply with only your words to them.]")
LINES_HEAD = "The room's last lines before the guest began (speech-to-text):"
AGAIN = "Please say it again."

# A goodbye: a short turn that takes leave and asks nothing.
GOODBYE = re.compile(r"\b(good ?-?bye|bye(?: ?-?bye)?|farewell|see you(?: later| around| soon)?|take care|so long|"
                     r"catch you later|nice (?:talking|chatting|meeting) (?:to|with) you)\b(?!-)", re.IGNORECASE)
GOODBYE_WORDS = 10


def log(event: str, **fields: Any) -> None:
    """One structured line on stderr. Never a guest's words: only ids, counts, reasons and times."""
    print(json.dumps({"at": now_local(), "component": "converse", "event": event, **fields}), file=sys.stderr,
          flush=True)


def on() -> bool:
    """FAMILIAR_CONVERSE: `on` (or `1`, `true`) lets the phone open a conversation; anything else, or unset, not."""
    return (os.environ.get(SWITCH) or "").strip().lower() in ("on", "1", "true")


def model() -> str:
    """The model that answers: FAMILIAR_CONVERSE_MODEL, resolved by Hearth's stones, default Claude Opus 5.5."""
    return stones.resolve((os.environ.get(MODEL_ENV) or MODEL).strip())


def is_goodbye(text: str) -> bool:
    """A short turn that takes leave ("thanks, bye!", "nice talking with you") and asks nothing."""
    return 0 < len(text.split()) <= GOODBYE_WORDS and "?" not in text and GOODBYE.search(text) is not None


def capped(body: str, limit: int = ANSWER_WORDS) -> str:
    """An answer of at most `limit` words, paragraphs kept: its whole sentences that fit when they come to half the
    limit or more, else its first words and an ellipsis."""
    flat = [(w, i) for i, p in enumerate(body.split("\n\n")) for w in p.split()]
    if len(flat) <= limit:
        return body
    cut = next((n for n in range(limit, limit // 2 - 1, -1)
                if flat[n - 1][0].rstrip("\"')”’").endswith((".", "?", "!"))), None)
    paras: list[list[str]] = []
    prev = None
    for w, i in flat[:cut if cut is not None else limit]:
        if i != prev:
            paras.append([])
            prev = i
        paras[-1].append(w)
    text = "\n\n".join(" ".join(p) for p in paras)
    return text if cut is not None else text.rstrip(",;:-") + "…"


def read_reply(text: str) -> tuple[str | None, str | None]:
    """A reply's words as the guest reads them: spaces collapsed within each paragraph, paragraphs kept, at most
    ANSWER_WORDS words (the text of a JSON object it wrote instead, if any); or None and why: `empty` or `nothing`."""
    raw = (text or "").strip()
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
        except ValueError:
            obj = None
        if isinstance(obj, dict) and isinstance(obj.get("text"), str):
            raw = obj["text"].strip()
    if not raw:
        return None, "empty"
    if fl.said_nothing(raw):
        return None, "nothing"
    return capped("\n\n".join(p for p in (" ".join(x.split()) for x in re.split(r"\n\s*\n", raw)) if p)), None


def said(texts: list[str]) -> str:
    """The guest's turns, each as its `<guest_says>`."""
    return "\n".join(f"<guest_says>{t.strip()}</guest_says>" for t in texts if t.strip())


def first_turn(room: str, stable: str, day: str, lines: list[tuple[float, str]], texts: list[str]) -> list[dict]:
    """A conversation's first user turn: the frame line, where he is and the programme (one block, cached for the
    hour), then his day now, the room's last lines before the guest began, and the guest's words."""
    head = "\n\n".join(x for x in (FRAME, room.strip(), stable.strip()) if x)
    shown = [(t, x) for t, x in lines if x.strip()]
    before = f"{LINES_HEAD}\n{fcanon.transcript_block(shown)}\n\n" if shown else ""
    return [{"type": "text", "text": head, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": f"{day}{before}{said(texts)}"}]


def settles(batch: list[Turn]) -> tuple[list[str], dict[str, Any]]:
    """The refs of `batch`'s turns, and what the card that settles them carries (`protocol.ref_fields`'s shape)."""
    refs = [t.ref for t in batch if t.ref]
    return refs, ({"ref": refs[-1]} if refs else {}) | ({"refs": refs} if len(refs) > 1 else {})


@dataclass
class Turn:
    ref: str | None
    text: str
    heard: bool
    # (d3; Astra on 9ea22921, item 4) when it reached the server: its converse.jsonl row's `at`, as a strike reads it
    at: dt.datetime = field(default_factory=lambda: dt.datetime.now().astimezone())


class Converse:
    """A session's conversation with a guest: at most one open at a time. Built with the session's `Live`, whose
    files, clients and listener it uses; the server calls `on_converse`, `turn`, `holds` and `close`."""

    def __init__(self, live: Live):
        self.live = live
        self.id: str | None = None                        # the open conversation's id; None when none is open
        self.agent = ""
        self.canon: hcanon.Canon | None = None
        self.sha = ""
        self.messages: list[dict] = []                    # the conversation so far: its answered turns and answers
        # (d3; Astra on 9ea22921, item 4) each answer in `messages`, in order: the turns it answered and when it was
        # written (its row's `at`); the turns a strike kept whose answers it took, asked with the next request as the
        # guest's earlier words; and each strike's `since`, in order (`struck_since`)
        self.answered: list[tuple[list[Turn], dt.datetime]] = []
        self.carried: list[Turn] = []
        self.strikes: list[dt.datetime] = []
        self.pending: list[Turn] = []                     # turns not yet asked
        self.goodbye = False                              # the guest took leave: closed after that turn's answer
        self.task: asyncio.Task | None = None             # the open conversation's request under way
        self.tasks: set[asyncio.Task] = set()             # every request under way, a closed conversation's included
        self.idle: asyncio.Task | None = None             # the IDLE_S watch
        self.last = 0.0                                   # the loop's time of the last open, turn or answer
        self.refs: dict[str, str | None] = {}             # a turn's ref -> the card that settled it (None: under way)
        self.closed: dict[str, str] = {}                  # a closed conversation's id -> why

    # state ----------------------------------------------------------------------------------------------------------

    def holds(self) -> bool:
        """The room's lanes hold their cards: a conversation is open."""
        return self.id is not None

    def state(self, cid: str, **more: Any) -> dict[str, Any]:
        """The `converse` message for conversation `cid` as it stands now."""
        if cid == self.id:
            return message(CONVERSE, id=cid, state=OPEN, agent=self.agent, **more)
        return message(CONVERSE, id=cid, state=CLOSED, reason=self.closed.get(cid, "unknown"), **more)

    def write(self, row: dict[str, Any]) -> None:
        """One converse.jsonl row; a full disk costs the row, never the conversation."""
        try:
            self.live.session.append(FILE, {"at": now_local(), **row})
        except OSError as e:
            log("write_error", session=self.live.sid, error=repr(e))

    async def tell(self, msg: dict[str, Any]) -> None:
        """A `converse` state to every client attached now (not kept for late ones: a turn for a closed one is told)."""
        async with self.live.lock:
            await self.live.fan_out(msg)

    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def struck(self, since: dt.datetime, until: dt.datetime | None = None) -> None:
        """(d3; the stack's verifier, N3c; Astra on 9ea22921, item 4) A span struck whose first audio reached the
        server at `since`, audio past whose end came at `until` (None, not known: every turn since `since` is taken
        for one within it). Nothing of it is left in the conversation's memory or queue, by `strike.strike_folder`'s
        rule for converse.jsonl: the answers written since `since` leave the model context (one may retell a turn or
        a line of the span, and the first one's context may have read the room's lines of it), and of their turns and
        those not yet asked, the guest's turns within the span go; those before it or after it stay, the answered
        ones asked with the next request as the guest's earlier words (their cards are not settled again), and a turn
        of the queue it took is answered with a notice. The answers written before `since` stay, with the context the
        first read (every line and turn of a span came after its first audio). A request under way that read its
        turns, lines or context after `since` shows nothing and keeps no words (`struck_since`, read in `answer`).
        Only a strike calls this."""
        def inside(t: Turn) -> bool:
            return t.at >= since and (until is None or t.at < until)
        self.strikes.append(since)
        kept = next((i for i, (_, at) in enumerate(self.answered) if at >= since), len(self.answered))
        later = [t for turns, _ in self.answered[kept:] for t in turns] + self.carried
        gone = [t for t in self.pending if inside(t)]
        answers = len(self.answered) - kept
        self.messages, self.answered = self.messages[:2 * kept], self.answered[:kept]
        self.carried = [t for t in later if not inside(t)]
        self.pending = [t for t in self.pending if not inside(t)]
        log("struck", session=self.live.sid, converse=self.id, answers=answers,
            turns=len(later) - len(self.carried) + len(gone), carried=len(self.carried))
        if gone and self.id is not None:                  # its card settles them: "that stretch was struck"
            task = asyncio.get_running_loop().create_task(self.no_answer(self.id, gone, STRUCK))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    def struck_since(self, n: int, began: dt.datetime) -> bool:
        """(d3; Astra on 9ea22921, item 4) Whether a strike after the first `n` may have taken what a request read by
        `began`: one whose span's first audio came by then."""
        return any(since <= began for since in self.strikes[n:])

    # open and close ---------------------------------------------------------------------------------------------------

    @staticmethod
    def backend(engine: Any) -> tuple[Any, fcanon.ListenerConfig] | None:
        """The backend and config of the model that answers: the session's composer when it is that model, else one
        made on the deciding backend's client (failing fast on an overload, as the composer does); None when neither
        can be had (a listener with no client)."""
        name = model()
        composer, cc = getattr(engine, "composer", None), getattr(engine, "compose_config", None)
        if composer is not None and cc is not None and cc.model == name:
            return composer, cc
        client = getattr(getattr(engine, "backend", None), "client", None)
        if client is None:
            return None
        return (fl.LiveBackend(client, name, retry=False),
                fcanon.ListenerConfig(model=name, effort=fcanon.compose_effort(),
                                      max_output_tokens=engine.config.max_output_tokens))

    def voice(self, agent: str) -> tuple[hcanon.Canon, str] | str:
        """The canon `agent` answers on, verbatim, and its sha256 (the session's own when it is the session's agent,
        else that agent's own private canon); or why no conversation may open now."""
        live = self.live
        if not on():
            return "off"
        if live.stopping or live.stopped:
            return "stopped"
        if live.ai_out:
            return "off_record"
        engine = getattr(live.listener, "engine", None)
        if engine is None or self.backend(engine) is None:
            return "unavailable"
        if agent == engine.agent:
            return engine.canon, fcanon.system_sha256(engine.canon)
        try:
            canon = fcanon.load(fcanon.agent_canon_path(agent))
        except fcanon.Refused as e:
            log("canon_refused", session=live.sid, agent=agent, error=str(e))
            return "unavailable"
        return canon, fcanon.system_sha256(canon)

    async def on_converse(self, conn: Conn, msg: dict[str, Any]) -> None:
        """The phone's `converse`: `on` true opens conversation `id` (an open one with another id closes, `replaced`),
        false ends it (`end`). Answered with its state; one that may not open is answered closed, with why."""
        cid, want, agent = msg.get("id"), msg.get("on"), msg.get("agent")
        if not ref_valid(cid) or not isinstance(want, bool) or not (agent is None or agent in fcanon.AGENTS):
            await conn.send(error(BAD_MESSAGE, "`converse` needs an id (1 to 64 of A-Z, a-z, 0-9, _ and -), `on` "
                                               f"(true or false) and an optional agent ({', '.join(fcanon.AGENTS)})"))
            return
        if cid == self.id:
            if want:
                await conn.send(self.state(cid))          # opened again: as it stands
            else:
                await self.close("end")
            return
        if not want:
            await conn.send(self.state(cid))              # closed already, or never held
            return
        agent = agent or str(self.live.meta.get("agent") or fcanon.AGENTS[0])
        got = self.voice(agent)
        if isinstance(got, str):
            self.closed.setdefault(cid, got)
            log("refused", session=self.live.sid, converse=cid, reason=got)
            await conn.send(message(CONVERSE, id=cid, state=CLOSED, reason=got))
            return
        if self.id is not None:
            await self.close("replaced")
        self.canon, self.sha = got
        self.closed.pop(cid, None)
        self.id, self.agent, self.messages, self.pending, self.goodbye, self.task = cid, agent, [], [], False, None
        self.answered, self.carried = [], []
        loop = asyncio.get_running_loop()
        self.last = loop.time()
        self.idle = loop.create_task(self.watch(cid))
        at = msg.get("at") if isinstance(msg.get("at"), str) and len(msg["at"]) <= 40 else None
        self.write({"converse": cid, "what": "open", "agent": agent, **({"tapped_at": at} if at else {})})
        log("open", session=self.live.sid, converse=cid, agent=agent)
        await self.tell(self.state(cid))

    async def close(self, reason: str) -> None:
        """Close the open conversation, if any, for `reason` (`REASONS`): the room's lanes show their cards again from
        here, and every client is told. An answer still being written is kept in the files but never shown; at the
        session's stop it is not waited for."""
        cid = self.id
        if cid is None:
            return
        self.id = None
        self.closed[cid] = reason
        if self.idle is not None and self.idle is not asyncio.current_task():
            self.idle.cancel()
        self.idle = None
        if reason == "stopped":
            for t in list(self.tasks):
                if t is not asyncio.current_task():
                    t.cancel()
        unasked, self.pending = self.pending, []
        if unasked:
            self.write({"converse": cid, "what": "unanswered", "reason": reason, "refs": settles(unasked)[0]})
        self.write({"converse": cid, "what": "close", "reason": reason,
                    "answered": sum(1 for m in self.messages if m.get("role") == "assistant")})
        log("close", session=self.live.sid, converse=cid, reason=reason)
        await self.tell(message(CONVERSE, id=cid, state=CLOSED, reason=reason))

    async def watch(self, cid: str) -> None:
        """IDLE_S with no turn and no answer under way closes conversation `cid`."""
        loop = asyncio.get_running_loop()
        while self.id == cid:
            left = self.last + IDLE_S - loop.time()
            if not self.busy() and left <= 0:
                await self.close("idle")
                return
            await asyncio.sleep(max(0.05, IDLE_S / 10 if self.busy() else left))

    # a turn -----------------------------------------------------------------------------------------------------------

    async def turn(self, conn: Conn, msg: dict[str, Any]) -> None:
        """A guest's turn: a `say` with `converse`. Taken only for the open conversation, and once per ref (a resend
        of one answered is sent its card again; of one under way, nothing). Its receipt goes to the sender; it is
        asked at once, or with the next request when one is under way."""
        cid, text, ref, heard = msg.get("converse"), msg.get("text"), msg.get("ref"), msg.get("heard")
        tags = {"ref": ref} if ref_valid(ref) else {}
        if not isinstance(text, str) or not text.strip() or (ref is not None and not ref_valid(ref)) \
                or not isinstance(cid, str) or not (heard is None or isinstance(heard, bool)):
            await conn.send(error(BAD_MESSAGE, "a turn is a `say` with non-empty text, an optional ref (1 to 64 of "
                                               "A-Z, a-z, 0-9, _ and -), `converse` (the open conversation's id) and "
                                               "an optional `heard` (true or false)", **tags))
            return
        if ref is not None and ref in self.refs:
            card_id = self.refs[ref]
            sent = self.live.sent_card(card_id) if card_id else None
            if sent is not None:
                await conn.send(sent)
            return
        if cid != self.id:
            await conn.send(self.state(cid))
            await conn.send(error(CLOSED_CODE, "that conversation is not open", **tags))
            return
        if ref is not None:
            self.refs[ref] = None
        at = now_local()                                  # (d3; Astra on 9ea22921, item 4) as a strike reads it
        t = Turn(ref, " ".join(text.split()), heard is True, fstrike.wall(at) or dt.datetime.now().astimezone())
        self.pending.append(t)
        self.last = asyncio.get_running_loop().time()
        self.write({"at": at, "converse": cid, "what": "turn", "who": WHO_GUEST, "text": t.text, **tags,
                    **({"heard": True} if t.heard else {})})
        self.goodbye = self.goodbye or is_goodbye(t.text)
        await conn.send(self.state(cid, **tags))
        if not self.busy():
            self.task = asyncio.get_running_loop().create_task(self.answer_all(cid))
            self.tasks.add(self.task)
            self.task.add_done_callback(self.tasks.discard)

    async def answer_all(self, cid: str) -> None:
        """Every pending turn of conversation `cid` answered, one request at a time, until none is left; then, if the
        guest took leave, it closes."""
        while self.id == cid and self.pending:
            batch, self.pending = self.pending, []
            try:
                await self.answer(cid, batch)
            except asyncio.CancelledError:
                raise
            except Exception as e:                        # never a turn without its card
                log("answer_error", session=self.live.sid, converse=cid, error=repr(e))
                await self.no_answer(cid, batch, "error")
        if self.id == cid and self.goodbye:
            await self.close("goodbye")

    async def answer(self, cid: str, batch: list[Turn]) -> None:
        """One request for `batch`, the guest's turns since the last answer: its row, then its card (or a notice)
        while the conversation is still open, else kept unshown."""
        live = self.live
        engine = live.listener.engine
        got = self.backend(engine)
        if got is None or self.canon is None:
            await self.no_answer(cid, batch, "error")
            return
        backend, config = got
        # (d3; Astra on 9ea22921, item 4) the strikes so far, and the guest's earlier words a strike kept unanswered
        n, carried = len(self.strikes), list(self.carried)
        turns = [*carried, *batch]
        texts = [t.text for t in turns]
        if self.messages:
            messages = [*self.messages, {"role": "user", "content": said(texts)}]
        else:                                             # the first: the frame line and the context, then the words
            stable, day = await asyncio.to_thread(fwake.programme_text, fclock.now(), personal=live.realm == "personal")
            messages = [{"role": "user", "content": first_turn(engine.room_text, stable, day, live.lines_near(""),
                                                               texts)}]
        began = dt.datetime.now().astimezone()            # (d3) all it sends is read by now
        request = fl.hour_cache(fcanon.build(self.canon, messages, config))
        answer, row = await engine._call(backend, request, CONVERSE, CONVERSE, engine.rules.answer_within)
        if self.struck_since(n, began):                   # (d3) a strike took a stretch what it read may hold
            words, why = None, STRUCK
            row = fstrike.no_queries(row) if row is not None else None   # its numbers and spend stay
        else:
            words, why = read_reply(fl.reply_text(answer, typed=True)) if answer.ok else (None, fl.failure(answer))
        card_id, at = None, now_local()                   # (d3; Astra on 9ea22921, item 4) as a strike reads it
        if words is not None and self.id == cid and not live.ai_out and not (live.stopping or live.stopped):
            self.messages = [*messages, {"role": "assistant", "content": answer.content}]
            mine = (turns, fstrike.wall(at) or dt.datetime.now().astimezone())
            self.answered.append(mine)
            self.carried = [t for t in self.carried if not any(t is c for c in carried)]
            card_id = await self.show(cid, words, batch)
            # (d3; Astra on 1a756d96, item 3) a strike took its card as it waited to go out (`Live.published` withheld
            # it): as an answer struck under way, nothing of its words is written or kept, and it leaves the memory
            # whatever its time (`struck` takes the answers written since the span began)
            if card_id in live.struck_cards:
                card_id, words, why = None, None, STRUCK
                row = fstrike.no_queries(row) if row is not None else None   # its numbers and spend stay
                gone = next((i for i, a in enumerate(self.answered) if a is mine), None)
                if gone is not None:
                    self.messages, self.answered = self.messages[:2 * gone], self.answered[:gone]
        if row is not None:
            row.update(system_sha256=self.sha, agent=self.agent, converse=cid, card_id=card_id, listener_id=None,
                       proposal_id=None)
            try:
                live.session.append(REQUESTS, row)
            except OSError as e:
                log("write_error", session=live.sid, error=repr(e))
            live.spend += float(row.get("usd") or 0)
        refs = settles(batch)[0]
        if card_id is not None:
            self.write({"at": at, "converse": cid, "what": "answer", "who": self.agent, "card_id": card_id,
                        "text": words, "refs": refs})
        elif words is not None:                           # closed, off the record or stopping while it was written
            why = self.closed.get(cid) or ("off_record" if live.ai_out else "stopped")
            self.write({"converse": cid, "what": "unshown", "reason": why, "text": words, "refs": refs})
        else:
            await self.no_answer(cid, batch, why or "error")
        log("answer", session=live.sid, converse=cid, turns=len(batch), shown=card_id is not None, reason=why,
            usd=round(float((row or {}).get("usd") or 0), 6), latency_s=(row or {}).get("latency_s"))
        if row is not None:
            await live.broadcast_status()

    async def card(self, cid: str, batch: list[Turn], **fields: Any) -> str:
        """A card of conversation `cid` settling `batch`'s turns, in cards.jsonl and on every client."""
        refs, tags = settles(batch)
        msg = message(CARD, id=self.live.new_id("c"), **fields, converse=cid, **tags, emitted_at=now_local())
        self.live.session.append(CARDS, msg)
        for r in refs:
            self.refs[r] = msg["id"]
        self.last = asyncio.get_running_loop().time()
        await self.live.publish(msg)
        return msg["id"]

    async def show(self, cid: str, text: str, batch: list[Turn]) -> str:
        """The answer's card, `who` (and `agent`) the agent."""
        return await self.card(cid, batch, kind="answer", text=text, who=self.agent, agent=self.agent)

    async def no_answer(self, cid: str, batch: list[Turn], reason: str) -> None:
        """No answer to `batch`: its row, and a notice on the guest's screen saying why while the conversation is open
        and on the record."""
        self.write({"converse": cid, "what": "unanswered", "reason": reason, "refs": settles(batch)[0]})
        if self.id == cid and not self.live.ai_out:
            why = WHY.get(reason, NO_ANSWER["error"])
            await self.card(cid, batch, kind=NOTICE, text=f"No answer this time: {why}. {AGAIN}")
