"""(w16) Talk signals: a card when a talk on the programme starts, with a START key on the phone (Atin, Dec 3,
4:48 PM: "have a card pop up whenever it's time for the talk to start and have me signal that the talk is starting,
have me signal when the talk is ending as well").

A session is in casual conversation unless he has signalled a talk. While a session is live and on the record, each
talk of the programme (`familiar.programme`) gets one card when it starts: a `notice` with its time, title and
speakers, and `signal` `{talk, title, ends_at}`. The phone draws START on it: his tap sets the session's mode to
`talk` (the `mode` message it always sent, with `talk`: that card's talk), and the key then reads END, which sets
`casual`. No tap: nothing changes.

*(w18)* The clock never ends talk mode (Atin, Dec 3, after an evening session whose talk ran 18 minutes over its slot
and the clock switched talk mode off mid-talk: "Yes to talk mode. I should be able to mark when a talk starts and
ends."). Talk mode ends only on his END (`casual`) or when he STARTs another talk; talk mode that names no talk (the
Menu's NEVER, or a talk not in the programme) holds the same way. `MARGIN_S` after the scheduled end of the talk he
started, while that START is still in force and he is on the record, the session shows one more card for it, once a talk
(`still_text`): a `notice` with that talk's `signal`, so the phone draws END under it. Nothing else changes.

His START is his own word on where he is: when the talk named is a talk of the programme, his attended record of it
(`familiar.attended`) gets a visit from his tap, whatever was heard (`source` `signal`), and his END closes it
(`left` `signal`). The server's side of that is `Live.talk_signalled`; `SessionTalks.signal` holds the rule.

FAMILIAR_TALK_SIGNAL: `on`; unset or anything else is off (no card). Nothing here asks a model.
"""
from __future__ import annotations

import datetime as dt
import os
from collections.abc import Collection, Iterable
from typing import Any

from familiar import programme as fprogramme

SWITCH = "FAMILIAR_TALK_SIGNAL"
EVERY_S = 5.0                # how often a live session looks at the programme's clock
FIRST_S = 1.0                # its first look: a session opened during a talk gets that talk's card at once
MARGIN_S = 5 * 60.0          # a card offers START this long after its talk's end; then the "Still in" card


def on() -> bool:
    """Whether talk signals are on (FAMILIAR_TALK_SIGNAL is `on`)."""
    return (os.environ.get(SWITCH) or "").strip().lower() == "on"


PAUSES = ("checkin", "break", "social")   # never a card, named speaker or not (a Social got one, Dec 4)


def is_talk(session: fprogramme.Session) -> bool:
    """Whether a programme session is a talk to signal: anything to go to but check-in, a break and a social, and a
    meal with a named speaker (a lunch or dinner talk; a meal with nobody named is only a meal). A plenary gets its
    card."""
    return session.item and (session.kind not in PAUSES and (session.kind != "meal" or bool(session.speakers)))


def due(sessions: Iterable[fprogramme.Session], at: dt.datetime, carded: Collection[str]) -> list[fprogramme.Session]:
    """The talks on at `at` (started, not yet over) that have had no card, in the order given."""
    return [s for s in sessions if is_talk(s) and s.id not in carded and s.on_at(at)]


HEAD = "Scheduled now"      # the card's first words: the room often runs late, so it says what the programme has
OLD_HEAD = "Talk starting"   # before Dec 5: a revived session's cards file may still hold cards that begin so


def text(session: fprogramme.Session) -> str:
    """The card's words: its scheduled time on the conference's clock, its stage (two talks may start at once), its
    title, who speaks; a session with no title is named by its speakers once, else by its label."""
    start = session.starts_at.astimezone(fprogramme.ZONE)
    time = f"{start.hour % 12 or 12}:{start.minute:02d} {'AM' if start.hour < 12 else 'PM'}"
    names = ", ".join(n for n in session.names if n)
    title = session.title.strip()
    parts = [f"{HEAD} · {time}", session.stage.strip(), title or ("" if names else session.label), names]
    return " · ".join(p for p in parts if p)


STILL, STILL_END = "Still in ", "? Tap END when it's over."   # (w18) the card at the old moment


def name(session: fprogramme.Session) -> str:
    """*(w18)* A talk as its "Still in" card names it: its title, else its speakers, else its label."""
    return session.title.strip() or ", ".join(n for n in session.names if n) or session.label


def still_text(title: str) -> str:
    """*(w18)* The words of the one card a talk he started and has not ended gets `MARGIN_S` after its end."""
    return f"{STILL}{title.strip() or 'this talk'}{STILL_END}"


def is_still(text: str) -> bool:
    """*(w18)* Whether a `notice` card's text is a "Still in" card."""
    return text.startswith(STILL) and text.endswith(STILL_END)


def is_card(text: str) -> bool:
    """Whether a `notice` card's text is a talk's card: the clock's, never the agent's (a rating of it tells the
    listener nothing about its own cards). *(w18)* A "Still in" card is one too."""
    return text.startswith((f"{HEAD} · ", f"{OLD_HEAD} · ")) or is_still(text)


def signal(session: fprogramme.Session) -> dict[str, Any]:
    """The card's `signal`: which talk, and when it ends (the phone takes START away after that)."""
    return {"talk": session.id, "title": session.title, "ends_at": session.until.isoformat()}


def carded(cards: Iterable[dict[str, Any]]) -> dict[str, dt.datetime | None]:
    """The talks a session's cards already signalled (its cards file), each with its end as carded (None when that
    does not read), so a revived session cards none twice."""
    out: dict[str, dt.datetime | None] = {}
    for card in cards:
        sig = card.get("signal")
        if isinstance(sig, dict) and isinstance(sig.get("talk"), str):
            out[sig["talk"]] = when(sig.get("ends_at"))
            if isinstance(sig.get("schedule_id"), str):   # (w22 T1) a room card's talk gets no slot card after it
                out.setdefault(sig["schedule_id"], None)  # (its end: the programme's, at the next look)
    return out


def when(value: Any) -> dt.datetime | None:
    """A time as a card's `signal` or a `mode` event keeps it (ISO 8601 with its offset), or None."""
    try:
        when = dt.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when if when is not None and when.tzinfo is not None else None


def ends(sessions: Iterable[fprogramme.Session], carded: Collection[str]) -> dict[str, dt.datetime]:
    """The end of each carded talk as the programme has it now (a talk moved after its card keeps its card and takes
    its new end)."""
    return {s.id: s.until for s in sessions if s.id in carded}


def stilled(cards: Iterable[dict[str, Any]]) -> set[str]:
    """*(w18)* The talks a session's cards already asked "Still in" about (its cards file), so a revived session asks
    none twice."""
    return {c["signal"]["talk"] for c in cards if isinstance(c.get("signal"), dict)
            and isinstance(c["signal"].get("talk"), str) and is_still(str(c.get("text") or ""))}


def over(ends_at: dt.datetime, at: dt.datetime) -> bool:
    """Whether a talk is `MARGIN_S` past its scheduled end: its card no longer offers START, and *(w18)* a START of it
    still in force gets its "Still in" card. The clock never ends talk mode."""
    return at >= ends_at + dt.timedelta(seconds=MARGIN_S)
