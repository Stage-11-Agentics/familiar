"""Reads the phone's fallback list (ios/Familiar/Rules.swift, used only if the bundled no_ais.json cannot be read) as
Swift builds it, then against the server's corpora (tests/test_w15_phrases.py), as the watch reads a line: every line
that stays must stay, and most requests must leave. On a Mac it also compares ICU (the phone's engine) line by line.
Usage, from the repo root: `uv run python scripts/no_ais/fallback.py`. Exit 1 on a false leave, a request rate under
half, or an engine difference. The review of 5f848f6 (Dec 3): 0 of 506 stay lines left, 144 of 225 requests did."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tests"))
import test_w15_phrases as corpora  # noqa: E402

RAW = re.compile(r'#"(.*?)"#')


def swift_fallback() -> dict:
    """`fallbackNormalize` and `fallbackPatterns` from Rules.swift: raw strings joined, `\\#(part)` filled in."""
    src = (root / "ios" / "Familiar" / "Rules.swift").read_text()
    block = src[src.index("private static let fallbackNormalize"):src.index("init?(normalize")]
    parts: dict[str, str] = {}
    out: dict = {}

    def fill(text: str) -> str:
        return re.sub(r"\\#\((\w+)\)", lambda m: parts[m.group(1)], text)

    for decl in re.split(r"\n    private static let ", "\n    " + block)[1:]:
        name = decl.split(" ", 1)[0].rstrip(":")
        body = re.sub(r"(?m)^\s*//.*$", "", decl).split("\n    ///")[0]
        if name == "fallbackNormalize":
            out["normalize"] = [[r, t] for r, t in re.findall(r'#"(.*?)"#, "(.*?)"\]', body)]
        elif name == "fallbackPatterns":
            out["patterns"] = [fill("".join(RAW.findall(x))) for x in re.split(r"\]\s*\.joined\(\)", body)[:-1]]
        else:
            parts[name] = fill("".join(RAW.findall(body)))
    return out


def main() -> int:
    lists = swift_fallback()
    norm = [(re.compile(a), b) for a, b in lists["normalize"]]
    pats = [re.compile(p) for p in lists["patterns"]]

    def normalized(text: str) -> str:
        for r, b in norm:
            text = r.sub(b, text)
        return text.strip()

    def heard(text: str) -> tuple[int, str] | None:
        said = normalized(text.lower())
        return next(((i, m.group(0)) for i, p in enumerate(pats) if (m := p.search(said))), None)

    ex = corpora.PHRASES["examples"]
    stay = (corpora.ORDINARY + corpora.HEARING + corpora.BLIND_ORDINARY + ex["stay"] + corpora.DESCRIPTIONS_STAY
            + [f"{a} {b}" for a, b in corpora.ORDINARY_PAIRS])
    leave = corpora.REQUESTS + corpora.BLIND_REQUESTS + ex["leave"] + corpora.DESCRIPTIONS_LEAVE
    false = [(x, heard(x)) for x in stay if heard(x)]
    hits = sum(heard(x) is not None for x in leave)
    print(f"{len(pats)} patterns; {len(false)} of {len(stay)} stay lines left; {hits} of {len(leave)} requests left")
    for x, h in false:
        print("  false leave:", x, h)
    bad = bool(false) or hits * 2 <= len(leave)
    if sys.platform == "darwin" and shutil.which("osascript"):
        texts = stay + leave
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "icu.js").write_text(corpora.ICU)
            (Path(tmp) / "list.json").write_text(json.dumps(lists))
            (Path(tmp) / "texts.json").write_text(json.dumps(texts))
            cp = subprocess.run(["osascript", "-l", "JavaScript", f"{tmp}/icu.js", f"{tmp}/list.json",
                                 f"{tmp}/texts.json"], capture_output=True, text=True, timeout=120)
        icu = json.loads(cp.stdout)
        differ = [t for t, (said, i, w) in zip(texts, icu, strict=True)
                  if (normalized(t.lower()), *(heard(t) or (None, None))) != (said, i, w)]
        print(f"ICU: {len(differ)} of {len(texts)} lines read differently")
        bad = bad or bool(differ)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
