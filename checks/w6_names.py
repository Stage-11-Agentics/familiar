"""W6 Names: the names the ear cannot spell (PROTOCOL.md, w6: `sounds_like`, the room in the listening frame).

On Nov 30 at about 9:55 PM Atin said the four people he most wants to meet; Whisper wrote "Hi there, Myra." /
"Myra. Renn." / "Bastien." / "NASA" and no card fired. This check drives the product with those four lines (their
times in his session, less 1500 s) and the real people file, read only (`--people`, default
`~/familiar-fixtures/people/people.json`, whose `sounds_like` lists come from his voice).

1. `familiar listen --listener fake` over the four lines: exactly four person cards, in order, `mentioned`, each with
   its `heard_as` (Mira "Myra", Wren Orr "Renn", Bastian "Bastien", Hugo Nasser "NASA"; Mira once, since a
   mention under 10 minutes after his card shows nothing). The same file with every `sounds_like` removed (a copy in a
   temporary folder) shows no person card: the entries do it. The lines as Whisper writes them with the names prompt
   on ("Hi there, Mira." / "Mira. Wren." / "Bastian." / "NASA") card the same four, `heard_as` only "NASA".
2. `familiar serve --stt script:<the four lines> --listener fake` with FAMILIAR_PEOPLE the real file: a producer
   streams audio; the same four cards reach the producer's socket, each within 1 s of its transcript line, equal to
   its cards.jsonl row. (d1, the Captain, Dec 5) One heard name makes one card in `serve`: a wanted name that the
   `sounds_like` of another person who can be carded also lists (a tie) brings one `notice` naming them all, with
   `heard_as` that name, within 1 s of its line, and no person card of any of them.
3. `familiar request` (the listener's first request) with FAMILIAR_PEOPLE and FAMILIAR_EVENT: the first user turn
   says where Atin is, holds one roster line per speakable person (with the spellings the ear wrote; (w12) no
   attendee's, (w14) no AI agent's), and says that a person's card is the server's; without them the frame is as
   before. With an API key,
   the tokens the room adds are counted (`count_tokens`, no spend) on FAMILIAR_MODEL (default claude-haiku-5-5).
4. With `--live` (spends, guarded by the ledger): `familiar listen --listener live` on the private canon over a short
   opener and the four lines, with and without the people file and event (`--repeat N` times each); prints what the
   listener said in each and
   the first request's tokens. Quality is read, not asserted; asserted: the run with people has the roster in its
   first request and cards the four people.

5. With `--ear` (Atlas: MLX): a `say` clip naming Bastian, Mira, Wren Orr and Hugo Nasser mid-sentence, through
   `familiar serve --stt whisper --listener off` and `familiar replay`, with FAMILIAR_STT_NAMES_PROMPT 1 and 0: with the
   names prompt the four are carded; what each run heard and carded is printed.

Usage: uv run --frozen python checks/w6_names.py [--people <file>] [--live [--repeat N]] [--ear]   (on Atlas)
"""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    FIXTURES,
    RATE,
    Client,
    check_env,
    fail,
    familiar,
    last_json,
    passed,
    read_jsonl,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    temp_home,
    tone_pcm,
)

EVENT = "the conference"
FOUR = [(9.66, 11.58, "Hi there, Myra."), (13.66, 17.26, "Myra. Renn."), (21.66, 22.14, "Bastien."),
        (25.82, 29.44, "NASA")]
WANT = [("mira", "Myra"), ("wren-orr", "Renn"), ("bastian", "Bastien"), ("hugo-nasser", "NASA")]
# The same audio with the names prompt on (measured Nov 30): only NASA stays wrong.
HEARD_ON = ("Hi there, Mira.", "Mira. Wren.", "Bastian.", "NASA")
FOUR_ON = [(s, e, x) for (s, e, _), x in zip(FOUR, HEARD_ON, strict=True)]
WANT_ON = [("mira", None), ("wren-orr", None), ("bastian", None), ("hugo-nasser", "NASA")]
OPENER = (0.5, 7.0, "Okay, the next session starts soon, so let me say the names of the people I most want to meet.")
LINE_TO_CARD_S = 1.0
TIES: dict[str, set[str]] = {}  # each person's `sounds_like` entries, from the file read (for ties)
CARDABLE: dict[str, set[str]] = {}  # (d1) the same, of those a name can card (no attendee or agent, none unspeakable)
FRAME_N = 1600  # 0.1 s of audio per frame


