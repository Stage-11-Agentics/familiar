"""PROTOCOL.md as code: message types, codes, kinds, the audio frame header, and local time."""
from __future__ import annotations

import datetime as dt
import struct
from typing import Any

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
FRAME_HEADER = struct.Struct(">Q")

REALMS = ("personal", "company")
CANON = "private"   # the one canon (Atin, 2026-11-22: no public canon)
CANONS = (CANON,)
AGENTS = ("gregorovich", "phosphor")   # the first is the default; each has its own canon
MODES = ("talk", "casual")            # talk: the agent never speaks; casual: it may propose a line to say aloud
# (w13) Who may put a card up: the model at its pauses (the first is the default), Jev's gate then the writer, or both.
DECIDE_BY = ("model", "jev", "both")
# The ratings Atin may give any card, person card, proposal or spoken line, with the words the listener's next
# request carries; `stop` is a tap that stopped a line while it was spoken. `keep` accepts a proposal (Say it),
# `dismiss` closes one; no other verdict changes a proposal.
# (w6) A general like or don't like first, then why: each side's reasons. `decent` is the w5 phone's (0.4), still
# accepted; the phone no longer offers it.
LIKED = {"like": "Liked it", "excellent": "Excellent", "right_time": "Perfect timing", "new_to_me": "New to me",
         "right_level": "The right level", "useful": "Useful", "decent": "Decent"}
DISLIKED = {"dislike": "Didn't like it", "not_great": "Not that great", "wrong_time": "Interesting, wrong time",
            "too_basic": "Too entry level", "too_technical": "Too technical", "miss": "A total miss"}
FEEDBACK = {**LIKED, **DISLIKED}
STOP_VERDICT = "stop"
VERDICTS = ("keep", "dismiss", STOP_VERDICT, *FEEDBACK)
VIAS = ("phone", "g2", "ray-ban", "band", "ring")
CLOSE_REASONS = ("accepted", "talk_mode", "dismissed", "expired", "off_record", "stopped")
PROPOSAL_TTL = 20.0                   # seconds a proposal waits for Atin's accept (`serve --proposal-ttl`)
TYPED_PROPOSAL_TTL = 120.0            # (w16) at least this long for one that answers a line he typed
ANSWER = "answer"                     # (w8) a card: the agent's answer to a line Atin typed
NOTICE = "notice"                     # (w8) a card the server writes: a typed line got no answer, and why
AFTERGLOW = "afterglow"               # (w14) a card the server writes after a conversation breaks up; LIKE keeps it
UNDERTOW = "undertow"                 # (w14) Phosphor's card at dinner: the idea the day circled (familiar.night)
MORNING_STAR = "morning_star"         # (w14) Phosphor's card for the morning: three vectors (familiar.night)
NIGHT_KINDS = (UNDERTOW, MORNING_STAR)  # (w14) Phosphor's, never the room's listener's (nor in its digest)
HELP = "help"                         # (w12) a card: the answer to an app question, from the help text alone; also
                                      # the trigger and the step of the request that writes it
NOTED = "feedback"                    # (w12) a card the server writes: a feedback item was logged for the Captain
MARK = "mark"                         # (w12) a card the server writes: he marked the moment ("mark that")
APP = "app"                           # (w12) a `say` event's `to` when the line was his to the app, not the agent
DAY = "day"                           # (w14) a card the server writes: his day's schedule (the Threshold, or his words)
CARD_KINDS = ("comment", "question", "fact", "remember", ANSWER, HELP)   # what a listener may return
CARD_MAX_WORDS = 40                   # a card's text is under this many words, but for the longer lanes (`card_words`)
# more: (w13) a `more`'s call. (w14) afterglow: the server's own request. (w13) gate: the writer asked after Jev's
# gate opened; private: Jev heard a request to keep something off the record, and the server asks Atin with a `notice`
# card
DIRECT = "direct"                     # (w16) a direct question: a wake word ("hey Phosphor, ...") said to an agent
DEEP = "deep"                         # (w18) the deeper look: a stronger model's card, every few minutes
TRIGGERS = ("pause", "interval", "say", "more", HELP, "afterglow", "gate", "private", DIRECT, DEEP)

