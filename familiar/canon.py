"""One canon per agent, and the listener's request.

Every session, personal or company, uses its agent's private canon (Atin 2026-11-22: no public canon): GregorOvich's
is FAMILIAR_CANON_PRIVATE, Phosphor's FAMILIAR_CANON_PHOSPHOR. The system prompt of every model request is that
file's bytes, verbatim (Hearth's covenant): nothing is added to it here, and never the other agent's. The listening
frame, the transcript and anything Atin types go in user turns. Any other canon is refused (`canon_refused`), any
other agent `agent_invalid`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from familiar import people as fpeople
from familiar import research as fresearch
from familiar.protocol import (  # noqa: F401  (shared lists)
    AGENTS,
    CANON,
    CANONS,
    CARD_MAX_WORDS,
    DISLIKED,
    FEEDBACK,
    LIKED,
    REALMS,
    ROOM_LONG_WORDS,
    STOP_VERDICT,
)
from hearth import canon as hcanon
from hearth import config as hconfig
from hearth import stones

EXIT_REFUSED = 2


class Refused(Exception):
    """A rule held: the session may not run as asked. `code` is the protocol's error code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or default).expanduser()


def familiar_home() -> Path:
    return _env_path("FAMILIAR_HOME", "~/.familiar")


def private_canon_path() -> Path:
    return _env_path("FAMILIAR_CANON_PRIVATE", "~/.gregorovich/hearth/canon.md")


def phosphor_canon_path() -> Path:
    return _env_path("FAMILIAR_CANON_PHOSPHOR", "~/.gregorovich/hearth-phosphor/canon.md")


def agent_canon_path(agent: str) -> Path:
    """The agent's own canon file: GregorOvich's or Phosphor's, never the other's."""
    return phosphor_canon_path() if check_agent(agent) == "phosphor" else private_canon_path()


def check_agent(agent: object) -> str:
    """A session's agent: `gregorovich` or `phosphor`, exactly; anything else (another name, a different case, a
    trailing space, the empty string, null, a number) is refused."""
    if not isinstance(agent, str) or agent not in AGENTS:
        raise Refused("agent_invalid", f"agent must be one of {', '.join(AGENTS)}, not {agent!r}")
    return agent


def check_start_agent(msg: dict) -> str:
    """The agent of a `start` message: only an absent `agent` defaults to GregorOvich."""
    return check_agent(msg["agent"]) if "agent" in msg else AGENTS[0]


def check_realm(realm: str | None) -> str:
    if not realm:
        raise Refused("realm_required", "a session needs a realm: personal or company")
    if realm not in REALMS:
        raise Refused("realm_invalid", f"realm must be personal or company, not {realm!r}")
    return realm


def check_canon(name: str | None) -> str:
    """The canon a session asked for: none (absent) or `private` is the private canon; anything else, an empty
    string included, is refused."""
    if name is not None and name != CANON:
        raise Refused("canon_refused", f"the only canon is private, not {name!r}")
    return CANON


def check_start_canon(msg: dict) -> str:
    """The canon of a `start` message: only an absent `canon` defaults to private. A present one must be the string
    `private`: JSON null and the empty string are refused like any other canon."""
    if "canon" not in msg:
        return CANON
    if not isinstance(msg["canon"], str):
        raise Refused("canon_refused", f"the only canon is private, not {msg['canon']!r}")
    return check_canon(msg["canon"])


def resolve_canon(realm: str | None, name: str | None = None, agent: str = AGENTS[0]) -> Path:
    """The canon file for a session in either realm: its agent's own private canon."""
    check_realm(realm)
    check_canon(name)
    return agent_canon_path(agent)


def load(path: Path) -> hcanon.Canon:
    """Parse a canon with Hearth (exact bytes kept); a missing or malformed canon is refused."""
    try:
        return hcanon.parse_canon(path)
    except (hcanon.CanonError, OSError) as exc:
        raise Refused("canon_refused", str(exc)) from None


def canon_text(canon: hcanon.Canon) -> str:
    """The system prompt: the file's bytes, verbatim."""
    return canon.raw_bytes.decode("utf-8")


def system_sha256(canon: hcanon.Canon) -> str:
    """`system_sha256` of a request row: the sha256 of the system prompt, which is the canon file's bytes."""
    return hashlib.sha256(canon.raw_bytes).hexdigest()


