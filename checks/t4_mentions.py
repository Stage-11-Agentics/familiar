"""T4 A name mentioned, a person shown (PROTOCOL.md, w4; supersedes T3): a final line that names someone in the people
file, in an introduction or not, brings that person's card within a second and with no model request; `heard` says
`introduced` or `mentioned`; an introduced card shows once per person per session, a mentioned one only when no card of
that person came in the last 10 minutes; a server restart keeps both; `photo_url` and `GET /people/<slug>/photo`.

Synthetic people only (none real), in the conference game's data.js form and as JSON, with 1x1 PNG, JPEG and WEBP
photos written here: two share a first name (Juno); one `"speakable": false` shares a first name (Odalys) with a
speakable one, another (Corvin Ashby) shares nothing; one has `shown_as`; a one-word name and a one-word lower-case
pseudonym; a three-word name; `Dean` and `Christian` as first names; one person whose first photo's file is missing,
one with no photo, one whose photo `src` is `../outside.png` (that file exists, outside the people file's folder).

1. `familiar listen --listener fake` over one reference transcript, in talk (`--people data.js`) and in casual
   (FAMILIAR_PEOPLE naming the JSON), each beside the same run without people. Its 10 minutes are on listen's simulated
   clock, the turns' end times. Must card `mentioned`: a full name mid-sentence; a full name in lower case; a three-word
   name by its first and last words; a one-word name; a one-word lower-case pseudonym; a possessive full name; a
   possessive first name; a unique capitalised first name mid-sentence before a lower-case word, and before `I`; a full
   name whose first name two people share; a shown_as person by name. Must show nothing: a first name two people share,
   also when the other is unspeakable; a lower-case first name; a first name opening its line, or its sentence; after
   `a`, `an`, `the`; before a capitalised surname not in the file; `Dean` or `Christian` alone; a surname alone; an
   unspeakable person by full name and in an introduction. Introductions card `introduced`, also right after a
   `mentioned` card of that person, and by a three-word name's first and last words (`meet Dean Pike`); a repeat mention
   or repeat introduction under 10 minutes after the person's last card shows nothing; over 10 minutes after it, a
   mention shows again, also when a suppressed mention came in between, and a repeat introduction counts as a mention
   (`heard` `mentioned`). Asserted: exactly the due person cards, in order, with the
   due `heard`, each within 1 s of its line (emitted_at); each with the people file's fields (`photo`: the first
   photo's src or null; *(w6)* `speaking` as written or null, and `talks`: Mara's two (one printed `11:40 AM–12:10
   PM`, one a keynote out of order) and Rafe's one as Pacific instants in order of start, everyone else's empty),
   `person.name` and the text showing `shown_as` and never the name when there is one,
   `photo_url` `/people/<slug>/photo` exactly when the first photo's file exists in the folder, else null; text under
   40 words; request rows and the listener's own cards as in the run without people.
2. `familiar serve --stt script:<ref> --listener fake`, with and without FAMILIAR_PEOPLE side by side: a producer driven
   from here at 8x real time and a watching viewer; talk, then casual from a `mode` switch; then the server is killed
   (SIGKILL) and started again on the same FAMILIAR_HOME, the producer `resume`s and a new viewer watches. At each
   socket, before and after the restart, each line brings exactly its due person cards (wire order), each within 1 s
   of its line, equal to its cards.jsonl row, with the fields above. After the restart a mention under 10 minutes
   after the person's last card and a repeat introduction show nothing, while an introduction (`meet Dean Pike`) of a
   person only mentioned before and a mention of a new person card. Request rows (and the listener's own cards) match
   the run without people; without people there is no person card.
3. `GET /people/<slug>/photo` on that server returns the first photo's exact bytes with Content-Type image/png,
   image/jpeg or image/webp from its extension (png, jpg, jpeg, webp); an unknown slug, a person with no photo, a first
   photo whose file is missing and a `src` leaving the people file's folder each return 404.
"""
import asyncio
import base64
import contextlib
import json
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from familiar.protocol import CARD_KINDS  # noqa: E402 - beside lib, after the path
from lib import (
    RATE,
    Client,
    check_env,
    fail,
    familiar,
    parse_local,
    passed,
    read_jsonl,
    server,
    session_dirs,
    temp_home,
    tone_pcm,
)

MEN, INTRO = "mentioned", "introduced"
LINE_TO_CARD_S = 1.0
LISTEN_SPEED = 100                 # listen's simulated clock: about 8 wall seconds for its 13 minutes
SPEED = 8.0                        # the live producer streams at this many times real time
SLOT, SPEAK, T0 = 2.5, 2.0, 0.5     # script turns: one every SLOT s from T0, each SPEAK s long
FRAME_N = RATE // 10
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}


