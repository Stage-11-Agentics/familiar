"""(w19) The talk angle (Atin, after an evening session: "Some of the feedback, especially
during early in the talk, it was too focused on just kind of boring historical facts. And I was looking for insight
and additional adjacent ideas or disagreements").

In a talk, every producer that writes a card about it is told, in its user turn, that he knows the field, that a
background fact is the least useful card, and to lean to four angles:

- insight: the non-obvious point, implication or consequence of what the speaker said;
- adjacent: a related idea from another field or thinker, or another talk or person at this event;
- counterpoint: the strongest objection, where the speaker may be wrong, or who would argue the other side;
- question: a sharp question he could ask the speaker.

A fact still shows when it is surprising and changes how he would see the talk. An adjacent idea and an objection
begin `Adjacent:` and `Counterpoint:` on a comment (the phone heads every card with its kind, `Comment`, so the angle
is the text's first word); a question is a question card; the talk card's lines name their voice and carry no label.

The producers: the talk card (`familiar.talks.frame`, always about a talk), the room's listener (a note ending each
turn while the mode is `talk`, `familiar.listener.Engine._note`), the gate's writer (one more line after the gate's
note in talk mode, `familiar.gate.GatedEngine._note`) and the deeper look (its ask in talk mode,
`familiar.deep.State.turn`). Never a canon's system prompt, and never a cached block: each text is in the newest part
of a user turn.

The angle ends with the talk. The listener's conversation keeps its turns until it resets (its size, a rejection, a
name taken back), so after END a hallway turn would still sit under the talk-mode notes above it: while one stands in
the kept conversation and the mode is no longer `talk`, each turn's note ends with `LISTENER_EXIT` instead (the gate's
writer reads the same note). A fresh conversation holds none, and the line stops. Under the Chatham House rule the
talk card's adjacent idea names no other talk or person at the event (`talk_card`).

FAMILIAR_TALK_ANGLE: `on` (also `1`, `true`, `yes`) adds the texts; unset or `off` (the default in code) leaves every
request exactly as before. The deploy's default is `on`.

(w20) His mix: with FAMILIAR_MIXER on, the phone's `prefs` `angle` (facts, insight, disagreement in shares of 100) is
added after each producer's talk-mode text (`mix_text`), in talk mode only and in the same uncached place. Never sent,
every text is as above.
"""
from __future__ import annotations

import os

ENV = "FAMILIAR_TALK_ANGLE"
ON = ("on", "1", "true", "yes")
OFF = ("", "off", "0", "false", "no")
TALK = "talk"                     # the session mode the angle applies in (the talk card is always about a talk)


def check() -> bool:
    """At `serve`'s start: whether it is on. Raises ValueError on a value that is neither on nor off."""
    value = (os.environ.get(ENV) or "").strip().lower()
    if value not in ON + OFF:
        raise ValueError(f"{ENV} must be on or off: {value!r}")
    return value in ON


def on() -> bool:
    """Whether the angle is on, read at each request; anything but an `on` value is off (`serve` refused any other
    value at its start)."""
    return (os.environ.get(ENV) or "").strip().lower() in ON


def applies(mode: str | None) -> bool:
    """Whether a request of a session in `mode` carries the angle: in talk mode, with the switch on."""
    return mode == TALK and on()


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def noted(messages: list[dict]) -> bool:
    """Whether a talk-mode note (the listener's, or the gate's line) stands in a user turn of `messages`."""
    return any(LISTENER_NOTE in (text := _text(m.get("content"))) or GATE_TALK in text
               for m in messages if m.get("role") == "user")


def ended(mode: str | None, messages: list[dict]) -> bool:
    """Whether a request of a session in `mode`, going on from the kept conversation `messages`, is told the talk is
    over: with the switch on, outside talk mode, while a talk-mode note stands in the conversation."""
    return mode != TALK and on() and noted(messages)


# --- the texts: one wording, shaped for each producer -----------------------------------------------------------------

KNOWS = ("he knows the field: the textbook version, the standard history, a definition, who named what and when are "
         "already in his head, so a background fact is the least useful card")
INSIGHT = "the non-obvious point, implication or consequence of what the speaker said"
ADJACENT = "a related idea from another field or another thinker, or another talk or person at this event"
COUNTER = "the strongest objection: where the speaker may be wrong, or who would argue the other side"
QUESTION = "a sharp question he could ask the speaker"
FACT = ("A fact only when it is surprising and changes how he would see the talk (the speaker has it wrong, or it "
        "turns the point).")