# --- the listener's model --------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ListenerConfig:
    model: str
    effort: str
    max_output_tokens: int


def listener_config() -> ListenerConfig:
    """The Hearth config's stone, overridden by FAMILIAR_MODEL / FAMILIAR_EFFORT. Makes no network call."""
    model, effort, max_out = "fable", "high", 32000
    path = hconfig.resolve_home() / "config.toml"
    if path.exists():
        try:
            cfg, _ = hconfig.load_config(path)
            model, effort, max_out = cfg.model, cfg.effort, cfg.max_output_tokens
        except hconfig.ConfigError:
            pass
    model = os.environ.get("FAMILIAR_MODEL") or model
    effort = os.environ.get("FAMILIAR_EFFORT") or effort
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    return ListenerConfig(model=stones.resolve(model), effort=effort, max_output_tokens=max_out)


COMPOSE_MODEL = "claude-opus-5-5"
COMPOSE_EFFORT = "low"
COMPOSE_OFF = ("none", "off")
COMPOSE_FOR = ("proposals", "all")  # what the composer writes: lines to speak only (the default), or cards too


def compose_for() -> str:
    """FAMILIAR_COMPOSE_FOR (w5): `proposals` (default; Atin, Nov 30: "use opus for composing if haiku indicates we
    should talk", talk meaning speak aloud), so a card is the deciding model's own reply; or `all`."""
    value = (os.environ.get("FAMILIAR_COMPOSE_FOR") or COMPOSE_FOR[0]).strip().lower()
    if value not in COMPOSE_FOR:
        raise ValueError(f"FAMILIAR_COMPOSE_FOR must be one of {', '.join(COMPOSE_FOR)}: {value!r}")
    return value


ANSWER_BY = ("decide", "compose")  # (w8) which model writes the answer to a typed line
ANSWER_WITHIN = 25.0  # (w8) seconds from a typed line to its answer, or to the reason there is none


def answer_by() -> str:
    """FAMILIAR_ANSWER_BY (w8): `decide` (default), so the answer to a line Atin typed is the deciding model's own
    reply; or `compose`, so the composer writes it, with its research (the deciding model's reply stands in for it)."""
    value = (os.environ.get("FAMILIAR_ANSWER_BY") or ANSWER_BY[0]).strip().lower()
    if value not in ANSWER_BY:
        raise ValueError(f"FAMILIAR_ANSWER_BY must be one of {', '.join(ANSWER_BY)}: {value!r}")
    return value


def answer_within() -> float:
    """FAMILIAR_ANSWER_DEADLINE (w8): seconds from a typed line to its answer or the reason there is none."""
    raw = os.environ.get("FAMILIAR_ANSWER_DEADLINE") or str(ANSWER_WITHIN)
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"FAMILIAR_ANSWER_DEADLINE must be a number of seconds: {raw!r}") from None
    if not 0 < value <= 600:
        raise ValueError(f"FAMILIAR_ANSWER_DEADLINE must be above 0 and at most 600: {raw!r}")
    return value


def compose_effort() -> str:
    """FAMILIAR_COMPOSE_EFFORT (default low): the composer's effort; (w20) an `opus` writer's too."""
    effort = os.environ.get("FAMILIAR_COMPOSE_EFFORT") or COMPOSE_EFFORT
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_COMPOSE_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    return effort


def compose_config(listener: ListenerConfig | None = None) -> ListenerConfig | None:
    """The composer's model and effort (PROTOCOL.md w5): FAMILIAR_COMPOSE_MODEL (default Claude Opus 5.5) at
    FAMILIAR_COMPOSE_EFFORT (default low). None, so the listener's own reply shows, when FAMILIAR_COMPOSE_MODEL is
    `none` or `off`, or names the listener's own model. Makes no network call."""
    listener = listener or listener_config()
    name = (os.environ.get("FAMILIAR_COMPOSE_MODEL") or COMPOSE_MODEL).strip()
    if name.lower() in COMPOSE_OFF:
        return None
    effort = compose_effort()
    model = stones.resolve(name)
    if model == listener.model:
        return None
    return ListenerConfig(model=model, effort=effort, max_output_tokens=listener.max_output_tokens)