# --- photos and people ------------------------------------------------------------------------------------------

def png(rgb: tuple[int, int, int]) -> bytes:
    """A valid 1x1 PNG of one colour."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + bytes(rgb))) + chunk(b"IEND", b""))


JPEG_1PX = base64.b64decode("/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP////////////////////////////////////////////////////"
                            "//////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgB"
                            "AQABPxA=")
WEBP_1PX = base64.b64decode("UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==")


def jpeg(tag: str) -> bytes:
    """A 1x1 JPEG with a comment segment naming `tag`, so no two photos share their bytes."""
    note = tag.encode()
    return JPEG_1PX[:2] + b"\xff\xfe" + struct.pack(">H", len(note) + 2) + note + JPEG_1PX[2:]


PHOTOS = {   # every photo file written into the people file's folder, by src
    "photos/mara-quillfeather.png": png((200, 40, 40)),
    "photos/juno-okafor.jpg": jpeg("juno-okafor"),
    "photos/juno-brightwater.jpeg": jpeg("juno-brightwater"),
    "photos/rafe-lindqvist.webp": WEBP_1PX,
    "photos/tobias-renwick-2.png": png((40, 200, 40)),         # his second photo; the first's file is missing
    "photos/odile-farrow.png": png((40, 40, 200)),
    "photos/priya-vance.jpg": jpeg("priya-vance"),
    "photos/osric-amani.png": png((200, 200, 40)),
    "photos/dean-halvorsen-pike.jpg": jpeg("dean-halvorsen-pike"),
    "photos/christian-ostrowe.png": png((200, 40, 200)),
    "photos/zephyrine.png": png((40, 200, 200)),
    "photos/mossgrave.png": png((90, 90, 90)),
    "photos/will-ashgrove.jpg": jpeg("will-ashgrove"),
    "photos/odalys-fenwick.png": png((120, 60, 30)),
    "photos/odalys-wren.png": png((30, 60, 120)),
    "photos/corvin-ashby.png": png((60, 120, 30)),
    "photos/bramwell-teague.jpg": jpeg("bramwell-teague"),
}
OUTSIDE = png((1, 2, 3))   # written at ../outside.png: it exists, but outside the people file's folder
# (w6) What a speaker's card carries: `speaking` as written, and each talk as two instants in Pacific time, by start;
# (w7) with its `url`, since the file gives one (and no `description`, since it gives none).
TALKS = {
    "mara-quillfeather": [
        {"starts_at": "2026-12-04T16:40:00-08:00", "ends_at": "2026-12-04T17:40:00-08:00",
         "stage": "Main hall (keynote)", "title": "", "url": "https://example.org/s/2"},
        {"starts_at": "2026-12-05T11:40:00-08:00", "ends_at": "2026-12-05T12:10:00-08:00", "stage": "Stage 2",
         "title": "Shared memory", "url": "https://example.org/s/1"}],
    "rafe-lindqvist": [{"starts_at": "2026-12-06T14:40:00-08:00", "ends_at": "2026-12-06T15:10:00-08:00",
                        "stage": "Stage 1", "title": "", "url": "https://example.org/s/3"}],
}
NO_PHOTO = {"ines-okonkwo": "a person with no photo", "tobias-renwick": "a first photo whose file is missing",
            "sorrel-danforth": "a src that leaves the people file's folder"}


def person(slug: str, name: str, one_line: str, look_for: str, photos: list[str], openers: list[str] | None = None,
           **extra) -> dict:
    return {"slug": slug, "name": name, "track": "Commons", "listed_as": "Synthetic attendee",
            "identity": "confirmed", "one_line": one_line, "handles": "", "look_for": look_for,
            "openers": openers or [f"What brought you to the conference, {name.split()[0]}?",
                                   "Which talk changed your mind this week?"],
            "photos": [{"src": src, "kind": "photo", "what": "synthetic", "when": "unknown",
                        "confidence": "confirmed", "host": "example.org"} for src in photos], **extra}


PEOPLE = [
    person("mara-quillfeather", "Mara Quillfeather", "Runs a lab on shared memory for agent teams.",
           "Tall, short silver hair, green scarf.", ["photos/mara-quillfeather.png"],
           speaking="Sat Dec 5, 11:40 AM–12:10 PM, Stage 2: Shared memory",
           talks=[{"date": "2026-12-05", "start": "11:40", "day": "Sat Dec 5", "time": "11:40 AM–12:10 PM",
                   "stage": "Stage 2", "kind": "talk", "title": "Shared memory", "url": "https://example.org/s/1"},
                  {"date": "2026-12-04", "start": "16:40", "day": "Fri Dec 4", "time": "4:40–5:40 PM",
                   "stage": "Main hall (keynote)", "kind": "keynote", "title": "", "url": "https://example.org/s/2"}]),
    person("juno-okafor", "Juno Okafor", "Designs consent flows for recorded rooms.", "Round glasses, denim.",
           ["photos/juno-okafor.jpg"]),
    person("juno-brightwater", "Juno Brightwater", "Studies how small groups decide together.",
           "Red curls, a field notebook.", ["photos/juno-brightwater.jpeg"]),
    person("rafe-lindqvist", "Rafe Lindqvist", "Writes about swarm memory.", "Beard, grey hoodie.",
           ["photos/rafe-lindqvist.webp"], speaking="Sun Dec 6, 2:40–3:10 PM, Stage 1",
           talks=[{"date": "2026-12-06", "start": "14:40", "day": "Sun Dec 6", "time": "2:40–3:10 PM",
                   "stage": "Stage 1", "kind": "talk", "title": "", "url": "https://example.org/s/3"}]),
    person("tobias-renwick", "Tobias Renwick", "Builds wearable interfaces.", "Shaved head, orange sneakers.",
           ["photos/tobias-renwick-1.jpg", "photos/tobias-renwick-2.png"]),
    person("ines-okonkwo", "Ines Okonkwo", "Ethnographer of online communities.", "Braids, yellow jacket.", []),
    person("odile-farrow", "Odile Farrow", "Composer of generative scores.", "Black coat, silver rings.",
           ["photos/odile-farrow.png"]),
    person("priya-vance", "Priya Vance", "Maps how cities share data.", "Tall, cropped hair, blue blazer.",
           ["photos/priya-vance.jpg"]),
    person("osric-amani", "Osric Amani", "Trains models on bird song.", "Wide hat, binoculars.",
           ["photos/osric-amani.png"]),
    person("dean-halvorsen-pike", "Dean Halvorsen Pike", "Teaches negotiation to software agents.", "Bow tie, cane.",
           ["photos/dean-halvorsen-pike.jpg"]),
    person("christian-ostrowe", "Christian Ostrowe", "Restores old synthesizers.", "Leather apron.",
           ["photos/christian-ostrowe.png"]),
    person("zephyrine", "Zephyrine", "Writes long threads on machine dreams.", "Purple coat.",
           ["photos/zephyrine.png"]),
    person("mossgrave", "mossgrave", "Pseudonymous essayist on agent memory.", "Unknown; ask around.",
           ["photos/mossgrave.png"], kind="other", speakable=True),
    person("will-ashgrove", "Will Ashgrove", "Builds tide gauges from scrap.", "Rain jacket, toolbelt.",
           ["photos/will-ashgrove.jpg"]),
    person("odalys-fenwick", "Odalys Fenwick", "Runs citizen assemblies on water.", "Linen shirt, sandals.",
           ["photos/odalys-fenwick.png"]),
    person("odalys-wren", "Odalys Wren", "Asked not to be pointed out.", "Grey cardigan.",
           ["photos/odalys-wren.png"], kind="other", speakable=False),
    person("corvin-ashby", "Corvin Ashby", "Asked not to be pointed out.", "Navy suit.",
           ["photos/corvin-ashby.png"], kind="other", speakable=False),
    person("bramwell-teague", "Bramwell Teague", "Keeps a field station on the salt marsh.", "Waders, a red cap.",
           ["photos/bramwell-teague.jpg"], openers=["What is the marsh telling you this year?",
                                                    "Which talk changed your mind this week?"],
           kind="other", speakable=True, shown_as="B. Teague"),
    person("sorrel-danforth", "Sorrel Danforth", "Curates the hallway track.", "Green boots.", ["../outside.png"]),
]
BY_SLUG = {p["slug"]: p for p in PEOPLE}


def first_photo(p: dict) -> tuple[str | None, bytes | None]:
    """The first photo's src, and its bytes when its file exists inside the people file's folder."""
    src = p["photos"][0]["src"] if p["photos"] else None
    return src, PHOTOS.get(src) if src else None


def write_people(home: Path) -> tuple[Path, Path]:
    folder = home / "people"
    for src, data in PHOTOS.items():
        (folder / src).parent.mkdir(parents=True, exist_ok=True)
        (folder / src).write_bytes(data)
    (home / "outside.png").write_bytes(OUTSIDE)
    js = folder / "data.js"
    body = json.dumps({"built": "2026-11-24 09:00 AM PST", "tracks": ["Commons"], "people": PEOPLE}, indent=1)
    js.write_text(f"// Synthetic people for Familiar's checks; none of them is real.\nwindow.PEOPLE = {body};\n")
    plain = folder / "people.json"
    plain.write_text(json.dumps({"people": PEOPLE}, indent=1))
    return js, plain


# --- the transcript -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Turn:
    text: str
    slug: str | None = None                  # the person whose card the line brings, if any
    heard: str | None = None
    after: tuple[str, float] | None = None   # listen only: (an earlier turn's text, seconds from its end to this end)

    @property
    def due(self) -> list[tuple[str, str]]:
        return [(self.slug, self.heard)] if self.slug else []


SWITCH_AFTER = "Oh, meet Priya Vance, everyone."
BEFORE = [   # the live session before its server restarts: talk until SWITCH_AFTER, then casual
    Turn("Osric will be late, she said."),                      # a first name opening its line
    Turn("That works for me. Priya can bring the maps."),         # a first name opening its sentence
    Turn("We could use a Tobias on every team."),                 # after `a`
    Turn("Honestly we need an Ines for this."),                   # after `an`
    Turn("Everyone says she is the Mara of the group."),          # after `the`
    Turn("I chatted with Juno about consent."),                   # a first name two people share
    Turn("I think Odalys would like this."),                      # shared with an unspeakable person
    Turn("we should ask odile about the score."),                 # a first name in lower case
    Turn("I met Mara Stone at the bar last night."),              # before a capitalised surname not in the file
    Turn("You should talk to Dean about it."),                    # an ordinary capitalised word
    Turn("Ask Christian whether the demo works."),                # another
    Turn("I loved what Lindqvist wrote about swarms."),           # a surname alone
    Turn("Will you come to the dinner?"),                         # PROTOCOL's own example
    Turn("Yesterday I had coffee with Priya Vance downtown.", "priya-vance", MEN),        # full name mid-sentence
    Turn("we had lunch with odile farrow after the keynote.", "odile-farrow", MEN),       # full name, lower case
    Turn("I finally spoke to Dean Pike after the panel.", "dean-halvorsen-pike", MEN),    # first and last words
    Turn("I quoted Zephyrine in my talk.", "zephyrine", MEN),                              # a one-word name
    Turn("I keep rereading mossgrave on agent memory.", "mossgrave", MEN),                 # a lower-case pseudonym
    Turn("I read Rafe Lindqvist's paper on swarm memory.", "rafe-lindqvist", MEN),         # possessive full name
    Turn("Have you seen Osric's recordings of the marsh?", "osric-amani", MEN),        # possessive first name
    Turn("I think Ines would love this room.", "ines-okonkwo", MEN),                       # first name, lower-case next
    Turn("Honestly, without Tobias I would be lost.", "tobias-renwick", MEN),              # first name, then `I`
    Turn("We owe Odalys Fenwick a reply.", "odalys-fenwick", MEN),                         # shared first, full name
    Turn("I met Bramwell Teague at lunch.", "bramwell-teague", MEN),                       # shown_as
    Turn("Hi, I'm Corvin Ashby."),                                # unspeakable, introduced
    Turn("I worked with Corvin Ashby last year."),                # unspeakable, by full name
    Turn(SWITCH_AFTER, "priya-vance", INTRO),                         # introduced right after a mentioned card
    Turn("Did you see Priya Vance's maps?"),                      # a repeat mention under 10 minutes
    Turn("Thanks to Juno Okafor for the slides.", "juno-okafor", MEN),
    Turn("Hi, I'm Mara Quillfeather.", "mara-quillfeather", INTRO),
    Turn("I hear Mara Quillfeather runs the lab."),               # a mention under 10 minutes after her card
    Turn("This is Mara Quillfeather again."),                     # a repeat introduction under 10 minutes
    Turn("And this is Juno Brightwater.", "juno-brightwater", INTRO),
    Turn("Tobias, meet Odile.", "odile-farrow", INTRO),               # introduced after a mentioned card
]
AFTER = [    # the live session after its server restarts (under 10 minutes after every card above)
    Turn("Tell Odile Farrow the room is ready."),                 # a mention under 10 minutes after her last card
    Turn("Did Zephyrine send the slides?"),                       # a mention under 10 minutes after a mentioned card
    Turn("And this is Juno Brightwater again."),                  # a repeat introduction under 10 minutes
    Turn("Oh, and meet Dean Pike.", "dean-halvorsen-pike", INTRO),     # first and last words; only mentioned before
    Turn("I just saw Will Ashgrove outside.", "will-ashgrove", MEN),          # a new person
]
RAFE = "I read Rafe Lindqvist's paper on swarm memory."
LATER = [    # `familiar listen` only: its simulated clock passes 10 minutes
    Turn("Remind me to email Rafe Lindqvist.", after=(RAFE, 300)),                            # under 10 minutes
    Turn("Look, Rafe Lindqvist just walked in.", "rafe-lindqvist", MEN, after=(RAFE, 640)),   # over, past a suppressed
    Turn("Hello again, I'm Mara Quillfeather.", "mara-quillfeather", MEN,                     # a repeat introduction
         after=("Hi, I'm Mara Quillfeather.", 660)),                                          # over 10 minutes
    Turn("Can someone find Priya Vance's slides?", "priya-vance", MEN, after=(SWITCH_AFTER, 680)),  # over, after intro
]


def layout(turns: list[Turn]) -> list[tuple[float, float, Turn]]:
    """(start, end, turn) by end: a turn every SLOT s, then each `after` turn its seconds past its anchor's end."""
    timed, ends, t = [], {}, T0
    for turn in turns:
        if turn.after is None:
            timed.append((t, t + SPEAK, turn))
            ends[turn.text] = t + SPEAK
            t += SLOT
    for turn in turns:
        if turn.after is not None:
            end = ends[turn.after[0]] + turn.after[1]
            timed.append((end - SPEAK, end, turn))
    timed.sort(key=lambda x: x[1])
    if len({x.text for _, _, x in timed}) != len(timed):
        fail("harness: two turns share a text")
    for (_, e, a), (s, _, b) in zip(timed, timed[1:], strict=False):
        if s < e + SLOT - SPEAK - 1e-9:
            fail(f"harness: turns {a.text!r} and {b.text!r} overlap")
    return timed


