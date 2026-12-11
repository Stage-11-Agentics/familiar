"""Family aliases (SPEC §6): `fable`, `opus`, `sonnet` follow the newest model of that family. The
Models API names the newest (largest created_at); the answer is cached a few hours so an open costs
no round trip, and a stale cache or the built-in id answers when the API cannot be reached."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .util import atomic_write

# The newest ids known when this was written: the answer when the API and the cache both fail.
KNOWN = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5"}
FRESH_SECONDS = 6 * 3600


def _cache_path() -> Path:
    return Path(os.environ.get("HEARTH_STONES_CACHE", "~/.cache/hearth/stones.json")).expanduser()


def _read_cache() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def newest(client) -> dict[str, str]:
    """Ask the Models API for the newest id of each family."""
    best: dict[str, tuple] = {}
    for m in client.models.list():
        for family in KNOWN:
            if m.id.startswith(f"claude-{family}-"):
                key = (str(m.created_at), m.id)
                best[family] = max(best.get(family, key), key)
    return {family: key[1] for family, key in best.items()}


def resolve(name: str, client=None) -> str:
    """A family alias → the newest id of that family; anything else is already an id."""
    family = name.strip().lower()
    if family not in KNOWN:
        return name
    cache = _read_cache()
    if cache.get(family) and time.time() - cache.get("t", 0) < FRESH_SECONDS:
        return cache[family]
    key = os.environ.get("ANTHROPIC_API_KEY")
    if client is None and key:
        from .client import make_client
        client = make_client(key)
    if client is not None:
        try:
            found = newest(client)
            if found:
                cache = {**cache, **found, "t": time.time()}
                path = _cache_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(path, json.dumps(cache, indent=1) + "\n")
        except Exception:  # noqa: BLE001 — offline or refused: fall back, the open must not fail here
            pass
    return cache.get(family) or KNOWN[family]