# Client to server.
START, RESUME, WATCH, CONSENT = "start", "resume", "watch", "consent"
AI_OUT, AI_IN, SAY, RENDERED, STOP = "ai_out", "ai_in", "say", "rendered", "stop"
MODE, REACT, SPOKEN = "mode", "react", "spoken"
BADGE = "badge"   # (w15) the day's first Start: the agents' badges are showing
NO_AIS_STAY = "no_ais_stay"   # (w15) STAY on the card a speaker's no-AIs request (or a marked talk) raised
MORE = "more"   # (w13) more about one of the session's cards: asked by a client, answered to it alone
DECIDE = "decide"                     # (w13) who decides from now on
ENERGY_SWITCH, ENERGY_FEEDBACK = "energy_switch", "energy_feedback"   # (w14) the room's energy: on or off; his answer
MYDAY = "myday"   # (w14) his day: read it, pick and drop by id (the phone's Menu); answered by a `myday` message
LEAVE = "leave"   # (w13 My Card) he left his card (MY CARD) on the record; answered to the producer by a `leave`
WORDS = "words"   # (w16) the phone's own words: a line its recognizer finalized, decided on at once
SAY_ALOUD = "say_aloud"   # (w16, F61) his press of SAY OUT LOUD on a card: say its own text aloud, now
PREFS = "prefs"           # (w18) the phone's settings for the session: `cards`, how many cards he wants
CARDS_PREFS = ("fewer", "normal", "more")   # (w18) `prefs` `cards`: `normal` is the listener as before
DEEP_PREFS = ("off", "fewer", "normal", "more")   # (w19) `prefs` `deep`: the deeper look's own dial; `normal` default
NOTE = "note"             # (w21) a note about a person (the NOTE key): stored, answered with their card, session or not
CLIENT_TYPES = (START, RESUME, WATCH, CONSENT, AI_OUT, AI_IN, MODE, SAY, RENDERED, REACT, SPOKEN, STOP, MORE,
                ENERGY_SWITCH, ENERGY_FEEDBACK, MYDAY, DECIDE, LEAVE, WORDS, BADGE, NO_AIS_STAY, SAY_ALOUD, PREFS, NOTE)

# (w22) Day 2: names only; what each does is its ticket's (PROTOCOL.md, "Day 2 (w22)"). New card fields, with no
# constant: `highlight` (a press's id), `span` {from, to}, `converse` (a conversation's id), `who` ("guest" or the
# agent). `signal` gains `by` ("room" | "schedule"); `status` gains `mode_by` ("tap" | "room", T1).
LONG_MAX_WORDS = 300       # (w22 D1) words: answers to his typed or spoken asks, and `more`
ROOM_LONG_WORDS = 120      # (w22 D1) words: the deeper look's and the gate writer's cards
FEEDBACK_MSG = "feedback"  # (w22 D3) client {ref, text, about?: {id, kind, text}, at}; answered by a `feedback` card
HIGHLIGHT = "highlight"    # (w22 H) client {id, at, sample, via}; also a listener trigger
HIGHLIGHT_S = 60.0         # (w22 H) seconds a press keeps, back from the tap
CONVERSE = "converse"      # (w22 C) client {id, on, agent, at}; server {id, state, reason?}
ROOM_TALK = "room_talk"    # (w22 T1) an event, and a listener trigger (the Haiku read)
STRIKE_TAP = "strike"      # (d3) client {id}: his tap on STRIKE, the offer's id; with FAMILIAR_STRIKE off, unknown
CLIENT_TYPES += (FEEDBACK_MSG, HIGHLIGHT, CONVERSE)
TRIGGERS += (HIGHLIGHT, ROOM_TALK)

