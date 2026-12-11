"""(w20) The Mixer (Atin, Fri Dec 4, 9:16 AM: "during a boring part of the talk, I wanted to dial up the amount of
conversation that I had from the agents. And during a conversation, I want to dial it down"; 1:01 PM: "Mixer,
definitely mixer"). Four more of his settings ride in the phone's `prefs`, each taken on its own and kept for the
session as `cards` and `deep` are:

- `spacing`: 240, 90 or 40 (seconds): the least time between two room cards, the room listener's and the gate's
  `card_gap`, in place of the one `cards` implies (fewer 240, normal 90, more 40). Never sent: as `cards` says.
- `writer`: `opus` or `haiku`: the composer's model for the session (the gate's writer, lines to say, typed answers,
  and with them MORE and the app's answers). `opus` is Claude Opus 5.5 at FAMILIAR_COMPOSE_EFFORT, `haiku` Claude
  Haiku 5.5 at the deciding model's effort. Never sent: FAMILIAR_COMPOSE_MODEL, as before.
- `angle`: `{facts, insight, disagree}`, three integers 0 to 100 summing to 100: the mix the talk angle asks for in
  talk mode (`familiar.angle.mix_text`), in the user turn alone. Never sent: the talk angle's words as before.
- `spoken`: `ask` or `never`: `never` offers no line to say (no composer is asked for one) in any mode; `ask` is as
  before.

FAMILIAR_MIXER: `on` (also `1`, `true`, `yes`) takes them, and `status` carries `spend`; unset or `off` (the default
in code) leaves every one `prefs_ignored` and every request and status as before. The deploy's default is `on`.
"""
from __future__ import annotations

import os
from typing import Any

ENV = "FAMILIAR_MIXER"
ON = ("on", "1", "true", "yes")
OFF = ("", "off", "0", "false", "no")
KEYS = ("spacing", "writer", "angle", "spoken")
SPACINGS = (240, 90, 40)                 # seconds: HUSH and QUIET, NORMAL, MORE
WRITERS = ("opus", "haiku")
SPOKEN = ("ask", "never")
NEVER = "never"
ANGLE_KEYS = ("facts", "insight", "disagree")
MODELS = {"opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}


def check() -> bool:
    """At `serve`'s start: whether it is on. Raises ValueError on a value that is neither on nor off."""
    value = (os.environ.get(ENV) or "").strip().lower()
    if value not in ON + OFF:
        raise ValueError(f"{ENV} must be on or off: {value!r}")
    return value in ON


def on() -> bool:
    """Whether it is on; anything but an `on` value is off (`serve` refused any other value at its start)."""
    return (os.environ.get(ENV) or "").strip().lower() in ON


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def spacing(value: Any) -> int | None:
    """A `spacing` taken, or None: one of SPACINGS, as a JSON integer."""
    return value if _whole(value) and value in SPACINGS else None


def writer(value: Any) -> str | None:
    return value if value in WRITERS else None


def spoken(value: Any) -> str | None:
    return value if value in SPOKEN else None


def angle(value: Any) -> dict[str, int] | None:
    """An `angle` taken, or None: an object of `facts`, `insight` and `disagree` alone, integers 0 to 100 that sum to
    100 (an object with any other key is not taken: `prefs_ignored`, as the brief rules)."""
    if not isinstance(value, dict) or set(value) != set(ANGLE_KEYS):
        return None
    parts = [value.get(k) for k in ANGLE_KEYS]
    if not all(_whole(p) and 0 <= p <= 100 for p in parts) or sum(parts) != 100:
        return None
    return dict(zip(ANGLE_KEYS, parts, strict=True))


READERS = {"spacing": spacing, "writer": writer, "angle": angle, "spoken": spoken}


def taken(msg: dict[str, Any]) -> dict[str, Any]:
    """The four keys of a `prefs` (or a session.json) that hold a value taken, by name."""
    out = {}
    for name in KEYS:
        value = READERS[name](msg.get(name))
        if value is not None:
            out[name] = value
    return out