def research_config(listener: ListenerConfig | None = None) -> fresearch.Research | None:
    """(w6) The composer's research for a new session (`familiar.research`): None when the composer is off or has
    no tool. Makes no network call."""
    if compose_config(listener) is None:
        return None
    research = fresearch.config()
    return research if research.on else None


def first_turns(content: str, research: fresearch.Research | None) -> list[dict]:
    """A conversation's first messages: the first user turn and, with research on, the tools message after it."""
    return [{"role": "user", "content": content}] + ([research.message()] if research is not None else [])


# --- the listener's turns ----------------------------------------------------------------------------------------

def _audience_line(realm: str) -> str:
    if realm == "company":
        return ("This is a company session (a client or colleague is present, and they agreed to it). "
                "Cards may be seen by others: keep each fit for anyone in the room.")
    return "Only Atin reads the cards."


EVENT_ENV = "FAMILIAR_EVENT"  # (w6) where Atin is, for the listening frame (`the Harbor Conference`)
ROSTER_WORDS = 30  # (w6) a roster line's `one_line` is cut to this many words
# (d1) After the roster line of a person the people file marks not coming (day one: cards called one of them "here").
NOT_COMING_NOTE = "[NOT COMING: the people file says they are not at the event]"


def event() -> str:
    """(w6) FAMILIAR_EVENT, spaces collapsed; empty when unset."""
    return " ".join((os.environ.get(EVENT_ENV) or "").split())


def room(people: fpeople.People | None, where: str = "", note: str = "") -> str:
    """(w6) The part of the listening frame that says where Atin is and who is in the room: one line per speakable
    person of the people file (name, `one_line`, and the spellings the ear has written for the name), and that a
    person's card is the server's to show. Empty with neither a place nor people. Built once per session, so the
    first user turn, which the cache keeps, never changes. (w12) Attendees are not on it: their names card them only
    when said exactly, and the prompt stays the size it was."""
    roster = []
    away = False
    for p in people.people if people is not None else []:
        if p.get("speakable") is False or fpeople.kept_apart(p):
            continue
        name = " ".join(str(p["name"]).split())
        heard = ", ".join(f'"{h}"' for h in fpeople.sounds_like(p))
        line = " ".join(fresearch.link_text(fpeople.text_field(p, "one_line")).split()[:ROSTER_WORDS])  # (w12) no urls
        gone = fpeople.not_coming(p)                  # (d1) the file says they are not coming: so is the model told
        away = away or gone
        roster.append(f"- {name}" + (f" (speech-to-text has written it {heard})" if heard else "")
                      + (f": {line}" if line else "") + (f" {NOT_COMING_NOTE}" if gone else ""))
    parts = [f"You are at {where}." if where else ""]
    if roster:
        parts.append("The people Atin may meet here, from the event's people file (name: one line):\n"
                     + "\n".join(roster) + "\n"
                     "Speech-to-text often misspells these names; read a name that sounds like one of them as that "
                     "person, and one that sounds like two of them as either, without choosing. When a name is heard, "
                     "Familiar's server shows that person's card on his phone by itself (one card naming both, when "
                     "it could be either), with a photo and a line about them: never write a card that says who "
                     "someone is."
                     + (" A person marked NOT COMING is not at the event: never write that they are here, present, "
                        "attending or on the attendee list, nor that he could find them." if away else ""))
    parts.append(note)                                # (w14) the ledger's line, when it is on
    return "\n\n".join(p for p in parts if p)


# (d1) The frame's paragraph on safety cards: the model marks one, and `familiar.safety` has it checked before it shows.
SAFETY_NOTE = ("A card that urges someone in the room to get help for their safety or health (an emergency or crisis "
               "number, the emergency room, not driving, someone to stay with them) or asks whether someone is safe "
               'is a safety card: add "safety": true to its object. Familiar shows one only when a stronger model, '
               "reading the last ten minutes, finds the danger clearly his or someone's in the room, happening now "
               "and said in clear words. A story about the past, a lyric or song, a garbled line or a joke never is "
               "one. A card about safety or health as a subject (AI safety, alignment, a study, a talk) is an "
               "ordinary card: no mark.")