def write_ref(path: Path, turns: list[tuple[float, float, str]]) -> Path:
    path.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": x} for s, e, x in turns]}))
    return path


def person_cards(cards: list[dict]) -> list[dict]:
    return [c for c in cards if c.get("kind") == "person"]


def got(cards: list[dict]) -> list[tuple[str, str | None]]:
    return [((c.get("person") or {}).get("slug"), c.get("heard_as")) for c in person_cards(cards)]


def check_cards(cards: list[dict], label: str, want: list | None = None) -> None:
    """Exactly `want` (WANT) in order, `mentioned`; besides, only a tie (PROTOCOL.md, w6): a person whose own
    `sounds_like` lists the same words, carded beside the one wanted."""
    want, ties = want or WANT, TIES
    seen = got(cards)
    if [x for x in seen if x in want] != want:
        fail(f"{label}: person cards {seen}; expected {want}")
    extra = [(slug, heard) for slug, heard in seen if (slug, heard) not in want]
    if any(heard not in ties.get(slug, set()) for slug, heard in extra):
        fail(f"{label}: person cards {seen}: {extra} are neither wanted nor a tie")
    if extra:
        print(f"{label}: ties carded beside the wanted: {extra}")
    for c in person_cards(cards):
        if c.get("heard") != "mentioned":
            fail(f"{label}: card of {c['person']['slug']} heard {c.get('heard')!r}, expected mentioned")


def listen(env: dict, ref: Path, out: Path, *extra: str, live: bool = False) -> Path:
    args = ["listen", str(ref), "--out", str(out), "--realm", "personal", "--listener", "live" if live else "fake",
            "--speed", "20", *extra]
    cp = familiar(args, env, timeout=300)
    if cp.returncode != 0:
        fail(f"`familiar {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
    return out


def leg_listen(home: Path, people: Path, ref: Path) -> None:
    out = listen(check_env(home), ref, home / "listen", "--people", str(people))
    check_cards(read_jsonl(out / "cards.jsonl"), "listen")
    ref_on = write_ref(home / "four-on.json", FOUR_ON)
    out = listen(check_env(home), ref_on, home / "listen-on", "--people", str(people))
    check_cards(read_jsonl(out / "cards.jsonl"), "listen, as heard with the names prompt", WANT_ON)
    data = json.loads(people.read_text())
    for p in data["people"]:
        p.pop("sounds_like", None)
    bare = home / "bare" / "people.json"
    bare.parent.mkdir()
    bare.write_text(json.dumps(data))
    out = listen(check_env(home), ref, home / "listen-bare", "--people", str(bare))
    if person_cards(read_jsonl(out / "cards.jsonl")):
        fail(f"listen without sounds_like: person cards {got(read_jsonl(out / 'cards.jsonl'))}; expected none")


async def drive(ws: str, pcm: bytes) -> tuple[Client, list[float]]:
    """A producer streams `pcm` in 0.1 s frames and stays until the last line's card is due; returns it."""
    async with Client(ws) as p:
        task = p.follow()
        await p.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE,
                     mode="talk")
        await p.wait("started", 10)
        k, n = 0, len(pcm) // 2
        while k < n:
            m = min(FRAME_N, n - k)
            await p.audio(k, pcm[2 * k:2 * (k + m)])
            k += m
            await asyncio.sleep(0.01)
        await p.wait("ack", 15, samples=n)
        await p.wait("transcript", 5, text=FOUR[-1][2])
        await asyncio.sleep(LINE_TO_CARD_S + 0.5)
        task.cancel()
        return p, list(p.at)