# Server to client.
STARTED, RESUMED, STOPPED, ACK, NEED = "started", "resumed", "stopped", "ack", "need"
ERROR, TRANSCRIPT, CARD, EVENT, STATUS = "error", "transcript", "card", "event", "status"
PROPOSAL, SPEAK = "proposal", "speak"
ENERGY = "energy"      # (w14) a reading of the room's energy: a level and a word, never a card
LISTENER = "listener"  # (w5) what the listener is doing: one request's `thinking`, then its `done`
LISTENER_STATES = ("thinking", "done")
# (w8) dropped: there was a reply and it showed nothing (`reason` says why); pass: the reply was NOTHING.
LISTENER_OUTCOMES = ("pass", "card", "proposal", "held", "dropped", "error")
# Why a request's card or proposal did not reach anyone: the card spacing, off the record, talk mode (a proposal),
# the session stopping (a proposal), a reply the server would not take.
# late: (w6); superseded: (w16) a direct question said again before its answer showed; deep_off: (w19) a deeper look
# under way when he turned the deeper cards off; safety: (d1) a safety card the deeper writer did not confirm, or one
# within 20 minutes of the last with no new clear statement of present danger (`familiar.safety`)
HELD_REASONS = ("card_gap", "off_record", "talk_mode", "stopped", "invalid", "late", "superseded", "deep_off",
                "safety")
# (w8) Why a reply could not be read as a card or a proposal.
UNREADABLE = ("empty", "not_json", "unknown_kind", "no_text", "too_long")
HELD_REASONS += ("converse",)   # (w22 C) held while a conversation is open
# (w8) Every reason in unshown.jsonl: the two above, and a reply that said NOTHING, a call that failed, a refusal, a
# deciding reply the composer's took the place of (recorded only when neither showed).
UNSHOWN_REASONS = ("nothing", *UNREADABLE, *HELD_REASONS, "error", "refusal", "replaced")
# (w8) What a notice says, by reason; any other reason is read as `error`.
NO_ANSWER = {"nothing": "the agent had nothing to say", "late": "it took too long",
             "off_record": "you went off the record before it came", "refusal": "the model declined to answer",
             "overloaded": "the model is overloaded", "network": "the model could not be reached",
             "stopped": "the session was ending", "error": "the model call failed",
             "personal": "your day is kept in personal sessions only",   # (w14) "my day" in a company session
             "lost": "the server lost it",     # (w13) sent again, and nothing answers it any longer (a restart)
             **dict.fromkeys((*UNREADABLE, "invalid"), "the reply could not be read")}
NO_ANSWER_QUOTE = 8                   # words of the typed line a notice quotes
# (w12) What a notice about an app question says, by reason, where it differs from NO_ANSWER; and how it ends.
NO_HELP = {"nothing": "the help does not cover it", "unavailable": "answers are off on this server"}
HELP_AGAIN = {"nothing": 'Say "feedback item" with it to ask the Captain.'}
# (w13) The cards a `more` may ask about: the agent's own words (`help`: w12's answer about Familiar).
MORE_KINDS = ("comment", "question", "fact", "remember", "help")
# (w16, F61) The cards whose own text may be said aloud on his press (`say_aloud`): a sentence for the room. Not a
# person's card, a notice, a card of the day, a help answer or a card that waits.
ALOUD_KINDS = ("fact", "question", "comment", "remember", ANSWER)
ALOUD_SWITCH = "FAMILIAR_SAY_CARDS"   # (w16, F61) on: `say_aloud` is taken and `status.say_cards` is true
# (w16, F61) Why a `say_aloud` was not said, besides `off_record` and `stopped` (talk mode says it: a press is an ask).
ALOUD_REFUSED = {"off": "saying a card aloud is off on this server",
                 "producer": "only the session's phone says a card aloud",
                 "unknown_id": "no card with that id in this session",
                 "not_aloud": "a card of this kind is not said aloud"}