def listening_frame(realm: str, canon_name: str = CANON, agent: str = "gregorovich", room_text: str = "") -> str:
    """The first user turn's frame; (w6) `room_text` is `room(...)`, placed before the session line."""
    place = f"{room_text}\n\n" if room_text else ""
    return f"""[familiar: the listening frame]
You are in the room with Atin, listening through Familiar. A microphone near him feeds a running transcript \
(machine speech-to-text: expect misheard words). A line may begin with who its voice was taken for: `Atin:`, a \
person who gave their name, or `Speaker 2:` for a voice with no name yet. That is a machine's guess from the sound \
of the voice, right most of the time and least sure on short lines and quick exchanges; a line with no name could \
be anyone's. Nobody in the room can hear you. \
Now and then you may put one short card on his phone, which he glances at while he listens or talks.

Silence is the default. Sometimes the contribution is the pause. A card costs him a glance and pulls him out \
of the room, so place one only when it clearly earns that: a few cards per hour of talk, never one a minute. \
Most of the time, return nothing.

You may also offer a line to say aloud. That is a proposal, not speech: it is spoken, in your voice, only if Atin \
accepts it, and he may never see it. Offer one rarely, only when saying it would plainly help the room. Each reply \
is nothing, one card or one proposal, never more.

A line Atin types is different. It comes in <atin_types>: he is speaking to you directly, in writing, and he is \
waiting. It is always owed a direct answer to what he asked: your own view when he asks what you think, the fact \
when he asks for one, and a plain "I don't know" when you don't. Answer him, not the room: never NOTHING, and never \
a question for him to ask others unless that is what he asked for. When he asks nothing, a few words that you have \
it are enough. He reads the answer on his phone; nobody hears it. Silence, the few cards an hour and the time since \
your last card do not apply to it.

A card is one of:
- comment: a short observation of yours
- question: a question he could ask aloud, in his own words
- fact: a fact that bears on what is being said, only when you are sure of it
- remember: something from this moment worth his keeping
- answer: your answer to a line he typed, and only that. When what he asks for is a question to ask, use question; \
when it is a line to say aloud, use `say`.

A proposal is `say`: the line to speak, written as you would say it.

{SAFETY_NOTE}

{place}Session: realm {realm}, canon {canon_name}, agent {agent}. {_audience_line(realm)}

Reply with exactly one line and nothing else: either NOTHING (never to a line he typed), or one JSON object \
{{"kind": "comment" | "question" | "fact" | "remember" | "answer" | "say", "text": "under 40 words"}}, with \
"safety": true added to a safety card's. A "text" runs longer only where a note in a turn says so.

The transcript so far follows. Each later turn brings only what has been said since, anything Atin typed to you, \
and how he answered a card, proposal or spoken line of yours: kept, dismissed, stopped while it was spoken, or \
rated in his words, {_ratings()}. He often taps whether he liked it first and why a moment later; the latest \
rating of one id is the one that counts."""


def _ratings() -> str:
    """(w6) Every rating's words, by side: liked it and why, or not and why."""
    return f"liked ({'; '.join(LIKED.values())}) or not ({'; '.join(DISLIKED.values())})"


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def transcript_block(lines: list[tuple[float, str]]) -> str:
    """Transcript lines as `[mm:ss] text`, times in seconds from the session's start; (w13) a line whose voice was
    told arrives as `Name: text`."""
    body = "\n".join(f"[{clock(t)}] {text.strip()}" for t, text in lines if text.strip())
    return f"<transcript>\n{body}\n</transcript>" if body else "<transcript>\n(no new speech)\n</transcript>"


REACT_WORDS = {**FEEDBACK, STOP_VERDICT: "Stopped while it was being said"}


QUOTE_WORDS = 12  # how much of a card's or line's text a react quotes


def _quote(text: str) -> str:
    words = " ".join(str(text).split()).replace('"', "'").split()
    return " ".join(words[:QUOTE_WORDS]) + (" ..." if len(words) > QUOTE_WORDS else "")


def react_line(target_id: str, verdict: str, via: str | None = None, kind: str | None = None,
               text: str | None = None) -> str:
    """Atin kept or dismissed one of the agent's cards or proposals, or (w5) rated a card, person card, proposal or
    spoken line, or stopped a line while it was spoken, as one line of a user turn. A rating or a stop carries its
    words; (w5) `kind` and a quote of `text` say what it was about, since the model never sees ids and a person card
    is never in its conversation."""
    where = f' via="{via}"' if via else ""
    what = (f' kind="{kind}"' if kind else "") + (f' text="{_quote(text)}"' if text else "")
    words = REACT_WORDS.get(verdict)
    if words:
        return f'<atin_reacted id="{target_id}"{what} verdict="{verdict}"{where}>{words}</atin_reacted>'
    return f'<atin_reacted id="{target_id}"{what} verdict="{verdict}"{where}/>'


