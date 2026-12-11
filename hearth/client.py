"""The stone: streaming Messages API transport with retry/backoff (SPEC §8.1–§8.3). Sends only what
`canon.build_request` produced (F1 stays owned by canon.py); never a `tools` parameter (operator
tools ride mid-conversation system messages, SPEC §7.4). A turn returns its exact content blocks
(thinking included) for replay; only text is streamed."""

from __future__ import annotations

import time
from dataclasses import dataclass

import anthropic

# Overload backoff schedule (429/529): 2s, 8s, 20s — up to three retries (SPEC §8.3).
_BACKOFF = (2, 8, 20)
_USAGE_FIELDS = ("input_tokens", "output_tokens",
                 "cache_read_input_tokens", "cache_creation_input_tokens")
_HINTS = {
    401: "check ANTHROPIC_API_KEY is set and valid",
    403: "check ANTHROPIC_API_KEY is set and valid",
    404: "check the model name in config.toml [stone].model",
    400: "the request was rejected — check config.toml (model, max_output_tokens)",
}


class StoneError(Exception):
    """A non-retryable API failure (4xx auth/config, or exhausted overload). Carries a fix hint."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


@dataclass
class TurnResult:
    text: str
    usage: dict | None
    interrupted: bool
    reason: str | None  # None | "user" | "network" | "refusal"
    content: list[dict] | None = None  # every block exactly as received; None when interrupted
    refusal: str | None = None  # stop_details.category on a refusal (may be None even then)
    stop: str | None = None  # stop_reason: end_turn | tool_use | pause_turn | max_tokens | …


def make_client(api_key: str):
    return anthropic.Anthropic(api_key=api_key)


def _status(exc) -> int | None:
    return getattr(exc, "status_code", None)


def _hint_for(code: int | None) -> str:
    return _HINTS.get(code, "check config.toml and ANTHROPIC_API_KEY")


def _content(message) -> list[dict] | None:
    blocks = getattr(message, "content", None)
    return None if blocks is None else [b.to_dict(exclude_none=True) for b in blocks]


def _finish(acc: list[str], final) -> TurnResult:  # a refusal (HTTP 200) discards any partial
    if getattr(final, "stop_reason", None) == "refusal":
        category = getattr(getattr(final, "stop_details", None), "category", None)
        return TurnResult("", _usage(final), True, "refusal", refusal=category)
    return TurnResult("".join(acc), _usage(final), False, None, content=_content(final),
                      stop=getattr(final, "stop_reason", None))


def _usage(message) -> dict | None:
    u = getattr(message, "usage", None)
    if u is None:
        return None
    out = {f: getattr(u, f) for f in _USAGE_FIELDS if getattr(u, f, None) is not None}
    searches = getattr(getattr(u, "server_tool_use", None), "web_search_requests", None)
    if searches:
        out["web_search_requests"] = searches
    return out or None


def count_tokens(client, canon_text: str, model: str) -> int:
    """Authoritative open-sequence count; any failure → a clean StoneError + hint (SPEC §8.3)."""
    from .canon import tokens_live
    try:
        return tokens_live(canon_text, model, client)
    except anthropic.APIConnectionError as exc:
        raise StoneError("could not reach the stone to count the ground",
                         "check your connection and retry") from exc
    except Exception as exc:  # noqa: BLE001 — classified by status
        code = _status(exc)
        if code in (429, 529):
            raise StoneError("the stone is busy — try opening the sitting again shortly",
                             "the API was overloaded") from exc
        if code is not None:
            raise StoneError(f"the stone refused the ground (HTTP {code})", _hint_for(code)) from exc
        raise


def run_turn(client, request: dict, on_text, *, sleep=time.sleep, on_wait=None,
             on_thinking=None, on_block=None) -> TurnResult:
    """Stream one turn. Overload retries only before the first token (SPEC §8.3); after text renders,
    an overload becomes a network drop (keep partial, offer one retry). `on_thinking` fires when a
    thinking block opens; its content is never streamed to the room. `on_block` gets each finished
    non-text, non-thinking block (tool calls and results) as a dict, for the room's one-line view."""
    attempt = 0
    while True:
        acc: list[str] = []
        seen = False
        try:
            with client.messages.stream(**request) as stream:
                for event in stream:
                    kind = getattr(event, "type", None)
                    if kind == "text":
                        seen = True
                        acc.append(event.text)
                        on_text(event.text)
                    elif kind == "content_block_start" and on_thinking and \
                            getattr(event.content_block, "type", None) == "thinking":
                        on_thinking()
                    elif kind == "content_block_stop" and on_block and getattr(
                            event.content_block, "type", None) not in ("text", "thinking"):
                        on_block(event.content_block.to_dict(exclude_none=True))
                final = stream.get_final_message()
            return _finish(acc, final)
        except KeyboardInterrupt:
            return TurnResult("".join(acc), None, True, "user")
        except anthropic.APIConnectionError:
            return TurnResult("".join(acc), None, True, "network")
        except Exception as exc:  # noqa: BLE001 — classified by status below
            code = _status(exc)
            if code in (429, 529) and not seen:
                if attempt < len(_BACKOFF):
                    if on_wait:
                        on_wait()
                    sleep(_BACKOFF[attempt])
                    attempt += 1
                    continue
                raise StoneError("the stone stayed busy — try again in a little while",
                                 "the API was overloaded; retry later") from exc
            if code in (429, 529):
                return TurnResult("".join(acc), None, True, "network")
            if code is not None:
                raise StoneError(f"the stone refused (HTTP {code})", _hint_for(code)) from exc
            raise
