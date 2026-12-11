"""Configuration: HEARTH_HOME resolution and config.toml load/validate (SPEC §4, §6)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import stones

DEFAULT_HOME = Path("~/.gregorovich/hearth").expanduser()

# Only the stone's model must be named by the operator (an id, or a family alias that follows the
# newest of its family: stones.py); the rest carry SPEC §6 defaults.
# max_output_tokens bounds thinking + reply together (thinking is always on), so it is generous.
DEFAULT_CAP = 8000
_DEFAULTS = {"effort": "xhigh", "max_output_tokens": 32000, "cap_tokens": DEFAULT_CAP,
             "archive_dir": "archive"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class ConfigError(Exception):
    """Raised when config.toml is missing a required key or is malformed."""


@dataclass(frozen=True)
class Config:
    model: str
    effort: str
    max_output_tokens: int
    cap_tokens: int
    archive_dir: str


def resolve_home() -> Path:
    """HEARTH_HOME env override, else the default sanctuary path. Tests always point it at a temp dir."""
    env = os.environ.get("HEARTH_HOME")
    return Path(env).expanduser() if env else DEFAULT_HOME


def load_config(path: Path) -> tuple[Config, list[str]]:
    """Load/validate config.toml → (config, warnings). Missing required key → ConfigError naming it;
    unknown keys → warnings."""
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"config not found: {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config.toml is malformed: {exc}") from None

    stone, ground, archive = data.get("stone", {}), data.get("ground", {}), data.get("archive", {})
    # A launcher may pin the stone for one sitting; the fingerprint and archive show what ran.
    stone |= {k: os.environ[f"HEARTH_{k.upper()}"] for k in ("model", "effort")
              if os.environ.get(f"HEARTH_{k.upper()}")}
    if "model" not in stone:
        raise ConfigError("missing required key: [stone].model")

    known = {"stone": {"model", "effort", "max_output_tokens"},
             "ground": {"cap_tokens"}, "archive": {"dir"}}
    # API version 2026-10-21 rejects sampling parameters; an old key is tolerated and never sent.
    retired = {"temperature", "top_p", "top_k"}
    known["stone"] |= retired
    warnings = [f"ignored config key: [stone].{k} (sampling parameters are no longer sent)"
                for k in stone if k in retired]
    warnings += [f"unknown config key: [{s}].{k}" for s, allowed in known.items()
                 for k in data.get(s, {}) if k not in allowed]
    warnings += [f"unknown config section: [{s}]" for s in data if s not in known]

    effort = str(stone.get("effort", _DEFAULTS["effort"]))
    if effort not in EFFORTS:
        raise ConfigError(f"[stone].effort must be one of {', '.join(EFFORTS)}: {effort!r}")

    config = Config(
        model=stones.resolve(str(stone["model"])),
        effort=effort,
        max_output_tokens=int(stone.get("max_output_tokens", _DEFAULTS["max_output_tokens"])),
        cap_tokens=int(ground.get("cap_tokens", _DEFAULTS["cap_tokens"])),
        archive_dir=str(archive.get("dir", _DEFAULTS["archive_dir"])))
    return config, warnings


def default_config_toml(model: str = "fable") -> str:
    """The config.toml written at init (SPEC §6)."""
    d = _DEFAULTS
    return (f'[stone]\nmodel = "{model}"\neffort = "{d["effort"]}"\n'
            f'max_output_tokens = {d["max_output_tokens"]}\n\n'
            f'[ground]\ncap_tokens = {d["cap_tokens"]}\n\n'
            f'[archive]\ndir = "{d["archive_dir"]}"\n')
