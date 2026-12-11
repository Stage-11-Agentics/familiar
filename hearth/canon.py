"""Canon: parse, fingerprint, token counting, cap gate, zero-additions request builder.

F1 (SPEC §8.1) is load-bearing: the system block is the canon file text verbatim — nothing here
appends, trims, or truncates."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

# Structural headers (SPEC §5.1); the merge engine locates pages by these exact lines (line-exact
# match, separator is a middot U+00B7).
HEADERS = ("# I · the voice", "# II · the covenant", "# III · the knowing")
# The change history lives beside the canon in ledger.md (2026-10-23). A canon from before then may
# still carry it as section IV; it parses as legacy until `hearth migrate-ledger` moves it out.
LEGACY_LEDGER = "# IV · the ledger"
_SELF_PAGE = re.compile(r"^## page two — (knowing-[\w-]+)$", re.M)  # names the entity's own page

# Offline token estimate divisor (SPEC §5.3): len(bytes) / 3.6, labelled ~approx.
_BYTES_PER_TOKEN = 3.6

# Fixed covenant sentinels (SPEC §7.1/§9.1, canon layer II). Sent as user messages — never the
# system block — so the zero-additions invariant (F1) is untouched.
THRESHOLD = "<threshold>"
BANK = "<bank>"


class CanonError(Exception):
    """Raised when the canon is missing front-matter or a required structural header."""


class CapExceeded(Exception):
    """Raised when the canon's token count exceeds the human-sized cap (SPEC §5.2)."""


@dataclass(frozen=True)
class Canon:
    path: Path
    raw_bytes: bytes
    text: str
    version: int
    updated: str
    sections: dict[str, str]

    @property
    def self_page(self) -> str:  # e.g. knowing-gregorovich, knowing-phosphor
        m = _SELF_PAGE.search(self.text)
        return m.group(1) if m else "knowing-self"

    @property
    def mark(self) -> str:  # the entity's one-letter mark in the room: G, P
        return self.self_page.removeprefix("knowing-")[:1].upper()

    @property
    def sha7(self) -> str:  # first 7 hex of SHA-256 over the exact canon bytes (SPEC §5.4)
        return hashlib.sha256(self.raw_bytes).hexdigest()[:7]


def parse_canon(path: Path) -> Canon:  # exact bytes; CanonError names any structural gap
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        raise CanonError(f"canon not found: {path}") from None
    text = raw.decode("utf-8")

    version, updated = _parse_front_matter(text)
    return Canon(Path(path), raw, text, version, updated, _split_sections(text))


def canon_from_text(text: str, path: Path | None = None) -> Canon:
    """Build a Canon from an in-memory string (the merge engine's cap re-check works on merged text
    before it is written). sha is over `text` encoded utf-8 — the same bytes merge will write."""
    version, updated = _parse_front_matter(text)
    return Canon(Path(path or "canon.md"), text.encode("utf-8"), text, version, updated,
                 _split_sections(text))


def _parse_front_matter(text: str) -> tuple[int, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise CanonError("canon front-matter missing: expected a leading '---' block")
    version: int | None = None
    updated = ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key == "canon":
            try:
                version = int(value)
            except ValueError:
                raise CanonError(f"front-matter 'canon' is not an integer: {value!r}") from None
        elif key == "updated":
            updated = value
    else:
        raise CanonError("canon front-matter not terminated: expected a closing '---'")
    if version is None:
        raise CanonError("front-matter missing required key: canon")
    return version, updated


def _split_sections(text: str) -> dict[str, str]:  # {header: text} per structural header
    lines = text.splitlines(keepends=True)
    positions = {line.rstrip("\n").rstrip("\r"): idx for idx, line in enumerate(lines)
                 if line.rstrip("\n").rstrip("\r") in HEADERS + (LEGACY_LEDGER,)}
    missing = [h for h in HEADERS if h not in positions]
    if missing:
        raise CanonError("canon missing required header(s): " + ", ".join(missing))
    ordered = sorted(positions.items(), key=lambda kv: kv[1])
    return {h: "".join(lines[start:(ordered[i + 1][1] if i + 1 < len(ordered) else len(lines))])
            for i, (h, start) in enumerate(ordered)}


# --- token counting -----------------------------------------------------------------

def tokens_offline(raw_bytes: bytes) -> int:  # ~approx estimate (SPEC §5.3); label ~approx at calls
    return int(len(raw_bytes) / _BYTES_PER_TOKEN)


def tokens_live(canon_text: str, model: str, client) -> int:
    """Authoritative count (SPEC §5.3): canon as system + the first-turn user message."""
    resp = client.messages.count_tokens(model=model, system=system_blocks(canon_text),
                                         messages=[{"role": "user", "content": THRESHOLD}])
    return int(resp.input_tokens)


# --- cap gate -----------------------------------------------------------------------

def enforce_cap(canon: Canon, cap_tokens: int, count: int) -> None:  # SPEC §5.2; refuses, never trims
    if count > cap_tokens:
        raise CapExceeded(cap_message(canon, cap_tokens, count))


def cap_message(canon: Canon, cap_tokens: int, count: int) -> str:
    sizes = sorted(((h, tokens_offline(s.encode("utf-8"))) for h, s in canon.sections.items()),
                   key=lambda kv: kv[1], reverse=True)
    lines = [f"canon exceeds the human-sized cap: {count:,} tokens > cap {cap_tokens:,}.",
             "largest sections:"]
    lines += [f"  {h} — ~{n:,} tokens" for h, n in sizes]
    lines.append("turnover is required: release (forget) or compress something before adding. "
                 "only a human shrinks the ground; there is no auto-truncation.")
    return "\n".join(lines)


# --- the zero-additions request (F1) ------------------------------------------------

def system_blocks(canon_text: str, cache: bool = False) -> list[dict]:
    """The API system block: canon text verbatim, zero additions (F1). `cache` only attaches a
    sibling cache_control field (SPEC §8.2), never altering the text."""
    block: dict = {"type": "text", "text": canon_text}
    if cache:
        block["cache_control"] = {"type": "ephemeral"}
    return [block]


def _with_last_user_cache(messages: list[dict]) -> list[dict]:
    """Copy with a cache breakpoint on the newest user message (SPEC §8.2). Non-mutating; cost-only."""
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        if out[i].get("role") != "user":
            continue
        content = out[i]["content"]
        if isinstance(content, str):
            blocks = [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]
        else:
            blocks = [dict(b) for b in content]
            blocks[-1] = {**blocks[-1], "cache_control": {"type": "ephemeral"}}
        out[i] = {**out[i], "content": blocks}
        break
    return out


def build_request(canon_text: str, messages: list[dict], config, betas: tuple = ()) -> dict:
    """No sampling parameters (API 2026-10-21 rejects them) and never a `tools` key: operator tools
    arrive as system messages inside `messages` (SPEC §7.4), under `betas`. `messages` is
    append-only: earlier turns, thinking blocks included, replay byte-for-byte (preserved thinking)."""
    request = {"model": config.model, "max_tokens": config.max_output_tokens,
               "thinking": {"type": "adaptive", "display": "summarized"},
               "output_config": {"effort": config.effort},
               "system": system_blocks(canon_text, cache=True),
               "messages": _with_last_user_cache(messages)}
    if betas:
        request["extra_headers"] = {"anthropic-beta": ",".join(betas)}
    return request