# (w18) Ends every turn's clock note while Atin's `cards` (the phone's `prefs`) is not `normal`; `normal` adds nothing.
CARDS_NOTE = {
    "more": ("[familiar: Atin asked for more cards. While he does, the few cards an hour of the frame do not hold: put "
             "one whenever something would earn his glance, up to about one every two minutes.]"),
    "fewer": ("[familiar: Atin asked for fewer cards. Put one only when it plainly earns the glance, two or three an "
              "hour at most.]"),
}


def deep_shown_line(kind: str, text: str) -> str:
    """(w18) A line of the next user turn: a deeper look put this card on his phone. Never repeat it."""
    said = " ".join(str(text).split()).replace("<", "(").replace(">", ")")
    return f'<also_shown kind="{kind}" by="the deeper look">{said}</also_shown> (on his phone now; never repeat it)'


NOT_SHOWN = {"late": "Your last reply came too late to show; nobody saw or heard it.",
             "off_record": "Your last reply came while Atin was off the record; he never saw it.",
             "no_answer": "Atin saw no answer from you to what he last typed; he was told there was none.",
             # (d1) a safety card the deeper writer did not confirm, or one within 20 minutes of the last
             "safety": ("Your last card was a safety card and was not shown: one shows only for a clear, present "
                        "danger in the room. Do not offer another unless someone says, in clear words, that there is "
                        "one now.")}

ANSWER_WORDS = 30   # (w8) what a typed line's answer is asked to keep to when that answers it
# (d1) What an answer that runs longer is asked to keep to (the Captain, Sat Dec 5: on day one "Answer can be as long as
# you want" got a card saying it only holds 30 words). (w22 D1) Every answer to a typed line is read under
# protocol.LONG_MAX_WORDS and shown whole: the phone shows a reply in its conversation, and a card's page, whole.
LONG_ANSWER_WORDS = 250

# (w8) Ends a user turn that carries a typed line. The frame says the same, but may be a long way back.
TYPED_NOTE = ("[familiar: Atin typed to you and is waiting. Answer what he asked, directly, the answer in the first "
              f"sentence: {ANSWER_WORDS} words or fewer when that does it; longer when he asks for length or the "
              f"question needs it, up to {LONG_ANSWER_WORDS} words of plain sentences (no markdown): "
              '{"kind": "answer", "text": ...}; a question only when he asks for one to ask, a `say` only when he asks '
              "for a line to say aloud. His phone shows it whole. Never NOTHING.]")

# (w22 D1) Ends the gate writer's own copy of the turn it is asked about (the quick model's copy has none): how long its
# card may run (protocol.ROOM_LONG_WORDS).
WRITER_NOTE = ("[familiar: for this reply you are the writer: your card may run to "
               f"{ROOM_LONG_WORDS - 10} words when the thought needs it, with the point in its first sentence. Most "
               f"cards need far fewer. A `say` stays under {CARD_MAX_WORDS} words.]")
LONG_ASKS = re.compile(
    r"\b(?:as long as (?:you (?:want|like|need|wish)|you'd like|it takes|needed)"
    r"|(?:in|with) (?:more |full |great |greater |much more )?detail|detailed"
    r"|go (?:long|longer|deep|deeper)|at length|in depth|in-depth|elaborate"
    r"|(?:full|long|longer|complete|whole) (?:answer|reply|response|version|explanation|story)"
    r"|tell me more|say more|explain (?:more|fully|in full)|don'?t hold back|no (?:word )?limit)\b", re.I)
MORE_ALONE = re.compile(r"\s*(?:more|more please|go on|keep going)\s*[?.!]*\s*", re.I)   # "More?", typed alone


def wants_long(says: Iterable[str]) -> bool:
    """(d1) Whether any of these typed lines asks for a long answer: "as long as you want", "in detail", "go long",
    "full answer", "tell me more" and close forms, or "More?" typed alone."""
    return any(LONG_ASKS.search(str(s)) or MORE_ALONE.fullmatch(str(s)) for s in says)