# (w13) The reasons a `more` with no text is kept for (more.jsonl): the model's own answer, that it declined or had
# nothing to add. Any other (`late`, `error`, `network`, `overloaded`, `off_record`, `stopped`) may pass: sent to the
# asker, never kept, so a later `more` asks again.
MORE_KEPT = ("refusal", "nothing", "empty")
# (w13) Why a `more` has no text: a reason of NO_ANSWER, or one of these.
MORE_REFUSED = {"no_listener": "no listener is running", "unknown_id": "no card with that id in this session",
                "no_more": "a card of this kind has no more"}

# Error codes.
REALM_REQUIRED = "realm_required"
REALM_INVALID = "realm_invalid"
CANON_REFUSED = "canon_refused"
AGENT_INVALID = "agent_invalid"
MODE_INVALID = "mode_invalid"
DECIDE_INVALID = "decide_invalid"     # (w13)
PHONE_BUSY = "phone_busy"             # (w17) another phone records: one phone at a time (FAMILIAR_ONE_PHONE)
CONSENT_REQUIRED = "consent_required"
UNKNOWN_SESSION = "unknown_session"
UNKNOWN_ID = "unknown_id"
BAD_MESSAGE = "bad_message"

EVENT_KINDS = ("started", "consent", "ai_out", "ai_in", "disconnect", "reconnect", "say", "react", "stopped", "gap",
               "mode", "speak", "spoken", "proposal_closed", "badge", "speakers", "capture_gap",
               ENERGY_SWITCH, ENERGY_FEEDBACK, "decide", "end_asked",   # (w12) `familiar stop` asked the session to end
               "no_ais_ask", NO_AIS_STAY,   # (w15) the no-AIs card raised by the transcript or the schedule; his STAY
               PREFS)                       # (w18) his `cards` changed for the session
EVENT_KINDS += (ROOM_TALK,)                 # (w22 T1)
EVENT_KINDS += ("strike",)                  # (d3) a span struck at his word: its times and the ids gone, no words

# The `stopped` reasons a session's files are read by: closed after the grace period (it reopens when its phone
# returns), and *(w12)* asked to end from the server (`familiar stop`).
GRACE_REASON = "producer never returned"
SHUTDOWN_REASON = "server stopped"   # (w12) finalized as the server shut down (a deploy), its phone away by then
# (w12) The stops that leave a session open: its phone's return reopens it.
REOPENS = frozenset({GRACE_REASON, SHUTDOWN_REASON})
SERVER_STOP = "stopped from the server"
END = "end"   # (w12) server to producer: end the session as at its own End

# Exit codes.
EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2


def now_local() -> str:
    """Local time, ISO 8601 with milliseconds and its UTC offset: 2026-11-15T17:40:12.345-08:00."""
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def local_date() -> str:
    return dt.datetime.now().astimezone().date().isoformat()


def pack_frame(sample_index: int, pcm: bytes) -> bytes:
    """An audio frame: the 8-byte big-endian index of its first sample in the session stream, then s16le PCM."""
    return FRAME_HEADER.pack(sample_index) + pcm


def unpack_frame(data: bytes) -> tuple[int, bytes]:
    """(first sample index, pcm). Raises ValueError on a short frame or odd PCM length."""
    if len(data) < FRAME_HEADER.size:
        raise ValueError("audio frame shorter than its header")
    pcm = data[FRAME_HEADER.size:]
    if len(pcm) % BYTES_PER_SAMPLE:
        raise ValueError("audio frame PCM is not whole samples")
    return FRAME_HEADER.unpack_from(data)[0], pcm


def message(type_: str, **fields: Any) -> dict[str, Any]:
    return {"type": type_, **fields}


def error(code: str, text: str, **fields: Any) -> dict[str, Any]:
    return message(ERROR, code=code, message=text, **fields)