def tied(slug: str, heard: str) -> list[str]:
    """(d1) The others whose own `sounds_like` lists `heard` and who can be carded (CARDABLE: no attendee or agent, none
    unspeakable): in `serve` the name is a tie, one notice naming everyone it fits, never a card."""
    return sorted(s for s, entries in CARDABLE.items() if s != slug and heard in entries)


def leg_serve(home: Path, people: Path, ref: Path) -> None:
    env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
    with server(env, "--stt", f"script:{ref}", "--listener", "fake") as srv:
        p, at = asyncio.run(drive(srv["ws"], tone_pcm(FOUR[-1][1] + 1.0)))
    wire = [m for m in p.seen if m.get("type") == "card" and m.get("kind") == "person"]
    ties = [(slug, heard) for slug, heard in WANT if tied(slug, heard)]
    check_cards(wire, "serve, the producer's socket", [w for w in WANT if w not in ties])
    carded_tie = [(slug, heard) for slug, heard in got(wire)
                  for s, h in ties if heard == h and slug in [s, *tied(s, h)]]
    if carded_tie:
        fail(f"serve: one heard name that several people fit made person cards {carded_tie}; expected one notice")
    notices = [m for m in p.seen if m.get("type") == "card" and m.get("kind") == "notice" and m.get("people")]
    for slug, heard in ties:
        named = sorted([slug, *tied(slug, heard)])
        found = [n for n in notices if n.get("heard_as") == heard
                 and sorted(str(x.get("slug")) for x in n["people"]) == named]
        if len(found) != 1:
            shown = [(n.get("heard_as"), n["people"]) for n in notices]
            fail(f"serve: for {heard!r} (a tie: {named}) notices {shown}; expected one naming them all")
    when = {id(m): t for m, t in zip(p.seen, at, strict=False)}
    lines = {m.get("text"): when[id(m)] for m in p.seen if m.get("type") == "transcript" and m.get("final")}
    for card in wire + notices:
        text = next(x for _, _, x in FOUR if card.get("heard_as") and card["heard_as"] in x)
        lag = when[id(card)] - lines.get(text, float("inf"))
        if not 0 <= lag <= LINE_TO_CARD_S:
            fail(f"serve: the card for {card.get('heard_as')!r} came {lag:.2f} s after its line {text!r}")
    sessions = session_dirs(home, "personal")
    if len(sessions) != 1:
        fail(f"serve: {len(sessions)} session folders, expected 1")
    rows = person_cards(read_jsonl(sessions[0] / "cards.jsonl"))
    if wire != rows:
        fail("serve: the person cards on the wire differ from their cards.jsonl rows")


