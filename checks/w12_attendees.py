"""W12 Attendees: conference attendees in the people file, carded only on their exact full name (PROTOCOL.md, w12). An
attendee list the operator supplies joins the people file, each entry `"kind": "attendee"`: a name, perhaps their own
words (`site_profile`), `links`, `lately`, mostly no photo, openers or talks.

A synthetic people file (no real person): seven speakers and organisers (one with a photo; `sounds_like` on two; one
`kind` `other`), 250 generated attendees and twelve more that test the edges: Theo Brandvold (plain); Mara Lindqvist
(shares a speaker's first name); an attendee named Marlow Prentice with the speaker Marlow Prentice's slug; Petra
Brandt (a speaker's first and last words); `Halvard Ystad (Hal)`; Dorian Ames Calderwood; Wendell (one word); Ines
Sandoval with her own `sounds_like` `Inez`; two attendees both named Pia Novak; Orla Pembrook with a speaker's slug;
Tamsin Orrin, whose name runs on into the speaker Orrin Vale's. The same file without the attendees beside it.

1. `familiar listen --listener fake` over TURNS: exactly the wanted person cards in order, with `heard` and `heard_as`
   (an attendee's full name said exactly cards them, in an introduction or not, in lower case, with an aside dropped;
   their first name, first and last words, a letter off, their own `sounds_like`, a one-word name, a shared name and
   a slug that is someone else's card no one; `Tamsin Orrin Vale` is Orrin Vale; a repeat mention under 10 minutes
   shows nothing; and, by T5, Dec 3, a first name alone that an attendee shares, `Mara`, cards no one, the speaker
   included). Without the attendees: the same cards less the attendees', plus the speaker Mara Quillfeather's.
2. `familiar serve --stt script:<TURNS> --listener fake` with FAMILIAR_PEOPLE: a producer streams the audio; the same
   cards reach its socket, each within 1 s of its line, equal to its cards.jsonl row. An attendee's card is an
   ordinary person card (`photo` and `photo_url` null, `openers` and `talks` empty, the profile they wrote); the
   speaker Marlow Prentice's carries his photo. `GET /people/<slug>/photo`: 404 for each attendee, the speaker's exact
   bytes for `marlow-prentice`, whose slug an attendee shares.
3. `familiar request` with FAMILIAR_PEOPLE and FAMILIAR_EVENT: the first request is byte for byte the one made from
   the file without attendees (no attendee on the roster; the prompt the cache keeps does not grow).
4. The real people file (`--people`, default `~/familiar-fixtures/people/people.json`, read only), when present:
   every line made from a non-attendee's names (full, first, possessive, a letter off, each `sounds_like` entry, in
   and out of introductions) and from each attendee's first name and letter-off name names exactly whom it names with
   the attendees taken out, and no attendee. On the person-card paths (`named_as(..., cards=True)`) the same holds
   but for T5 (PROTOCOL.md, "Attendees"): a line may card fewer people than without the attendees, never others, and
   each one left out has a first name that some attendee also has. Each attendee of two or more words is carded by
   their name unless someone else's name is heard there; the roster and the Whisper names prompt are as without them;
   it loads, and a line matches, in well under a millisecond a person and a line.

Run: `checks/on_atlas.sh w12_attendees.py [--people <file>]`. Budget: about 30 s.
"""
import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request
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
PHOTO = b"\xff\xd8\xff\xe0w12-speaker-photo"
EVENT = "the conference"
SPEAKERS = [
    {"slug": "marlow-prentice", "name": "Marlow Prentice", "one_line": "Builds tide gauges.",
     "photos": [{"src": "photos/marlow.jpg"}], "openers": ["What are you building now?"],
     "sounds_like": ["Marlow Prentiss"]},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies shared memory."},
    {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
    {"slug": "petra-j-brandt", "name": "Petra J. Brandt", "one_line": "Writes about zoning."},
    {"slug": "saoirse-brennan", "name": "Saoirse Brennan", "speakable": False},
    {"slug": "other-benedikt", "name": "Benedikt", "kind": "other"},
    {"slug": "orrin-vale", "name": "Orrin Vale", "one_line": "Runs the evening track."},
]
SYLLABLES = ("ka", "lo", "mi", "ren", "do", "sa", "vi", "tor", "el", "an", "bri", "quin", "ash", "ju", "nor", "pel")


def attendee(slug: str, name: str, **extra) -> dict:
    n = slug.rsplit("-", 1)[-1]
    return {"slug": slug, "name": name, "kind": "attendee", "track": "", "listed_as": "Researcher",
            "identity": "directory", "one_line": "", "handles": "", "look_for": "", "openers": [], "photos": [],
            "links": [f"https://example.org/{n}"],
            "site_profile": {"name_on_site": name, "line": "Researcher", "about": "", "links": [],
                             "url": f"https://tickets.example.org/people/{n}"},
            "lately": "On X since Oct 1 (our summary of 3 posts): writes about agents.", **extra}


def generated(k: int) -> str:
    a, b, c, d = (SYLLABLES[(k // 16 ** j) % 16] for j in range(4))
    return f"{(a + c).title()} {(b + d + a).title()}"


GEN = [generated(k * 37 + 5) for k in range(250)]
EDGES = [attendee("attendee-901", "Theo Brandvold"), attendee("attendee-902", "Mara Lindqvist"),
         {**attendee("attendee-903", "Marlow Prentice"), "slug": "marlow-prentice"},
         attendee("attendee-904", "Petra Brandt"), attendee("attendee-905", "Halvard Ystad (Hal)"),
         attendee("attendee-906", "Dorian Ames Calderwood", openers=["Which result would you overturn?"]),
         attendee("attendee-907", "Wendell"), attendee("attendee-908", "Ines Sandoval", sounds_like=["Inez"]),
         attendee("attendee-909", "Pia Novak"), attendee("attendee-910", "Pia Novak"),
         {**attendee("attendee-911", "Orla Pembrook"), "slug": "mara-quillfeather"},
         attendee("attendee-912", "Tamsin Orrin")]
ATTENDEES = [attendee(f"attendee-{k}", n) for k, n in enumerate(GEN)] + EDGES
LUNCH = GEN[123]
MEN, INTRO = "mentioned", "introduced"
# (start, end, text, the person cards it brings: (slug, heard, heard_as))
TURNS = [
    (0.5, 2.3, "Welcome back to the afternoon session.", []),
    (2.5, 4.3, "I talked with Theo Brandvold yesterday.", [("attendee-901", MEN, None)]),
    (4.5, 6.3, "Have you met Theo yet? I'm Theo, he said.", []),
    (6.5, 8.3, "I'm Mara Lindqvist, by the way.", [("attendee-902", INTRO, None)]),
    (8.5, 10.3, "I think Mara has a talk later today.", []),
    (10.5, 12.3, "Marlow Prentice spoke first.", [("marlow-prentice", MEN, None)]),
    (12.5, 14.3, "Petra Brandt wrote that piece.", [("petra-j-brandt", MEN, None)]),
    (14.5, 16.3, "I saw Theo Brandvolt and Wendell there, and Inez too.", []),
    (16.5, 18.3, "Halvard Ystad asked the first question.", [("attendee-905", MEN, None)]),
    (18.5, 20.3, "Dorian Calderwood, hi. Dorian Ames Calderwood, I mean.", [("attendee-906", MEN, None)]),
    (20.5, 22.3, "Pia Novak was there too, and Orla Pembrook.", []),
    (22.5, 24.3, f"we sat with {LUNCH.lower()} at lunch", [("attendee-123", MEN, None)]),
    (24.5, 26.3, "Myra.", [("mira", MEN, "Myra")]),
    (26.5, 28.3, "I talked with Theo Brandvold again.", []),
    (28.5, 30.3, "Then Tamsin Orrin Vale stood up.", [("orrin-vale", MEN, None)]),
    (30.5, 32.3, "I talked with Tamsin Orrin today.", [("attendee-912", MEN, None)]),
]


# (T5) Cards a line brings only without the attendees: its first name alone is one an attendee also has.
SHARED_FIRST = {"I think Mara has a talk later today.": [("mara-quillfeather", MEN, None)]}


def want(attendees: bool) -> list[tuple]:
    if attendees:
        return [c for *_, cards in TURNS for c in cards]
    return [c for _, _, text, cards in TURNS for c in cards + SHARED_FIRST.get(text, [])
            if not c[0].startswith("attendee-")]


def write_files(folder: Path) -> tuple[Path, Path, Path]:
    (folder / "photos").mkdir(parents=True)
    (folder / "photos" / "marlow.jpg").write_bytes(PHOTO)
    both, alone, ref = folder / "people.json", folder / "speakers.json", folder / "ref.json"
    both.write_text(json.dumps({"people": SPEAKERS + ATTENDEES}, ensure_ascii=False))
    alone.write_text(json.dumps({"people": SPEAKERS}, ensure_ascii=False))
    ref.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": x} for s, e, x, _ in TURNS]}))
    return both, alone, ref


def person_cards(cards: list[dict]) -> list[dict]:
    return [c for c in cards if c.get("kind") == "person"]


def got(cards: list[dict]) -> list[tuple]:
    return [((c.get("person") or {}).get("slug"), c.get("heard"), c.get("heard_as")) for c in person_cards(cards)]


def check_fields(cards: list[dict], label: str) -> None:
    for c in person_cards(cards):
        p = c["person"]
        if p["slug"].startswith("attendee-"):
            entry = next(a for a in ATTENDEES if a["slug"] == p["slug"])
            fields = (p["photo"], c["photo_url"], p["talks"], p["openers"], p["speaking"])
            if fields != (None, None, [], entry["openers"], None):
                fail(f"{label}: {p['slug']}'s card holds (photo, photo_url, talks, openers, speaking) {fields}")
            if (p["site_profile"] or {}).get("url") != entry["site_profile"]["url"] or p["lately"] != entry["lately"]:
                fail(f"{label}: {p['slug']}'s card lacks their profile or lately: {p}")
        if p["slug"] == "marlow-prentice" and (p["name"], p["photo"], c["photo_url"]) != (
                "Marlow Prentice", "photos/marlow.jpg", "/people/marlow-prentice/photo"):
            fail(f"{label}: the speaker Marlow Prentice's card is not his: {p['name']}, {p['photo']}, {c['photo_url']}")


def leg_listen(home: Path, both: Path, alone: Path, ref: Path) -> None:
    for people, label, attendees in ((both, "listen", True), (alone, "listen without attendees", False)):
        out = home / label.replace(" ", "-")
        args = ["listen", str(ref), "--out", str(out), "--realm", "personal", "--listener", "fake", "--speed", "20",
                "--people", str(people)]
        cp = familiar(args, check_env(home), timeout=300)
        if cp.returncode != 0:
            fail(f"`familiar {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
        cards = read_jsonl(out / "cards.jsonl")
        if got(cards) != want(attendees):
            fail(f"{label}: person cards {got(cards)}; expected {want(attendees)}")
        check_fields(cards, label)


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


def fetch(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def leg_serve(home: Path, both: Path) -> None:
    env = check_env(home, extra={"FAMILIAR_PEOPLE": str(both)})
    with server(env, "--stt", f"script:{home.parent / 'files' / 'ref.json'}", "--listener", "fake") as srv:
        p, at = asyncio.run(drive(srv["ws"], tone_pcm(TURNS[-1][1] + 1.0)))
        photos = {slug: fetch(f"{srv['url']}/people/{slug}/photo")
                  for slug in ("marlow-prentice", "attendee-901", "attendee-905", "attendee-906", "attendee-123")}
    wire = [m for m in p.seen if m.get("type") == "card" and m.get("kind") == "person"]
    if got(wire) != want(True):
        fail(f"serve: person cards on the producer's socket {got(wire)}; expected {want(True)}")
    check_fields(wire, "serve")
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
    if photos.pop("marlow-prentice") != (200, PHOTO):
        fail("serve: GET /people/marlow-prentice/photo is not the speaker's photo (an attendee shares the slug)")
    if any(status != 404 for status, _ in photos.values()):
        fail(f"serve: an attendee's photo route answered {[(s, st) for s, (st, _) in photos.items()]}; expected 404")


def first_request(home: Path, people: Path, ref: Path) -> dict:
    env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people), "FAMILIAR_EVENT": EVENT})
    cp = familiar(["request", "--realm", "personal", "--transcript", str(ref)], env, timeout=60)
    if cp.returncode != 0:
        fail(f"`familiar request` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
    return json.loads(cp.stdout)


def leg_frame(home: Path, both: Path, alone: Path, ref: Path) -> int:
    a, b = first_request(home, both, ref), first_request(home, alone, ref)
    if a != b:
        fail("frame: the first request with attendees differs from the one without them")
    content = a["messages"][0]["content"]
    text = content if isinstance(content, str) else "".join(x.get("text", "") for x in content)
    lines = text.split("The people Atin may meet here", 1)[-1].splitlines()[1:]
    roster = [ln for ln in lines[:next((k for k, ln in enumerate(lines) if not ln.startswith("- ")), len(lines))]]
    speakable = [p for p in SPEAKERS if p.get("speakable") is not False]
    if len(roster) != len(speakable) or "You are at the conference." not in text:
        fail(f"frame: expected the place and {len(speakable)} roster lines, got {roster}")
    return len(text)


def probes(p: dict) -> list[str]:
    swap = {x: y for pair in ("mn", "bp", "dt", "fv", "sz") for x, y in (pair, pair[::-1])}
    name = " ".join(str(p["name"]).split())
    first, last = name.split()[0], name.split()[-1]
    lines = [f"I talked with {name} yesterday.", f"i talked with {name.lower()} yesterday.", f"{name}'s talk ran long.",
             f"Have you met {first} yet?", f"I'm {first}.", f"I'm {name}.", f"Hi, this is {first} from the lab.",
             f"So I met {first} and then left.", f"{first}.", f"I saw {last} at lunch."]
    for j, w in enumerate(name.split()):
        k = next((k for k, c in enumerate(w) if c.lower() in swap), None)
        if len(w) >= 5 and k is not None:
            near = " ".join(name.split()[:j] + [w[:k] + swap[w[k].lower()] + w[k + 1:]] + name.split()[j + 1:])
            lines += [f"I saw {near} there.", f"I'm {near}."]
    for s in p.get("sounds_like") or []:
        if isinstance(s, str):
            lines += [f"Hi there, {s}.", f"{s}.", f"I met {s} today."]
    return lines


def leg_real(path: Path) -> str:
    from familiar import canon, stt
    from familiar import people as fp

    t0 = time.perf_counter()
    ppl = fp.load(path)
    load_ms = (time.perf_counter() - t0) * 1000
    everyone = ppl.people
    others = [p for p in everyone if not fp.is_attendee(p)]
    attendees = [p for p in everyone if fp.is_attendee(p)]
    with tempfile.TemporaryDirectory() as d:
        alone = Path(d) / "people.json"
        alone.write_text(json.dumps({"people": others}))
        before = fp.load(alone)
    slugs = {p["slug"] for p in ppl.people if fp.is_attendee(p)}

    def seen(people, text, cards=False):
        return [(p["slug"], h, a) for p, h, a in people.named_as(text, cards=cards)]

    def first_name(p) -> tuple:
        words = fp._name_words(fp._said_name(str(p.get("name", ""))))
        return tuple(t[2] for t in words[0]) if words else ()

    attendee_firsts: dict[tuple, set[str]] = {}
    for a in attendees:
        attendee_firsts.setdefault(first_name(a), set()).add(a["slug"])

    def shared(slug: str) -> bool:
        key = first_name(before.by_slug[slug])
        return bool(key and attendee_firsts.get(key, set()) - {slug})

    lines = [ln for p in others for ln in probes(p)]
    for a in attendees:
        said = fp._said_name(str(a["name"])).split()
        if said:
            lines += [ln for ln in probes({"name": " ".join(said)}) if " ".join(said).lower() not in ln.lower()]
    times, wrong, wrong_cards, held = [], [], [], 0
    for text in lines:
        t0 = time.perf_counter()
        now = seen(ppl, text)
        times.append((time.perf_counter() - t0) * 1000)
        if now != seen(before, text):
            wrong.append((text, now, seen(before, text)))
        carded_now, carded_before = seen(ppl, text, cards=True), seen(before, text, cards=True)
        left_out = [c for c in carded_before if c not in carded_now]
        held += bool(left_out)
        if carded_now != [c for c in carded_before if c in carded_now] or not all(shared(c[0]) for c in left_out):
            wrong_cards.append((text, carded_now, carded_before))
    if wrong:
        fail(f"real file: {len(wrong)} lines name others than without the attendees (line, now, before): {wrong[:3]}")
    if wrong_cards:
        fail(f"real file: {len(wrong_cards)} lines card others than without the attendees, beyond a first name an "
             f"attendee shares (line, now, before): {wrong_cards[:3]}")
    carded, other, one_word, no_one = [], [], [], []
    for a in attendees:
        said = " ".join(fp._said_name(str(a["name"])).split())
        hit = [s for s, _, _ in seen(ppl, f"I talked with {said} yesterday.", cards=True)] if said else []
        if len(said.split()) < 2:
            one_word.append(a["name"])
            if any(s in slugs for s in hit):
                fail(f"real file: the one-word attendee {a['name']!r} is carded")
        elif a["slug"] in hit:
            carded.append(a["name"])
        elif hit:
            other.append(f"{a['name']} ({', '.join(hit)})")
        else:
            no_one.append(a["name"])
    if canon.room(ppl, EVENT) != canon.room(before, EVENT):
        fail("real file: the roster changed with the attendees in the file")
    if stt.prompt_names(ppl, limit=100_000) != stt.prompt_names(before, limit=100_000):
        fail("real file: the Whisper names prompt changed with the attendees in the file")
    mean = statistics.mean(times) if times else 0.0
    if attendees and (load_ms / len(everyone) >= 0.3 or mean >= 0.5):
        fail(f"real file: load {load_ms:.1f} ms for {len(everyone)} people, {mean:.3f} ms a line")
    if not attendees:
        return f"the real file ({len(everyone)} people) has no attendees yet: its {len(lines)} lines unchanged"
    print(f"real file: someone else's name where an attendee's is: {other}; no one (shared or unspeakable): {no_one}")
    return (f"the real file's {len(attendees)} attendees: {len(carded)} carded by name, {len(other)} by someone else's "
            f"name there, {len(no_one)} by no one, {len(one_word)} of one word never; {len(lines)} other lines name as "
            f"without them, {held} of them card fewer (a first name an attendee shares, T5); {len(everyone)} people "
            f"load in {load_ms:.1f} ms, a line matches in {mean:.3f} ms on average")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=Path, default=FIXTURES / "people" / "people.json")
    args = ap.parse_args()
    started = time.monotonic()
    with temp_home("familiar-w12attendees-") as home:
        both, alone, ref = write_files(home / "files")
        leg_listen(home, both, alone, ref)
        (home / "serve").mkdir()
        leg_serve(home / "serve", both)
        size = leg_frame(home, both, alone, ref)
    real = leg_real(args.people.expanduser()) if args.people.expanduser().is_file() else "no real file"
    passed(f"W12 Attendees: of {len(SPEAKERS) + len(ATTENDEES)} people, {len(want(True))} person cards through listen "
           f"and the socket (each within {LINE_TO_CARD_S:.0f} s), attendees only by their exact names, everyone else "
           f"as without them; attendees' photos 404, the speaker's slug keeps his; the first request identical "
           f"({size} characters); {real}; {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
