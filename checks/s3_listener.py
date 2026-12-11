"""S3: the listener holds its tongue. The live listener on the private canon over the talk fixture's reference
transcript: 1 to 6 valid cards under 40 words, spend logged per request and per hour, a cache hit on every request
after the first of its model (w5: the composer has its own cache). Quality is judged at review, not here. Spends real
money: guarded by the run's spend ledger.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    check_env,
    fail,
    familiar,
    fixture,
    parse_local,
    passed,
    read_jsonl,
    spend_guard,
    spend_record,
    temp_home,
)

KINDS = {"comment", "question", "fact", "remember"}
REQUEST_FIELDS = ("at", "model", "trigger", "input_tokens", "output_tokens", "cache_read_input_tokens",
                  "cache_creation_input_tokens", "usd", "card_id")


def verify(out: Path) -> str:
    cards = read_jsonl(out / "cards.jsonl")
    for c in cards:
        print(f"card {c.get('kind')}: {c.get('text')}")
    if not 1 <= len(cards) <= 6:
        fail(f"{len(cards)} cards in 10 minutes; expected 1 to 6")
    for c in cards:
        if c.get("kind") not in KINDS:
            fail(f"card {c.get('id')} kind {c.get('kind')!r} not one of {sorted(KINDS)}")
        text = (c.get("text") or "").strip()
        if not text or len(text.split()) >= 40:
            fail(f"card {c.get('id')} text is empty or not under 40 words ({len(text.split())})")
        parse_local(c.get("emitted_at"), f"card {c.get('id')} emitted_at")

    rows = read_jsonl(out / "requests.jsonl")
    if not rows:
        fail("requests.jsonl is empty")
    for i, r in enumerate(rows):
        missing = [k for k in REQUEST_FIELDS if k not in r]
        if missing:
            fail(f"request row {i} lacks {missing}")
        if not isinstance(r["usd"], (int, float)):
            fail(f"request row {i} usd is not a number: {r['usd']!r}")
        parse_local(r["at"], f"request row {i} at")
        # (w5) each model keeps its own cache: the first row of each model (the composer's first call) writes it
        if any(q.get("model") == r.get("model") for q in rows[:i]) and not (r.get("cache_read_input_tokens") or 0) > 0:
            fail(f"request row {i} ({r.get('model')}) had no cache hit "
                 f"(cache_read_input_tokens={r.get('cache_read_input_tokens')})")

    session_json = out / "session.json"
    if not session_json.exists():
        fail("session.json missing")
    spend = json.loads(session_json.read_text()).get("spend") or {}
    for k in ("usd", "usd_per_hour"):
        if not isinstance(spend.get(k), (int, float)):
            fail(f"session.json spend.{k} missing or not a number: {spend!r}")
    return f"{len(cards)} cards, {len(rows)} requests, ${spend['usd']:.4f} (${spend['usd_per_hour']:.2f}/h)"


def main() -> None:
    spend_guard()
    ref = fixture("talk.ref.json")
    with temp_home() as home:
        env = check_env(home, real_canon=True)
        out = home / "s"
        try:
            cp = familiar(["listen", str(ref), "--out", str(out), "--speed", "20", "--listener", "live",
                           "--realm", "personal"], env, timeout=540)
            if cp.returncode != 0:
                fail(f"listen exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
            summary = verify(out)
        finally:
            usd = spend_record("s3", out)
            print(f"spend recorded: ${usd:.4f}")
    passed(f"S3 {summary}")


if __name__ == "__main__":
    main()