LISTEN_TIMED = layout(BEFORE + AFTER + LATER)
SERVE_TIMED = layout(BEFORE + AFTER)
SERVE_END = {x.text: e for _, e, x in SERVE_TIMED}


def write_ref(path: Path, timed: list[tuple[float, float, Turn]]) -> Path:
    path.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": x.text} for s, e, x in timed]}))
    return path


def cut(text: str) -> int:
    """The stream sample that brings session time just past this turn's end (and short of the next turn's)."""
    return round((SERVE_END[text] + 0.3) * RATE)


# --- shared assertions ----------------------------------------------------------------------------------------------

def person_cards(cards: list[dict]) -> list[dict]:
    return [c for c in cards if c.get("kind") == "person"]


def key(c: dict) -> tuple[str, str]:
    return (c.get("person") or {}).get("slug"), c.get("heard", "no heard")


def show(keys: list[tuple[str, str]]) -> str:
    return ", ".join(f"{s} ({h})" for s, h in keys) or "nothing"


def epoch(ts: str) -> float:
    return parse_local(ts, "time").timestamp()


def payload(c: dict, label: str) -> None:
    """A person card carries its person's fields from the people file, as PROTOCOL.md names them."""
    slug = (c.get("person") or {}).get("slug")
    p = BY_SLUG.get(slug)
    if p is None:
        fail(f"{label}: person card {c.get('id')} names no one in the people file: {c}")
    src, data = first_photo(p)
    shown = p.get("shown_as") or p["name"]
    want = {"slug": slug, "name": shown, "one_line": p["one_line"], "look_for": p["look_for"],
            "openers": p["openers"], "photo": src, "speaking": p.get("speaking"), "talks": TALKS.get(slug, [])}
    have = {k: c["person"].get(k, "<missing>") for k in want}
    if have != want:
        fail(f"{label}: the card of {slug} carries {have}, expected {want}")
    url = f"/people/{slug}/photo" if data is not None else None
    if c.get("photo_url", "<missing>") != url:
        fail(f"{label}: the card of {slug} carries photo_url {c.get('photo_url', '<missing>')!r}, expected {url!r} "
             f"({NO_PHOTO.get(slug, 'its first photo exists')})")
    text = str(c.get("text") or "").strip()
    if not text or len(text.split()) >= 40 or not c.get("id"):
        fail(f"{label}: person card {c.get('id')} has no id, or text empty or not under 40 words: {text!r}")
    if p.get("shown_as") and (shown not in text or p["name"].split()[0] in text):
        fail(f"{label}: the card of {slug} reads {text!r}; with shown_as it shows {shown!r}, never {p['name']!r}")


