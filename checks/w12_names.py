"""W12 Names: an attendee's full name said exactly beats a shorter name of someone else at that place (PROTOCOL.md,
w12). Without it, an attendee whose first name is a one-word speaker's name (here "Corwin Kole" and the speaker
`corwin`) would card the speaker: a card for the wrong person, made on a guess. Each now cards
only on its own exact name; where someone else's name covers as many words or more, that name still wins.

A synthetic people file (no real person), shaped as the real cases: the speaker `ilse` (one word, lower case, with a
`sounds_like`) and the attendee Ilse Varga; `other-tamar` (`tamar`) and the attendee Tamar Okafor; the speaker Marlow
Prentice and the attendee Marlow Prentice Price (a two-word name a three-word one goes on from). Guards, right before
too: the speaker Mira (`sounds_like` Myra) and the attendee Myra Okoro; the speaker Wren Adair Hale and the attendee
Wren Adair (inside a longer name); `other` Petra Lindgren and an attendee of that name; the speaker Orrin Vale
(`sounds_like` Oren Vail) and an attendee Oren Vail.

1. `familiar listen --listener fake` over TURNS: exactly the wanted person cards in order, with `heard` and `heard_as`
   (each attendee's full name cards that attendee, in an introduction or not; each shorter name alone still cards its
   own person; a name as long or longer still wins).
2. `familiar serve --stt script:<TURNS> --listener fake` with FAMILIAR_PEOPLE: a producer streams the audio; the same
   cards reach its socket, each within 1 s of its line, equal to its cards.jsonl row.
3. The real people file (`--people`, default `~/familiar-fixtures/people/people.json`, read only), when it holds
   attendees: each attendee of two or more words (their name as said) cards that attendee in a mention and in an
   introduction, unless the name is two attendees' or their slug someone else's (no one), or someone else's name as
   long or longer is heard there; never someone whose names are all shorter. Each person the file without attendees
   names on an attendee's line (`corwin`, `other-benedikt`) is still named by their own name alone, as without them.

Run: `checks/on_atlas.sh w12_names.py [--people <file>]`. Budget: about 20 s.
"""
import argparse
import asyncio
import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    FIXTURES,
    RATE,
    Client,
    check_env,
    fail,
    familiar,
    passed,
    read_jsonl,
    server,
    session_dirs,
    temp_home,
    tone_pcm,
)

