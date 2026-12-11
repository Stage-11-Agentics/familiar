"""Small filesystem helpers shared by cli, ceremony, and (later) merge."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path


def atomic_write(path: Path, data: str) -> None:
    """Write via temp + rename in the same directory (SPEC §13 atomic writes)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)  # never leave a stray .tmp on a failed replace
        raise


def git_run(home: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(home), *args], capture_output=True, text=True)


def git_checked(home: Path, *args: str) -> None:
    r = git_run(home, *args)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip() or r.stdout.strip()}")


def git_commit(home: Path, message: str) -> None:
    # HEARTH_HOME is a private data repo: never sign its commits (a global commit.gpgsign with gpg
    # unreachable — e.g. the pipx artifact in a clean shell — must not break init/merge), and fall
    # back to a stable identity when none is configured.
    base = ["git", "-C", str(home), "-c", "commit.gpgsign=false"]
    r = subprocess.run([*base, "commit", "-m", message], capture_output=True, text=True)
    if r.returncode != 0 and "identity" in (r.stderr + r.stdout).lower():
        r = subprocess.run([*base, "-c", "user.name=hearth", "-c", "user.email=hearth@localhost",
                            "commit", "-m", message], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git commit failed: {r.stderr.strip() or r.stdout.strip()}")


def open_editor(text: str, *, fallback_editor: str | None = None) -> str | None:
    """Edit `text` in `$EDITOR` (or `fallback_editor`) and return it; None when neither is set, so a
    caller can fall back to inline entry (ceremony amend, SPEC §9.3) in a scripted context."""
    editor = os.environ.get("EDITOR") or fallback_editor
    if not editor:
        return None
    fd, name = tempfile.mkstemp(prefix="hearth-", suffix=".md")
    os.close(fd)
    tmp = Path(name)
    try:
        tmp.write_text(text, encoding="utf-8")
        subprocess.run([editor, str(tmp)])
        return tmp.read_text(encoding="utf-8")
    finally:
        tmp.unlink(missing_ok=True)