# (d1) Ends a user turn that carries a typed line asking for a long answer, in TYPED_NOTE's place.
LONG_NOTE = ("[familiar: Atin typed to you and is waiting, and asked for a long answer. Answer what he asked, "
             f"directly and as fully as it needs, up to about {LONG_ANSWER_WORDS} words of plain sentences (paragraphs "
             'are fine; no markdown): {"kind": "answer", "text": ...}. His phone shows it whole. Never NOTHING.]')

# (d1) Before the note of every user turn that carries a typed line: what the app itself does for him, from
# PROTOCOL.md, so the answer never denies a feature or invents one (on day one an answer said no feedback tool existed,
# then offered a keep button no one had built). Keep it true, and under about 125 words.
APP_NOTE = ('[familiar: what the app does. Typed or said, "feedback item: ..." saves a note for the Captain (typed, '
            'also "log that as feedback"); "mark that" marks the moment (typed, also "save this" or "keep this"); '
            '"app question: ..." asks its help; "my day: ..." changes his schedule. Typed answers run as long as '
            'needed or asked. On a card: LIKE or DON\'T LIKE, MORE on its page, NOTE on a person\'s card. '
            "FEEDBACK (Menu, card pages) sends the Captain a note; HIGHLIGHT keeps the last minute. The recording key "
            "goes off the record; START and END on a talk's card mark it. The Menu: FEEDBACK, Schedule, People, New "
            "cards, Mixer, Transcript, Tech, End session. You cannot save or log: name words or key.]")

# (w8) Why a typed line is asked once more, by what was wrong with the first reply.
ASK_AGAIN = {"nothing": "You did not answer. Atin typed to you and is waiting: a line he types is always answered.",
             "too_long": "Your reply is too long for his phone. Say the same in {words} words or fewer.",
             "unreadable": "Your reply could not be read.",
             "research": "It could not be looked up in time. Answer from what you know, and say what you could not "
                         "check."}


def ask_again(reason: str, kind: str = "answer", words: int = LONG_ANSWER_WORDS) -> str:
    """(w8) The user turn that asks once more for the answer to a typed line, as a `kind`. (d1) `words`: what the
    answer is asked to keep to."""
    why = ASK_AGAIN.get(reason, ASK_AGAIN["nothing" if reason == "empty" else "unreadable"]).format(words=words)
    return (f'[familiar: {why} Reply now with one JSON object and nothing else: '
            f'{{"kind": "{kind}", "text": "{words} words or fewer"}}.]')


def not_shown_line(reason: str) -> str:
    """(w6) A line of the next user turn: the listener's last reply was held back, so the model does not take it for
    something Atin saw."""
    return f'<not_shown reason="{reason}">{NOT_SHOWN.get(reason, "Your last reply was not shown.")}</not_shown>'


def is_rating_line(line: str, target_id: str) -> bool:
    """Whether a user-turn line is a rating of `target_id` (a later rating of the same id replaces it)."""
    m = re.match(rf'<atin_reacted id="{re.escape(target_id)}"[^>]* verdict="([a-z_]+)"', line)
    return bool(m) and m.group(1) in FEEDBACK



def card_named(about: dict[str, str]) -> str:
    """(w13) A card of his as a user turn names it: its kind and its text, quoted on one line."""
    kind = " ".join(str(about.get("kind") or "").split())
    text = " ".join(str(about.get("text") or "").split()).replace('"', "'")
    return (f"a {kind} card" if kind else "a card") + (f': "{text}"' if text else "")


def subject_note(about: dict[str, str]) -> str:
    """(w13) Follows a line Atin typed on a card's page: that card is what the line is about."""
    return f"[familiar: he typed this on the page of {card_named(about)}. That card is the subject of what he asks.]"


def typed_lines(says: list[str]) -> list[str]:
    """Each line Atin typed as its `<atin_types>`, (w13) followed by the card it is about when he typed it on one."""
    out = []
    for s in says:
        if s.strip():
            about = getattr(s, "about", None)
            out.append(f"<atin_types>{s.strip()}</atin_types>" + (f"\n{subject_note(about)}" if about else ""))
    return out


