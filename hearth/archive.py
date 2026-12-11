"""Durable transcript: append-only JSONL, schema exactly SPEC §8.4. Each line is flushed + fsync'd,
so `kill -9` loses at most the in-flight line. Spend is priced here per turn; the room never shows
it, only the c11 bar and `/cost` do (operator's ruling 2026-10-23, SPEC §7.5)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

# Usage fields summed into the banked `total_usage` (SPEC §8.4).
_USAGE_FIELDS = ("input_tokens", "output_tokens",
                 "cache_read_input_tokens", "cache_creation_input_tokens", "web_search_requests")
_SEARCH_USD = 0.01  # web search: $10 per 1,000 searches (its dynamic filtering runs free)

# $/MTok (input, output, cache read) as of 2026-10; a 5-min cache write bills 1.25× input.
# Longest prefix wins against the configured stone; an unknown stone → est_cost_usd stays null
# (never guess a price into a durable archive).
_PRICES = {"claude-fable-5-2": (8.0, 40.0, 0.20), "claude-fable-5-1": (10.0, 50.0, 0.25), "claude-mythos-5-1": (10.0, 50.0, 0.25),
           "claude-fable-5": (10.0, 50.0, 1.0), "claude-mythos-5": (10.0, 50.0, 1.0),
           "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-opus-4": (5.0, 25.0, 0.5),
           "claude-sonnet-5-5": (2.0, 10.0, 0.20), "claude-sonnet": (3.0, 15.0, 0.3),
           "claude-haiku-4-5": (1.0, 5.0, 0.1)}


def _usd(model: str, totals: dict) -> float | None:
    matches = [prefix for prefix in _PRICES if model.startswith(prefix)]
    if not matches:
        return None
    inp, out, read = _PRICES[max(matches, key=len)]
    return (totals.get("input_tokens", 0) * inp + totals.get("output_tokens", 0) * out
            + totals.get("cache_read_input_tokens", 0) * read
            + totals.get("cache_creation_input_tokens", 0) * inp * 1.25) / 1e6 \
        + totals.get("web_search_requests", 0) * _SEARCH_USD


def est_cost(model: str, totals: dict) -> float | None:
    usd = _usd(model, totals)
    return None if usd is None else round(usd, 4)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M")


class Archive:
    """Writer for a single sitting's transcript file. `stamp` labels the file and the proposals.md
    heading (SPEC §9.5), so the two always agree."""

    def __init__(self, path: Path, stamp: str):
        self.path = Path(path)
        self.stamp = stamp
        self._fh = open(self.path, "a", encoding="utf-8")
        self._totals: dict[str, int] = {}
        self._model = ""
        self._usd: float | None = 0.0  # priced per turn by the stone that answered it
        self.turns: list[dict] = []  # this sitting's spoken turns, for /save
        self.saved: set[Path] = set()  # files /save wrote this sitting

    @classmethod
    def create(cls, home: Path, archive_dir: str, canon) -> "Archive":
        directory = Path(home) / archive_dir
        directory.mkdir(parents=True, exist_ok=True)
        base = stamp = _stamp()
        n = 2
        while (directory / f"{stamp}-{canon.sha7}.jsonl").exists():  # /new within the same minute
            stamp, n = f"{base}-{n}", n + 1
        return cls(directory / f"{stamp}-{canon.sha7}.jsonl", stamp)

    def _write(self, obj: dict) -> None:
        self._fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._fh.flush()
        os.fsync(self._fh.fileno())

    def open_event(self, canon, config, tokens: int) -> None:
        self._model = config.model  # the stone prices the sitting (est_cost at banked)
        self._write({"event": "open", "t": _now_iso(), "canon_version": canon.version,
                     "canon_sha": canon.sha7, "canon_tokens": tokens,
                     "model": config.model, "effort": config.effort})

    def turn(self, role: str, text: str, *, usage: dict | None = None,
             interrupted: bool | None = None, content: list[dict] | None = None,
             refusal: bool | None = None, model: str | None = None,
             effort: str | None = None) -> None:
        obj: dict = {"event": "turn", "t": _now_iso(), "role": role, "text": text}
        obj.update({k: v for k, v in (("model", model), ("effort", effort), ("content", content),
                                      ("refusal", refusal)) if v})
        if usage is not None:
            obj["usage"] = usage
            for field in _USAGE_FIELDS:
                if field in usage:
                    self._totals[field] = self._totals.get(field, 0) + usage[field]
            usd = _usd(model or self._model, usage)
            self._usd = None if usd is None or self._usd is None else self._usd + usd
        if text:
            self.turns.append({"role": role, "text": text, "model": model})
        if interrupted is not None:
            obj["interrupted"] = interrupted
        self._write(obj)

    def command(self, name: str, **detail) -> None:  # room and operator commands, with any change
        self._write({"event": "command", "t": _now_iso(), "name": name, **detail})

    def system(self, message: dict) -> None:  # a tool change, exactly as the entity received it
        self._write({"event": "system", "t": _now_iso(), "content": message["content"]})

    def tool_results(self, blocks: list[dict]) -> None:  # client tool results, exactly as sent
        self._write({"event": "tool_results", "t": _now_iso(), "content": blocks})

    def spent(self) -> tuple[float | None, dict]:  # this sitting so far: (usd, token totals)
        return self._usd, dict(self._totals)

    def quiet(self, seconds: float) -> None:  # the idle notice shown in the room (SPEC §7.2)
        self._write({"event": "quiet", "t": _now_iso(), "seconds": round(seconds)})

    def ceremony(self, proposals: list[dict], dispositions: list[dict]) -> None:
        self._write({"event": "ceremony", "t": _now_iso(),
                     "proposals": proposals, "dispositions": dispositions})

    def banked(self) -> None:
        # Recorded here and never rendered in the room (REFUSED: no metrics in the room).
        self._write({"event": "banked", "t": _now_iso(), **self._spend()})

    def lapse(self) -> None:
        self._write({"event": "lapse", "t": _now_iso(), **self._spend()})

    def _spend(self) -> dict:
        unknown = self._usd is None or not (self._model or self._totals)  # no stone, no guess
        usd = None if unknown else round(self._usd, 4)
        return {"total_usage": dict(self._totals), "est_cost_usd": usd}

    def close(self) -> None:
        try:
            self._fh.close()
        except OSError:
            pass


def day_spend(directory: Path, day: str) -> float:
    """Every sitting archived on a local date (file stamps are local), priced turn by turn."""
    usd = 0.0
    for path in sorted(Path(directory).glob(f"{day}-*.jsonl")):
        model = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if obj.get("event") == "open":
                model = obj.get("model", "")
            elif obj.get("event") == "turn" and obj.get("usage"):
                usd += _usd(obj.get("model") or model, obj["usage"]) or 0.0
    return usd