def unchanged(d: Path, base: Path, label: str) -> None:
    """Person cards make no request of their own and leave the listener's cards as they were (only the kinds a listener
    makes: the server's own, a person card or (w14) the Threshold built from the people file's talks, are not its)."""
    rows, base_rows = read_jsonl(d / "requests.jsonl"), read_jsonl(base / "requests.jsonl")
    if [bool(r.get("card_id")) for r in rows] != [bool(r.get("card_id")) for r in base_rows]:
        fail(f"{label}: {len(rows)} request rows (cards {[r.get('card_id') for r in rows]}) differ from the run "
             f"without people ({len(base_rows)} rows)")
    ids = {c.get("id") for c in person_cards(read_jsonl(d / "cards.jsonl"))}
    if any(r.get("card_id") in ids for r in rows):
        fail(f"{label}: a request row claims a person card")
    def listeners(cards: list[dict]) -> list:
        return [c.get("text") for c in cards if c.get("kind") in CARD_KINDS]
    if listeners(read_jsonl(d / "cards.jsonl")) != listeners(read_jsonl(base / "cards.jsonl")):
        fail(f"{label}: the listener's own cards differ from the run without people")


# --- 1. familiar listen ---------------------------------------------------------------------------------------------

def listen(env: dict, ref: Path, out: Path, *extra: str) -> Path:
    cp = familiar(["listen", str(ref), "--out", str(out), "--realm", "personal", "--listener", "fake",
                   "--speed", str(LISTEN_SPEED), *extra], env, timeout=120)
    if cp.returncode != 0:
        fail(f"`familiar listen ... {' '.join(extra)}` exited {cp.returncode}: "
             f"{(cp.stderr or cp.stdout).strip()[-300:]}")
    return out