# The room's listener: ends every turn while the session is in talk mode (after the clock and his `cards`). It rides
# in every turn of a conversation that keeps them all, so it is the short form of the same words.
LISTENER_NOTE = ("[familiar: talk mode. Silence stays the default. He knows the field: a background fact (a date, a "
                 "definition, who named what) is the least useful card. When one earns its place, make it an insight "
                 "(the non-obvious point or consequence of what was said), an adjacent idea (another field or "
                 "thinker, a talk or person here) or a counterpoint (the strongest objection), each a `comment` whose "
                 "text begins `Adjacent:` or `Counterpoint:` for those two; or a sharp question for the speaker, a "
                 "`question`. Still under 40 words. A fact only when the speaker has it wrong or it changes how he "
                 "would see the talk.]")

# The room's listener after the talk: ends every turn outside talk mode while a talk-mode note stands in the kept
# conversation (`ended`), where the talk-mode note went.
LISTENER_EXIT = ("[familiar: the talk is over and he is back in conversation: the talk-mode notes earlier in this "
                 "conversation no longer apply.]")

# The gate's writer (and its quick card): one line after the gate's note in talk mode; the listener's note above is in
# the same turn.
GATE_TALK = ("[familiar: he is in a talk: a card here takes one of the talk-mode note's angles (an insight, "
             "`Adjacent:`, `Counterpoint:`, a sharp question), never background he already knows.]")

# The talk card: after its ask, for both voices (the question is already the fourth angle).
TALK_CARD = (f"Atin is in the audience, and {KNOWS}. Give your line one of three angles: an insight ({INSIGHT}), an "
             f"adjacent idea ({ADJACENT}), or a counterpoint ({COUNTER}). Never background he already has.")
# Under the Chatham House rule (its card is told to name no one): the adjacent idea without another talk or person at
# this event.
ADJACENT_CHATHAM = "a related idea from another field or another thinker"
TALK_CARD_CHATHAM = TALK_CARD.replace(ADJACENT, ADJACENT_CHATHAM)


def talk_card(chatham: bool, mix: dict[str, int] | None = None) -> str:
    """The talk card's angle paragraph: (w19, T5) under the Chatham House rule, with no talk or person at this event;
    (w20) with his mix after it, when the session is in talk mode with one set (`mix_text`, which names no one)."""
    text = TALK_CARD_CHATHAM if chatham else TALK_CARD
    return f"{text} {mix_text(mix)}" if mix else text


# The deeper look: its ask in talk mode, in place of the plain one.
DEEP_ASK = (f"[familiar: your look now: one deeper card, or NOTHING. He is in a talk, and {KNOWS}. Lean to one of "
            f"four angles, with the facets you have: an insight ({INSIGHT}), facet `point`; an adjacent idea (from "
            f"another field or another thinker), facet `point` with text that begins `Adjacent:`, or facet "
            f"`connection` for a talk or person at this event; a counterpoint ({COUNTER}), facet `point` with text "
            f"that begins `Counterpoint:`; or {QUESTION}, facet `question`. {FACT}]")


# --- (w20) his mix: the Mixer's Angle in talks ------------------------------------------------------------------------
#
# The phone's `prefs` `angle` (`familiar.mixer.angle`): three shares of 100, facts, insight and disagreement, that weigh
# the angles above. It rides after each producer's talk-mode text, in the same uncached place, and only where that text
# goes (talk mode with the switch on); it names no talk or person, so a Chatham House card stays as it is, and the line
# after a talk (`LISTENER_EXIT`) is untouched.

def mix_text(mix: dict[str, int]) -> str:
    """His mix in words, one wording for every producer."""
    f, i, d = mix["facts"], mix["insight"], mix["disagree"]
    return (f"His mix for this talk, in shares of 100: facts {f}, insight {i}, disagreement {d}. Weigh what you put "
            f"up to it: facts, a specific fact he likely does not have (never background he already knows); insight, "
            f"the non-obvious point, an adjacent idea or a sharp question; disagreement, a counterpoint or who would "
            f"argue the other side. A share of 0 means none of that kind. Where this mix and the words above differ, "
            f"the mix holds.")


def listener_note(mix: dict[str, int] | None) -> str:
    """The room's listener's talk-mode note, with his mix after it when one is set."""
    return f"{LISTENER_NOTE}\n[familiar: {mix_text(mix)}]" if mix else LISTENER_NOTE


# The gate's writer, with his mix set: it follows the mix in the listener's note above (in the same turn), facts
# included, in place of `GATE_TALK`'s four angles.
GATE_TALK_MIX = ("[familiar: he is in a talk: a card here follows his mix in the talk-mode notes above (facts he "
                 "likely does not have, insight, disagreement), never background he already knows.]")


def gate_talk(mix: dict[str, int] | None) -> str:
    return GATE_TALK_MIX if mix else GATE_TALK


def deep_ask(mix: dict[str, int] | None) -> str:
    """The deeper look's talk-mode ask, with his mix after it when one is set."""
    return f"{DEEP_ASK}\n[familiar: {mix_text(mix)}]" if mix else DEEP_ASK