def validate_start(msg: dict[str, Any]) -> dict[str, Any] | None:
    """The rules a `start` must keep. Returns an `error` message, or None when the session may open."""
    realm = msg.get("realm")
    if not realm:
        return error(REALM_REQUIRED, "a session needs a realm: personal or company")
    if realm not in REALMS:
        return error(REALM_INVALID, f"realm {realm!r} is not one of {', '.join(REALMS)}")
    if "canon" in msg and (not isinstance(msg["canon"], str) or msg["canon"] != CANON):
        return error(CANON_REFUSED, f"the only canon is private, not {msg['canon']!r}")   # null and "" included
    if "mode" in msg and msg["mode"] not in MODES:     # omitted is talk; a supplied null is not a mode
        return error(MODE_INVALID, f"mode must be talk or casual, not {msg['mode']!r}")
    if "decide_by" in msg and msg["decide_by"] not in DECIDE_BY:   # (w13) omitted is the server's default
        return error(DECIDE_INVALID, f"decide_by must be one of {', '.join(DECIDE_BY)}, not {msg['decide_by']!r}")
    rate = msg.get("sample_rate", SAMPLE_RATE)
    if rate != SAMPLE_RATE:
        return error(BAD_MESSAGE, f"sample_rate must be {SAMPLE_RATE}")
    if "start_id" in msg and not start_id_valid(msg["start_id"]):
        return error(BAD_MESSAGE, "start_id must be 1 to 64 of A-Z, a-z, 0-9, _ and -")
    if "energy" in msg and not isinstance(msg["energy"], bool):
        return error(BAD_MESSAGE, "energy must be true or false")
    if "ended" in msg and not isinstance(msg["ended"], bool):   # (w17)
        return error(BAD_MESSAGE, "ended must be true or false")
    if "phone" in msg and read_phone(msg["phone"]) is None:   # (w17)
        return error(BAD_MESSAGE, f"phone must be {{id, name}}: id {ID_WORDS}, name 1 to {PHONE_NAME_MAX} characters")
    return None


ID_WORDS = "1 to 64 of A-Z, a-z, 0-9, _ and -"
PHONE_NAME_MAX = 40                                       # (w17) characters of a phone's name, trimmed
IPHONE = {"id": "iphone", "name": "iPhone"}               # (w17) a start that names no phone: the iPhone app before w17


def read_phone(value: Any) -> dict[str, str] | None:
    """(w17) The phone a `start` names, `{id, name}`: `id` stable per install, as a start_id is spelled; `name` a short
    label (`Pixel`, `iPhone`), trimmed, 1 to PHONE_NAME_MAX characters. Returns it with only those two fields, or None
    when it is not one."""
    if not isinstance(value, dict):
        return None
    phone_id, name = value.get("id"), value.get("name")
    if not start_id_valid(phone_id) or not isinstance(name, str) or not 0 < len(name.strip()) <= PHONE_NAME_MAX:
        return None
    return {"id": phone_id, "name": name.strip()}


def phone_of(fields: dict[str, Any]) -> dict[str, str]:
    """(w17) The phone of a `start` or of a session's session.json: the one it names, else the iPhone (IPHONE)."""
    return read_phone(fields.get("phone")) or dict(IPHONE)


def start_id_valid(value: Any) -> bool:
    """The producer's own id for one start attempt: a repeated start with it reattaches the session it opened."""
    return isinstance(value, str) and 0 < len(value) <= 64 and all(c.isascii() and (c.isalnum() or c in "_-")
                                                                    for c in value)


def began_at_valid(value: Any) -> bool:
    """(w12) The phone's own Start time on a `start`: ISO 8601 with its UTC offset. Any other value is ignored, never
    refused, so a phone that sends none, or a wrong one, still starts."""
    if not isinstance(value, str) or len(value) > 64:
        return False
    try:
        return dt.datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def ref_valid(value: Any) -> bool:
    """(w7) A client's own id for one `react`, as a start_id is for a start: the server records a react once per ref
    and answers a repeat with the event it recorded. (w13) The same for a `say`."""
    return start_id_valid(value)


ABOUT_TEXT_MAX = 2000   # (w13) characters of the card a `say` is about