def by_time(lines: list[dict], cards: list[dict]) -> list[list[dict]]:
    """Each card under the last line emitted at or before it (for naming the line a wrong card came from)."""
    times = [epoch(m["emitted_at"]) for m in lines]
    out: list[list[dict]] = [[] for _ in lines]
    for c in cards:
        t = epoch(c["emitted_at"])
        out[max((i for i, x in enumerate(times) if x <= t), default=0)].append(c)
    return out


def check_listen(d: Path, base: Path, label: str) -> int:
    lines = [m for m in read_jsonl(d / "transcript.jsonl") if m.get("final")]
    if [m.get("text") for m in lines] != [x.text for _, _, x in LISTEN_TIMED]:
        fail(f"{label}: transcript.jsonl holds {len(lines)} final lines, not the reference's {len(LISTEN_TIMED)} "
             f"turns in order")
    cards = person_cards(read_jsonl(d / "cards.jsonl"))
    due = [(i, k) for i, (_, _, x) in enumerate(LISTEN_TIMED) for k in x.due]
    if [key(c) for c in cards] != [k for _, k in due]:
        for (_, end, x), got in zip(LISTEN_TIMED, by_time(lines, cards), strict=True):
            if [key(c) for c in got] != x.due:
                fail(f"{label}: the line {x.text!r} (ending at {end:g} s) brought {show([key(c) for c in got])}; "
                     f"due {show(x.due)}")
        fail(f"{label}: person cards {show([key(c) for c in cards])}; due {show([k for _, k in due])}")
    for c, (i, _) in zip(cards, due, strict=True):
        payload(c, label)
        delay = epoch(c["emitted_at"]) - epoch(lines[i]["emitted_at"])
        if not -0.01 <= delay <= LINE_TO_CARD_S:
            fail(f"{label}: the card of {key(c)[0]} came {delay:+.3f} s after its line (at most {LINE_TO_CARD_S} s)")
    unchanged(d, base, label)
    return len(cards)