def first_turn(env: dict, ref: Path) -> tuple[dict, str]:
    cp = familiar(["request", "--realm", "personal", "--transcript", str(ref)], env, timeout=60)
    if cp.returncode != 0:
        fail(f"`familiar request` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
    request = json.loads(cp.stdout)
    content = request["messages"][0]["content"]
    text = content if isinstance(content, str) else "".join(b.get("text", "") for b in content)
    return request, text


def count_tokens(request: dict) -> int | None:
    """The request's input tokens by the API's free counter, or None with no key."""
    from familiar import listener as fl
    try:
        key = fl.load_key()
    except RuntimeError:
        return None
    from hearth import client as hclient
    client = hclient.make_client(key)
    kw = {k: request[k] for k in ("system", "messages", "thinking", "tools", "tool_choice") if k in request}
    return client.messages.count_tokens(model=request["model"], **kw).input_tokens


def leg_frame(home: Path, people: Path, ref: Path) -> str:
    model = os.environ.get("FAMILIAR_MODEL") or "claude-haiku-5-5"
    base_env = check_env(home, real_canon=True, extra={"FAMILIAR_MODEL": model, "FAMILIAR_COMPOSE_SEARCH": "off"})
    base_env.pop("FAMILIAR_EVENT", None)
    room_env = {**base_env, "FAMILIAR_PEOPLE": str(people), "FAMILIAR_EVENT": EVENT}
    plain, plain_text = first_turn(base_env, ref)
    room, room_text = first_turn(room_env, ref)
    again, _ = first_turn(room_env, ref)
    if room["messages"] != again["messages"]:
        fail("frame: two first requests over one file differ (the cached prefix would not hold)")
    if "You are at" in plain_text or "Familiar's server shows" in plain_text:
        fail("frame: the room appears without FAMILIAR_PEOPLE and FAMILIAR_EVENT")
    from familiar.people import is_attendee, kept_apart
    data = json.loads(people.read_text())
    speakable = [p for p in data["people"] if p.get("speakable") is not False and not kept_apart(p)]
    must = [f"You are at {EVENT}.", "Familiar's server shows that person's card",
            "never write a card that says who someone is"]
    must += [f"\n- {' '.join(p['name'].split())}" for p in speakable]
    for p in speakable:
        must += [f'"{heard}"' for heard in p.get("sounds_like") or []]
    missing = [m for m in must if m not in room_text]
    if missing:
        fail(f"frame: the first user turn lacks {missing[:5]}")
    for p in data["people"]:
        if p.get("speakable") is False and f"\n- {p['name']}" in room_text:
            fail(f"frame: unspeakable {p['name']!r} is on the roster")
    roster = {ln[2:].split(" (speech-to-text")[0].split(":")[0] for ln in room_text.splitlines() if ln.startswith("- ")}
    others = {" ".join(p["name"].split()) for p in data["people"] if not kept_apart(p)}
    listed = [p["name"] for p in data["people"] if kept_apart(p) and " ".join(p["name"].split()) in roster - others]
    if listed:
        fail(f"frame: attendees (w12) or AI agents (w14) on the roster: {listed[:5]}")
    if room["system"] != plain["system"]:
        fail("frame: the system prompt changed; the room goes in the user turn only")
    a, b = count_tokens(plain), count_tokens(room)
    tokens = f"{b - a} tokens ({a} -> {b} on {model})" if a is not None and b is not None else "tokens not counted"
    attendees = sum(1 for p in data["people"] if is_attendee(p))
    agents = sum(1 for p in data["people"] if kept_apart(p)) - attendees
    print(f"frame: {len(speakable)} roster lines, {attendees} attendees and {agents} AI agents off it; the room adds "
          f"{len(room_text) - len(plain_text)} characters, {tokens}")
    return tokens


def leg_live(home: Path, people: Path, n: int) -> None:
    spend_guard()
    ref = write_ref(home / "live-ref.json", [OPENER, *FOUR])
    model = os.environ.get("FAMILIAR_MODEL") or "claude-haiku-5-5"
    base = check_env(home, real_canon=True, extra={"FAMILIAR_MODEL": model, "FAMILIAR_EFFORT": "medium"})
    base.pop("FAMILIAR_EVENT", None)
    runs = {"without": (base, ()), "with": ({**base, "FAMILIAR_EVENT": EVENT}, ("--people", str(people)))}
    for k, (name, (env, extra)) in ((k, r) for k in range(n) for r in runs.items()):
        out = home / f"live-{name}-{k}"
        try:
            listen(env, ref, out, *extra, live=True)
        finally:
            usd = spend_record(f"w6_names live {name}", out) if (out / "requests.jsonl").exists() else 0.0
        rows = read_jsonl(out / "requests.jsonl")
        cards = read_jsonl(out / "cards.jsonl")
        said = [f"{c.get('kind')}: {c.get('text')}" for c in cards if c.get("kind") != "person"]
        said += [f"say: {p.get('text')}" for p in read_jsonl(out / "proposals.jsonl")]
        first = rows[0] if rows else {}
        print(f"live {name} people: {len(rows)} model calls, ${usd:.4f}; first call input "
              f"{first.get('input_tokens')} + cache write {first.get('cache_creation_input_tokens')} + cache read "
              f"{first.get('cache_read_input_tokens')}; person cards {got(cards)}; the listener: {said or 'nothing'}")
        if name == "with":
            check_cards(cards, "live with people")
            if not rows:
                fail("live with people: no model request")


EAR_TEXT = ("Okay, a quick plan for today. Have you met Bastian yet? I think Mira is around here somewhere. I would "
            "love to talk with Wren Orr after lunch, and Hugo Nasser had a great point about that.")
EAR_WANT = {"bastian", "mira", "wren-orr", "hugo-nasser"}


def leg_ear(home: Path, people: Path) -> str:
    clip = home / "ear.aiff"
    subprocess.run(["say", "-v", "Samantha", "-o", str(clip), EAR_TEXT], check=True, timeout=60)
    carded: dict[str, set[str]] = {}
    for prompt in ("0", "1"):
        h = home / f"ear-{prompt}"
        h.mkdir()
        env = check_env(h, extra={"FAMILIAR_PEOPLE": str(people), "FAMILIAR_STT_NAMES_PROMPT": prompt})
        with server(env, "--stt", "whisper", "--listener", "off") as srv:
            cp = familiar(["replay", str(clip), "--speed", "2", "--realm", "personal", "--canon", "private",
                           "--input", "file", "--server", srv["ws"]], env, timeout=300)
            if cp.returncode != 0:
                fail(f"ear: replay exited {cp.returncode}: {(cp.stderr or cp.stdout)[-400:]}")
        session = Path(last_json(cp.stdout)["session_dir"])
        heard = " ".join(m["text"] for m in read_jsonl(session / "transcript.jsonl") if m.get("final"))
        cards = person_cards(read_jsonl(session / "cards.jsonl"))
        carded[prompt] = {(c.get("person") or {}).get("slug") for c in cards}
        print(f"ear, names prompt {'on' if prompt == '1' else 'off'}: heard {heard!r}; carded {got(cards)}")
    if not EAR_WANT <= carded["1"]:
        fail(f"ear: with the names prompt, carded {sorted(carded['1'])}; expected {sorted(EAR_WANT)}")
    on, off = len(carded["1"] & EAR_WANT), len(carded["0"] & EAR_WANT)
    return f"the ear with the names prompt cards {on} of 4 ({off} without)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=Path, default=FIXTURES / "people" / "people.json")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--repeat", type=int, default=1, help="live runs of each kind (default 1)")
    ap.add_argument("--ear", action="store_true", help="the names prompt through serve's Whisper (Atlas)")
    args = ap.parse_args()
    people = args.people.expanduser()
    if not people.is_file():
        fail(f"no people file at {people}")
    data = json.loads(people.read_text())
    have = {p.get("slug"): p.get("sounds_like") for p in data.get("people", [])}
    lacking = [(slug, heard) for slug, heard in WANT if heard not in (have.get(slug) or [])]
    TIES.update({str(slug): set(v) for slug, v in have.items() if isinstance(v, list)})
    from familiar import people as fpeople
    CARDABLE.update({str(p.get("slug")): set(p["sounds_like"]) for p in data.get("people", [])
                     if isinstance(p.get("sounds_like"), list) and not fpeople.kept_apart(p)
                     and p.get("speakable") is not False})
    if lacking:
        fail(f"the people file lacks the entries the ear wrote: {lacking}")
    started = time.monotonic()
    with temp_home("familiar-w6names-") as home:
        ref = write_ref(home / "four.json", FOUR)
        leg_listen(home, people, ref)
        serve_home = home / "serve"
        serve_home.mkdir()
        leg_serve(serve_home, people, ref)
        tokens = leg_frame(home, people, ref)
        if args.live:
            leg_live(home, people, max(1, args.repeat))
        ear = leg_ear(home, people) if args.ear else ""
    passed(f"W6 Names: his four lines card Mira, Wren Orr, Bastian and Hugo Nasser with heard_as, through listen "
           f"and over the socket (within {LINE_TO_CARD_S:.0f} s of each line; (d1) a tie there one notice naming "
           f"everyone it fits), from {people.name} read only; none "
           f"without sounds_like; the frame holds the event and roster ({tokens})"
           f"{', live run read' if args.live else ''}{'; ' + ear if ear else ''}; {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