LINE_TO_CARD_S = 1.0
FRAME_N = RATE // 10
MEN, INTRO = "mentioned", "introduced"
OTHERS = [
    {"slug": "ilse", "name": "ilse", "sounds_like": ["Ilsa"], "one_line": "Writes under one name."},
    {"slug": "other-tamar", "name": "tamar", "kind": "other", "shown_as": "tamar"},
    {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
    {"slug": "marlow-prentice", "name": "Marlow Prentice", "one_line": "Builds tide gauges."},
    {"slug": "wren-adair-hale", "name": "Wren Adair Hale"},
    {"slug": "other-petra-lindgren", "name": "Petra Lindgren", "kind": "other"},
    {"slug": "orrin-vale", "name": "Orrin Vale", "sounds_like": ["Oren Vail"]},
]


def attendee(n: int, name: str) -> dict:
    return {"slug": f"attendee-{n}", "name": name, "kind": "attendee", "one_line": "", "openers": [], "photos": [],
            "site_profile": {"line": "Researcher", "url": f"https://tickets.example.org/people/{n}"}}


ATTENDEES = [attendee(801, "Ilse Varga"), attendee(802, "Tamar Okafor"), attendee(803, "Myra Okoro"),
             attendee(804, "Marlow Prentice Price"), attendee(805, "Wren Adair"), attendee(806, "Petra Lindgren"),
             attendee(807, "Oren Vail")]
# (start, end, text, the person cards it brings: (slug, heard, heard_as)). Each person once: no 10-minute re-show.
TURNS = [
    (0.5, 2.3, "Welcome back to the afternoon session.", []),
    (2.5, 4.3, "I talked with Ilse Varga yesterday.", [("attendee-801", MEN, None)]),
    (4.5, 6.3, "Ilse.", [("ilse", MEN, None)]),
    (6.5, 8.3, "Hi, I'm Tamar Okafor.", [("attendee-802", INTRO, None)]),
    (8.5, 10.3, "I saw Tamar there.", [("other-tamar", MEN, None)]),
    (10.5, 12.3, "I met Myra Okoro today.", [("attendee-803", MEN, None)]),
    (12.5, 14.3, "Myra.", [("mira", MEN, "Myra")]),
    (14.5, 16.3, "And this is Marlow Prentice Price!", [("attendee-804", INTRO, None)]),
    (16.5, 18.3, "Marlow Prentice spoke first.", [("marlow-prentice", MEN, None)]),
    (18.5, 20.3, "I talked with Wren Adair today.", [("attendee-805", MEN, None)]),
    (20.5, 22.3, "Then Wren Adair Hale stood up.", [("wren-adair-hale", MEN, None)]),
    (22.5, 24.3, "I'm Petra Lindgren.", [("other-petra-lindgren", INTRO, None)]),
    (24.5, 26.3, "Oren Vail asked the last question.", [("orrin-vale", MEN, "Oren Vail")]),
]
WANT = [c for *_, cards in TURNS for c in cards]


def write_files(folder: Path) -> tuple[Path, Path]:
    folder.mkdir(parents=True)
    people, ref = folder / "people.json", folder / "ref.json"
    people.write_text(json.dumps({"people": OTHERS + ATTENDEES}))
    ref.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": x} for s, e, x, _ in TURNS]}))
    return people, ref


def person_cards(cards: list[dict]) -> list[dict]:
    return [c for c in cards if c.get("kind") == "person"]


def got(cards: list[dict]) -> list[tuple]:
    return [((c.get("person") or {}).get("slug"), c.get("heard"), c.get("heard_as")) for c in person_cards(cards)]


def leg_listen(home: Path, people: Path, ref: Path) -> None:
    out = home / "listen"
    args = ["listen", str(ref), "--out", str(out), "--realm", "personal", "--listener", "fake", "--speed", "20",
            "--people", str(people)]
    cp = familiar(args, check_env(home), timeout=300)
    if cp.returncode != 0:
        fail(f"`familiar {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
    if got(read_jsonl(out / "cards.jsonl")) != WANT:
        fail(f"listen: person cards {got(read_jsonl(out / 'cards.jsonl'))}; expected {WANT}")


async def drive(ws: str, pcm: bytes) -> tuple[Client, list[float]]:
    async with Client(ws) as p:
        task = p.follow()
        await p.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE, mode="talk")
        await p.wait("started", 10)
        k, n = 0, len(pcm) // 2
        while k < n:
            m = min(FRAME_N, n - k)
            await p.audio(k, pcm[2 * k:2 * (k + m)])
            k += m
            await asyncio.sleep(0.01)
        await p.wait("ack", 15, samples=n)
        await p.wait("transcript", 5, text=TURNS[-1][2])
        await asyncio.sleep(LINE_TO_CARD_S + 0.5)
        task.cancel()
        return p, list(p.at)


def leg_serve(home: Path, people: Path, ref: Path) -> None:
    env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
    with server(env, "--stt", f"script:{ref}", "--listener", "fake") as srv:
        p, at = asyncio.run(drive(srv["ws"], tone_pcm(TURNS[-1][1] + 1.0)))
    wire = [m for m in p.seen if m.get("type") == "card" and m.get("kind") == "person"]
    if got(wire) != WANT:
        fail(f"serve: person cards on the producer's socket {got(wire)}; expected {WANT}")
    when = {id(m): t for m, t in zip(p.seen, at, strict=False)}
    lines = {m.get("text"): when[id(m)] for m in p.seen if m.get("type") == "transcript" and m.get("final")}
    texts = [x for _, _, x, cards in TURNS for _ in cards]
    for card, text in zip(wire, texts, strict=True):
        lag = when[id(card)] - lines.get(text, float("inf"))
        if not 0 <= lag <= LINE_TO_CARD_S:
            fail(f"serve: the card of {card['person']['slug']} came {lag:.2f} s after its line {text!r}")
    sessions = session_dirs(home, "personal")
    if len(sessions) != 1 or person_cards(read_jsonl(sessions[0] / "cards.jsonl")) != wire:
        fail("serve: the person cards on the wire differ from their cards.jsonl rows")


def leg_real(path: Path) -> str:
    from familiar import people as fp

    ppl = fp.load(path)
    others = [p for p in ppl.people if not fp.is_attendee(p)]
    attendees = [p for p in ppl.people if fp.is_attendee(p)]
    if not attendees:
        return f"the real file ({len(ppl.people)} people) has no attendees"
    with tempfile.TemporaryDirectory() as d:
        alone = Path(d) / "people.json"
        alone.write_text(json.dumps({"people": others}))
        before = fp.load(alone)

    def seen(people, text):
        return [(p["slug"], h, a) for p, h, a in people.named_as(text)]

    def longest(person) -> int:                        # the most words any of a person's names is said in
        return max(len(fp.words(n)) for n in [str(person["name"]), *fp.sounds_like(person)])

    said = {a["slug"]: " ".join(fp._said_name(str(a["name"])).split()) for a in attendees}
    twice = Counter(" ".join(fp.words(s)) for s in said.values())
    carded, by_other, no_one, shorter = [], [], [], {}
    for a in attendees:
        name = said[a["slug"]]
        if len(name.split()) < 2:
            continue
        mention, intro = f"I talked with {name} yesterday.", f"Hi, I'm {name}."
        now = (seen(ppl, mention), seen(ppl, intro))
        for slug, _, _ in seen(before, mention):
            shorter[slug] = before.by_slug[slug]
        if now == ([(a["slug"], MEN, None)], [(a["slug"], INTRO, None)]):
            carded.append(name)
            continue
        hits = {s for line in now for s, _, _ in line}
        if any(fp.is_attendee(ppl.by_slug[s]) for s in hits):
            fail(f"real file: {name!r} cards another attendee: {now}")
        if hits:
            if any(longest(ppl.by_slug[s]) < len(fp.words(name)) for s in hits):
                fail(f"real file: {name!r} cards someone whose names are all shorter: {now}")
            by_other.append(f"{name} ({', '.join(sorted(hits))})")
        elif twice[" ".join(fp.words(name))] > 1 or ppl.by_slug.get(a["slug"]) is not a:
            no_one.append(name)
        else:
            fail(f"real file: {name!r} cards no one, though their name and slug are their own")
    for slug, p in shorter.items():
        name = " ".join(str(p["name"]).split())
        for line in (f"I talked with {name} yesterday.", f"I'm {name}.", f"{name}.", f"I saw {name} there."):
            if seen(ppl, line) != seen(before, line) or slug not in [s for s, _, _ in seen(ppl, line)]:
                fail(f"real file: {line!r} names {seen(ppl, line)}; without the attendees {seen(before, line)}")
    print(f"real file: someone else's name as long or longer where an attendee's is: {by_other}; no one: {no_one}")
    return (f"the real file's {len(attendees)} attendees: {len(carded)} of two or more words carded by their own name "
            f"(a mention and an introduction), {len(by_other)} by someone else's as long or longer, {len(no_one)} by "
            f"no one; the {len(shorter)} people named on an attendee's line without the attendees "
            f"({', '.join(sorted(shorter))}) still named by their own name alone")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=Path, default=FIXTURES / "people" / "people.json")
    args = ap.parse_args()
    started = time.monotonic()
    with temp_home("familiar-w12names-") as home:
        people, ref = write_files(home / "files")
        leg_listen(home, people, ref)
        (home / "serve").mkdir()
        leg_serve(home / "serve", people, ref)
    real = leg_real(args.people.expanduser()) if args.people.expanduser().is_file() else "no real file"
    passed(f"W12 Names: {len(WANT)} person cards through listen and the socket (each within {LINE_TO_CARD_S:.0f} s): "
           f"each attendee's full name over a shorter name, each shorter name alone its own person, a name as long or "
           f"longer still its own; {real}; {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