# --- 2. familiar serve, across a restart ------------------------------------------------------------------------------

@dataclass
class Leg:
    """One server's part of the session: its producer and viewer as driven, where the viewer's live messages begin
    (after the history a late viewer is sent), the turns it covers, and the cards.jsonl rows before it."""
    p: Client
    v: Client
    v_from: int
    turns: list[Turn]
    disk_from: int


@dataclass
class Side:
    label: str
    env: dict
    args: tuple[str, ...]
    stack: contextlib.ExitStack
    people: bool
    srv: dict = field(default_factory=dict)
    sid: str = ""
    d: Path = Path()
    legs: list[Leg] = field(default_factory=list)


async def until(t: float) -> None:
    await asyncio.sleep(max(0.0, t - time.monotonic()))


async def boot(side: Side) -> None:
    side.srv = await asyncio.to_thread(side.stack.enter_context, server(side.env, *side.args))


async def stream(p: Client, pcm: bytes, first: int, last: int) -> int:
    """Frames of 0.1 s from sample `first` to `last`, at SPEED times real time; returns once all of it is acked."""
    t0, k = time.monotonic(), first
    while k < last:
        n = min(FRAME_N, last - k)
        await until(t0 + (k + n - first) / RATE / SPEED)
        await p.audio(k, pcm[2 * k:2 * (k + n)])
        k += n
    await p.wait("ack", 15, samples=last)
    return last