def read_about(value: Any) -> dict[str, str] | None:
    """(w13) The card a `say` is about, `{id, kind, text}`: `id` 1 to 64 characters, `kind` and `text`
    strings that may be empty, `text` trimmed and at most ABOUT_TEXT_MAX characters. Returns it with only those
    three fields, or None when it is not one."""
    if not isinstance(value, dict):
        return None
    card_id, kind, text = value.get("id"), value.get("kind"), value.get("text")
    if not isinstance(card_id, str) or not 0 < len(card_id) <= 64 or not isinstance(kind, str) \
            or not isinstance(text, str) or len(text.strip()) > ABOUT_TEXT_MAX:
        return None
    return {"id": card_id, "kind": kind.strip(), "text": text.strip()}


def ref_fields(refs: list[str | None] | tuple[str | None, ...]) -> dict[str, Any]:
    """(w13) What a card, proposal or notice that settles typed lines carries: `ref`, the last line's ref, and, when
    more than one of them had a ref, `refs`, all of them in order. Lines sent without a ref add nothing."""
    kept = [r for r in refs if r]
    return ({"ref": kept[-1]} if kept else {}) | ({"refs": kept} if len(kept) > 1 else {})


def default_canon(realm: str) -> str:
    """Every session's canon, in either realm."""
    return CANON


def card_words(card: dict[str, Any]) -> int:
    """(w22 D1) The words a card's text is under, by its lane: LONG_MAX_WORDS for an `answer` to something he typed or
    asked (marked `long`), ROOM_LONG_WORDS for the deeper look's (`deep`) and the gate writer's (marked `room_long`),
    else CARD_MAX_WORDS. The two marks `long` and `room_long` are the listener's alone, never sent."""
    if card.get("long") is True and card.get("kind") == ANSWER:
        return LONG_MAX_WORDS
    if card.get("deep") is True or card.get("room_long") is True:
        return ROOM_LONG_WORDS
    return CARD_MAX_WORDS


def card_valid(card: dict[str, Any]) -> bool:
    text = (card.get("text") or "").strip()
    return card.get("kind") in CARD_KINDS and bool(text) and len(text.split()) < card_words(card)


SAID_AGAIN = "Ask it again."     # (w16) the end of a direct question's notice: it was said, not typed


def no_answer(typed: str, reason: str | None, earlier: int = 0, help: bool = False, said: bool = False) -> str:
    """(w8) A notice's text: which typed line got no answer (the last, and how many before it went with it), and why,
    in under 40 words. (w12) `help`: an app question, said or typed. (w16) `said`: a direct question said aloud."""
    words = typed.replace('"', "'").split()
    quote = " ".join(words[:NO_ANSWER_QUOTE])[:80] + ("..." if len(words) > NO_ANSWER_QUOTE else "")
    more = f" and {earlier} earlier line{'s' if earlier > 1 else ''}" if earlier > 0 else ""
    why = NO_ANSWER.get(reason or "error", NO_ANSWER["error"])
    if help:
        why = NO_HELP.get(reason or "error", why)
        return f'No answer to app question "{quote}"{more}: {why}. {HELP_AGAIN.get(reason or "", "Ask it again.")}'
    return f'No answer to "{quote}"{more}: {why}. {SAID_AGAIN if said else "Type it again to ask again."}'


def proposal_valid(proposal: dict[str, Any]) -> bool:
    text = proposal.get("text")
    return isinstance(text, str) and bool(text.strip()) and len(text.split()) < CARD_MAX_WORDS


def would_say_card(proposal: dict[str, Any], typed: bool = False) -> dict[str, Any]:
    """(Atin, Dec 5: nothing is spoken) The card a line the agent would have offered to say becomes: an `answer` to a
    line he typed, else a `comment`, with the proposal's `agent` voice, if it named one, and `would_say: true`."""
    return {"kind": ANSWER if typed else "comment", "text": proposal["text"], "would_say": True,
            **({"agent": proposal["agent"]} if proposal.get("agent") in AGENTS else {})}