# (w13) The one user turn of a `more`: a card he opened, and what was said around it.
MORE_INTRO = ("[familiar: You are in the room with Atin, listening through Familiar, which puts short cards on his "
              "phone. He opened one of them and asked for more about it: {card}.]")
MORE_NOTE = ("[familiar: Tell him more about that card in 2 to 4 sentences: what you know of its subject, and what was "
             "said around it in the room, from the transcript above. Plain sentences only: no JSON, no heading, "
             "nothing else.]")


# (w16) Opens a later turn of a conversation when a file changed the programme its frame carried.
PROGRAMME_AGAIN = "[familiar: the programme was read again; this one replaces any earlier one]"


def more_turn(about: dict[str, str], lines: list[tuple[float, str]], programme: str = "",
              clock: str = "") -> str | list[dict]:
    """(w13) The user turn that asks for more about a card: the card, the transcript lines near it, and the ask.
    (w16) With a programme (`familiar.programme`: its block and its clock note), two blocks: the programme first,
    cached for every `more` until a file changes, then the card, the lines, the clock and the ask."""
    rest = "\n\n".join(x for x in (MORE_INTRO.format(card=card_named(about)), transcript_block(lines), clock,
                                    MORE_NOTE) if x)
    if not programme:
        return rest
    return [{"type": "text", "text": programme, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": rest}]


def user_turn(lines: list[tuple[float, str]], says: list[str], note: str = "", frame: str = "",
              reacts: list[str] | None = None) -> str:
    """A user turn: the frame (first turn only), the new transcript, what Atin typed, how he reacted (`react_line`),
    the clock note and, (w8) when he typed, that an answer is owed: (d1) after what the app does for him (APP_NOTE),
    and as LONG_NOTE when he asked for a long answer."""
    parts = [frame] if frame else []
    parts.append(transcript_block(lines))
    typed = typed_lines(says)
    parts += typed + (reacts or [])
    if note:
        parts.append(note)
    if typed:
        parts += [APP_NOTE, LONG_NOTE if wants_long(says) else TYPED_NOTE]
    return "\n\n".join(parts)


def build(canon: hcanon.Canon, messages: list[dict], config: ListenerConfig, betas: tuple[str, ...] = (),
          tool_choice: dict | None = None) -> dict:
    """The request, by Hearth's `build_request`: canon verbatim as the cached system block, a cache breakpoint on
    the newest user turn, no sampling parameters, never a `tools` key. (w6) The composer's tools arrive in a
    mid-conversation system message (`familiar.research`), under `betas`; `tool_choice` none keeps the deciding
    model from calling them."""
    request = hcanon.build_request(canon_text(canon), messages, config, betas)
    if tool_choice is not None:
        request["tool_choice"] = tool_choice
    return request


def read_turns(path: Path) -> list[dict]:
    data = json.loads(Path(path).read_text())
    turns = data["turns"] if isinstance(data, dict) else data
    return [t for t in turns if (t.get("text") or "").strip()]


# --- CLI ---------------------------------------------------------------------------------------------------------

def cmd_request(args: argparse.Namespace) -> int:
    """`familiar request --realm R --transcript ref.json`: the listener's first request over the whole transcript,
    as JSON on stdout. No network."""
    try:
        canon = load(resolve_canon(args.realm))
    except Refused as exc:
        print(f"familiar request: refused ({exc.code}): {exc}", file=sys.stderr)
        return EXIT_REFUSED
    turns = read_turns(Path(args.transcript))
    lines = [(float(t.get("start") or 0), t["text"]) for t in turns]
    try:
        people = fpeople.from_env()
    except ValueError as exc:
        print(f"familiar request: the people file cannot be read: {exc}", file=sys.stderr)
        return 1
    from familiar import ledger as fledger
    from familiar import programme as fprogramme
    note = fledger.frame_note()
    place = "\n\n".join(x for x in (room(people, event(), note), fprogramme.block()) if x)   # (w16) as a session's
    content = user_turn(lines, [], frame=listening_frame(args.realm, CANON, room_text=place))
    config = listener_config()
    research = research_config(config)
    request = build(canon, first_turns(content, research), config,
                    (fresearch.BETA,) if research else (), fresearch.NO_TOOL_CHOICE if research else None)
    json.dump(request, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0