async def drive(side: Side, pcm: bytes) -> None:
    await boot(side)
    async with Client(side.srv["ws"]) as p, Client(side.srv["ws"]) as v:
        tasks = [p.follow()]
        await p.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000,
                     mode="talk")
        side.sid = (await p.wait("started", 10))["session_id"]
        found = [x for x in session_dirs(Path(side.env["FAMILIAR_HOME"]), "personal") if x.name == side.sid]
        if not found:
            fail(f"{side.label}: no session folder for {side.sid}")
        side.d = found[0]
        await v.send(type="watch", session_id=side.sid)
        tasks.append(v.follow())
        await v.wait("status", 5)
        n = await stream(p, pcm, 0, cut(SWITCH_AFTER))
        await p.wait("transcript", 5, text=SWITCH_AFTER)
        await p.send(type="mode", mode="casual")
        await p.wait("event", 5, kind="mode")
        n = await stream(p, pcm, n, cut(BEFORE[-1].text))
        await p.wait("transcript", 5, text=BEFORE[-1].text)
        await asyncio.sleep(LINE_TO_CARD_S + 0.3)
        side.legs.append(Leg(p, v, 0, BEFORE, 0))
        proc = side.srv["proc"]
        proc.kill()                                                   # a crash: nothing is finalized
        await asyncio.to_thread(proc.wait, 10)
        for t in tasks:
            t.cancel()
    disk_from = len(read_jsonl(side.d / "cards.jsonl"))
    await boot(side)
    async with Client(side.srv["ws"]) as p, Client(side.srv["ws"]) as v:
        tasks = [p.follow()]
        await p.send(type="resume", session_id=side.sid)
        resumed = await p.wait("resumed", 10)
        if resumed.get("next_sample") != n:
            fail(f"{side.label}: after the restart the session resumed at sample {resumed.get('next_sample')}, not "
                 f"{n} (all of it acked)")
        await v.send(type="watch", session_id=side.sid)
        tasks.append(v.follow())
        status = await v.wait("status", 5)
        v_from = next(i for i, m in enumerate(v.seen) if m is status) + 1
        await stream(p, pcm, n, cut(AFTER[-1].text))
        await p.wait("transcript", 5, text=AFTER[-1].text)
        await asyncio.sleep(LINE_TO_CARD_S + 0.3)
        await p.send(type="stop")
        await p.wait("stopped", 20)
        await v.wait("event", 5, kind="stopped")
        side.legs.append(Leg(p, v, v_from, AFTER, disk_from))
        for t in tasks:
            t.cancel()


def check_side(side: Side) -> int:
    """At each socket of each leg: the script's lines in order, each followed by exactly its due person cards (wire
    order), each within 1 s of its line and equal to its cards.jsonl row."""
    rows = person_cards(read_jsonl(side.d / "cards.jsonl"))
    total = len(read_jsonl(side.d / "cards.jsonl"))
    bounds = [leg.disk_from for leg in side.legs] + [total]
    for k, leg in enumerate(side.legs):
        label = f"{side.label}, {'before' if k == 0 else 'after'} the restart"
        disk = person_cards(read_jsonl(side.d / "cards.jsonl")[bounds[k]:bounds[k + 1]])
        for name, c, start in (("producer", leg.p, 0), ("viewer", leg.v, leg.v_from)):
            order: list[str] = []
            per: dict[str, list[tuple[dict, float]]] = {}
            t_line: dict[str, float] = {}
            for m, t in list(zip(c.seen, c.at, strict=True))[start:]:
                if m.get("type") == "transcript":
                    order.append(str(m.get("text")))
                    per[order[-1]], t_line[order[-1]] = [], t
                elif m.get("type") == "card" and m.get("kind") == "person":
                    if not order:
                        fail(f"{label}: the {name} received a person card before any line: {m}")
                    per[order[-1]].append((m, t))
            if order != [x.text for x in leg.turns]:
                fail(f"{label}: the {name} received {len(order)} lines, not the script's {len(leg.turns)} turns in "
                     f"order (first differing: "
                     f"{next((a for a, b in zip(order, [x.text for x in leg.turns], strict=False) if a != b), '-')!r})")
            for x in leg.turns:
                got, due = [key(m) for m, _ in per[x.text]], (x.due if side.people else [])
                if got != due:
                    fail(f"{label}: at the {name}, the line {x.text!r} brought {show(got)}; due {show(due)}")
                for m, t in per[x.text]:
                    payload(m, f"{label} ({name})")
                    if not -0.01 <= t - t_line[x.text] <= LINE_TO_CARD_S:
                        fail(f"{label}: the {name} received the card of {key(m)[0]} {t - t_line[x.text]:+.2f} s after "
                             f"its line (at most {LINE_TO_CARD_S} s)")
            if [m for x in leg.turns for m, _ in per[x.text]] != disk:
                fail(f"{label}: the person cards the {name} received differ from their cards.jsonl rows")
    return len(rows)


# --- 3. the photo route -----------------------------------------------------------------------------------------------

def get(url: str) -> tuple[int, str, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=5) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), b""
    except urllib.error.URLError as e:
        fail(f"GET {url}: {e}")
        raise AssertionError from None


def check_photos(base: str) -> int:
    served = 0
    for p in PEOPLE:
        path = f"/people/{p['slug']}/photo"
        src, data = first_photo(p)
        status, ctype, body = get(base + path)
        if data is None:
            if status != 404:
                fail(f"GET {path} answered {status}; {NO_PHOTO[p['slug']]} returns 404")
            continue
        want = TYPES[src.rsplit(".", 1)[1].lower()]
        if status != 200 or ctype.split(";")[0].strip().lower() != want or body != data:
            fail(f"GET {path} answered {status}, Content-Type {ctype!r}, {len(body)} bytes; expected 200, {want}, "
                 f"the {len(data)} bytes of {src}")
        served += 1
    status, _, _ = get(base + "/people/no-such-person/photo")
    if status != 404:
        fail(f"GET /people/no-such-person/photo answered {status}; an unknown slug returns 404")
    return served


def main() -> None:
    with temp_home() as home:
        js, plain = write_people(home)
        env = check_env(home)
        ref = write_ref(home / "listen-ref.json", LISTEN_TIMED)
        runs = [("listen-none-talk", env, ("--mode", "talk")), ("listen-none-casual", env, ("--mode", "casual")),
                ("listen-talk", env, ("--mode", "talk", "--people", str(js))),
                ("listen-casual", check_env(home, extra={"FAMILIAR_PEOPLE": str(plain)}), ("--mode", "casual"))]
        with ThreadPoolExecutor(len(runs)) as pool:
            out = dict(zip([r[0] for r in runs],
                           pool.map(lambda r: listen(r[1], ref, home / r[0], *r[2]), runs), strict=True))
        for name in ("listen-none-talk", "listen-none-casual"):
            if person_cards(read_jsonl(out[name] / "cards.jsonl")):
                fail(f"{name}: a person card appeared with no people file")
        n_listen = check_listen(out["listen-talk"], out["listen-none-talk"], "listen --mode talk --people data.js")
        check_listen(out["listen-casual"], out["listen-none-casual"], "listen --mode casual, FAMILIAR_PEOPLE (JSON)")

        sref = write_ref(home / "serve-ref.json", SERVE_TIMED)
        pcm = tone_pcm(SERVE_TIMED[-1][1] + 1.0)
        args = ("--stt", f"script:{sref}", "--listener", "fake")
        homes = (home / "serve-none", home / "serve-people")
        for h in homes:
            h.mkdir()
        with contextlib.ExitStack() as s_none, contextlib.ExitStack() as s_people:
            none = Side("serve without people", check_env(homes[0]), args, s_none, False)
            live = Side("serve", check_env(homes[1], extra={"FAMILIAR_PEOPLE": str(js)}), args, s_people, True)

            async def both() -> None:
                await asyncio.gather(drive(none, pcm), drive(live, pcm))
            asyncio.run(both())
            check_side(none)
            n_serve = check_side(live)
            unchanged(live.d, none.d, "serve")
            served = check_photos(live.srv["url"])
    passed(f"a name mentioned, a person shown: {n_listen} person cards through listen in talk and casual (data.js and "
           f"JSON), on its simulated clock past 10 minutes, and {n_serve} through serve, live at both sockets in talk "
           f"and casual and across a server restart, each with its heard and photo_url; shared, lower-case, "
           f"sentence-opening and article-led first names, Dean, Christian, surnames alone, unspeakable people, repeat "
           f"introductions and repeat mentions under 10 minutes show nothing; {served} photos served byte for byte, "
           f"404 for an unknown slug, no photo, a missing file and a src leaving the folder")


if __name__ == "__main__":
    main()
