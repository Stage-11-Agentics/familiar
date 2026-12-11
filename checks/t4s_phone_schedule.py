"""T4S When and where a person speaks, on the phone (PROTOCOL.md, the card's `person.speaking` and `person.talks`, and
"The iPhone app", w6).

On Atlas, one build and one simulator (checks/ios.py), one personal session: `serve --stt script:<ref> --listener off`
with FAMILIAR_PEOPLE a synthetic people file (no real people) in the conference file's form (`speaking`, `talks` of
{date, start, day, time, stage, kind, title, url}). The app (autostart, FAMILIAR_RESET=1, a tone file input) runs in
Tokyo time (`TZ=Asia/Tokyo` in its launch environment; Atlas itself keeps Pacific time), so a line read in the phone's
own zone shows a different hour, and often a different day (the app's own session.json must start with the +09:00
offset, or the zone is unproven). Until w12 the phone read every line in Pacific time; since w12 it reads them on its
own clock and zone (Atin, Dec 2: "instead of saying Saturday 5 p.m., it should say today at 5 p.m."). Everyone has a
`one_line`, two `openers` of realistic length and a `look_for`. The reference transcript introduces five people, 4 s
apart; *(w13)* each card comes into view at the top of the feed as it arrives, the earlier ones moving down, and every
person card is full size (W12 Settings, "The feed", rule 20, small cards for people introduced together, is cut; REST is
gone, so the UI test taps nothing):

- Bruno Talvik, an attendee: no `speaking`, no talks;
- Petra Lindqvale: a `speaking` line and no talks;
- Tamsin Eberhardy: one talk two days ago, no title (a keynote);
- Ilse Varnholt: two talks, written latest first: one yesterday, one in two days with a title;
- Rowan Achterberg: one talk under way when the check starts, ending on the first whole minute at least LEAD_S
  after it (`flip`), with a title.

The UI test reads the screen every 0.3 s until 6 s past the flip and reports each person's card frame, *(w13)* whether
it lies whole inside the feed (the feed holds every card of the day; only the card in view is sure to be on screen), and
`person.<slug>.speaking` (label, value, frame) whenever they change. Asserted:

1. the server's person cards are the five, introduced, in order; each carries `speaking` as written (or null) and
   `talks` as the check's own instants in Pacific time, in order of start (Ilse's two sorted);
2b. (Atin, Nov 30: no look-for, more about who they are and what to ask) a card whole on screen carries `one_line` and
   both openers whole in `person.<slug>.one_line` and `person.<slug>.opener.<n>`; no label in any person card holds
   the person's `look_for`; *(w13)* the five cards are the same height (with and without a talk, a title or a long
   line: every part keeps its place, filled or not);
2. every person card was rendered within 5 s of its emission (renders.jsonl) and showed whole on screen within 5 s;
3. while a card shows, its line is the reference line (`lib.phone_talk_line`, w12) at that moment, on the phone's
   clock and in its zone (Tokyo: the day a word such as `today` or `Sat` and the hour as Tokyo reads them), with its
   state as the accessibility value and its countdown beside it (`person.<slug>.countdown`: `in 2 d`, `now`,
   `ended`, empty for a line as written): Petra's `speaking` as written (`listed`); Tamsin "Spoke <day> <time>, Whole
   venue (keynote)" (`past`); Ilse the talk to come, "Speaks <day> <time>, Stage 2 · <title>" (`upcoming`); Rowan
   "Speaking now, Stage 1 · <title>" (`now`) until the flip; Bruno shows no line;
4. Rowan's line reads `now` before the flip and "Spoke today <start>, Stage 1 · <title>" (`past`, `ended`) within 2 s
   after it, on the phone's own clock, with nothing tapped; his card's frame, his line's place and height, and where
   his countdown ends (`now` and `ended` sit at the end of one fixed space) are the same just before and just after
   (the card never changes size).

Run: `checks/on_atlas.sh t4s_phone_schedule.py` or `uv run --frozen python checks/t4s_phone_schedule.py` on Atlas.
Budget: 80 to 140 s plus the build (the flip falls on a whole minute), within the harness's one 270 s deadline.
"""
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, find_session, local, ts
from lib import RENDER_MAX_S, TALK_ZONE, check_env, fail, passed, phone_talk_line, read_jsonl, server, write_wav

CHECK = "t4s_phone_schedule.py"
PT = ZoneInfo(TALK_ZONE)
APP_TZ = "Asia/Tokyo"
APP_OFFSET = "+09:00"  # Tokyo keeps no daylight time
LEAD_S = 60.0        # the flip comes at least this long after the plan: the server, the app's launch, Rowan's card
AFTER_S = 6.0        # watched this long past the flip
FLIP_S = 2.0         # the phone shows Rowan's talk as past within this of its end
CLOCK_SLACK_S = 0.5  # a look's time against the phone's own clock
POLL_S = 0.3
TURN_S = 4.0
CLIP_S = 30.0

BRUNO, PETRA, TAMSIN, ILSE, ROWAN = (
    "bruno-talvik", "petra-lindqvale", "tamsin-eberhardy", "ilse-varnholt", "rowan-achterberg")
SLUGS = [BRUNO, PETRA, TAMSIN, ILSE, ROWAN]
TURNS = [
    "Good evening, and welcome to the storage track.",
    "I'm Bruno Talvik, and I keep the doors.",
    "My name is Petra Lindqvale, from the archive.",
    "This is Tamsin Eberhardy, who opened the conference.",
    "And meet Ilse Varnholt from the coastal lab.",
    "Hello everyone, I am Rowan Achterberg, and this is my talk.",
    "Thank you all for coming tonight.",
]
PETRA_SPEAKING = "Sun Dec 6, 2:00–2:30 PM, Stage 3"
ILSE_TITLE = "Tidal memory in coastal archives"
ROWAN_TITLE = "Field notes from the storage track"
ABOUT = {   # one_line and two openers each, of realistic lengths (one_line about 120 to 190 characters, openers
            # about 150 to 250); invented
    BRUNO: ("Volunteer who runs the doors and the coat check; knows which sessions overflowed and who arrived late.",
            ["Which session had the longest line at the door this morning, and what do you think drew the crowd?",
             "You see everyone come in: who surprised you by showing up, and who did you expect but never saw?"]),
    PETRA: ("Archivist of community radio; built a public catalogue of forty years of local broadcasts and the people "
            "who made them, now advising two city libraries.",
            ["Your catalogue keeps the voices as well as the words: what did you learn about a station from how its "
             "hosts sounded that the transcripts alone could not show?",
             "Two libraries now ask you what to keep first: when you cannot save everything, what rule do you use, "
             "and has it ever been wrong?"]),
    TAMSIN: ("Opened the conference; studies how small groups reach decisions together, and spent a decade running "
             "citizen assemblies on water rights across three river basins.",
             ["In the assemblies, what was the first sign that a room was about to agree, before anyone said so, and "
              "could a system ever notice it in time to help?",
              "Your keynote framed disagreement as information rather than friction: which disagreement in your "
              "assemblies taught you the most, and what did it change?"]),
    ILSE: ("Coastal ecologist who keeps tide-gauge records from the 1890s readable; works on what institutions "
           "remember and forget when their staff turn over.",
           ["You keep century-old tide records alive: which detail in them turned out to matter decades later that "
            "nobody at the time thought worth writing down, and why?",
            "When a lab loses the one person who knew how an instrument drifts, what do you write down first, and "
            "what can never be written down at all?"]),
    ROWAN: ("Field researcher on long-term storage of grid batteries; gives the closing talk of the storage track on "
            "what failed in the field and why the lab never saw it.",
            ["Which failure in the field surprised you most after the lab had passed the same cells, and what test "
             "would have caught it if anyone had thought to run it?",
             "If you could keep one measurement from every battery site for twenty years, which would it be, and who "
             "would you trust to keep it?"]),
}
LOOK_FOR = "A green lanyard and a canvas tote"

def span(start: dt.datetime, end: dt.datetime) -> str:
    """A talk's span as the conference prints it: `12:00–12:30 PM`, or `11:30 AM–12:00 PM` across noon."""
    def hm(d: dt.datetime) -> str:
        return f"{d.hour % 12 or 12}:{d:%M}"

    a, b = ("AM" if start.hour < 12 else "PM"), ("AM" if end.hour < 12 else "PM")
    return f"{hm(start)}–{hm(end)} {b}" if a == b else f"{hm(start)} {a}–{hm(end)} {b}"


class Plan:
    """The people file's talks, as instants on the conference's clock (Pacific), around a flip on a whole minute."""

    def __init__(self, now: float):
        flip = dt.datetime.fromtimestamp(math.ceil((now + LEAD_S) / 60) * 60, PT)
        if flip.hour == 0 and flip.minute == 0:
            flip += dt.timedelta(minutes=1)           # Rowan's talk starts and ends on one day
        self.flip = flip
        today = flip.date()

        def at(days: int, hour: int, minute: int) -> dt.datetime:
            return dt.datetime.combine(today + dt.timedelta(days=days), dt.time(hour, minute), PT)

        rowan_start = max(flip - dt.timedelta(minutes=20), flip.replace(hour=0, minute=0))
        self.talks: dict[str, list[dict]] = {     # talk_line's form; written latest first to prove the sort
            BRUNO: [], PETRA: [],
            TAMSIN: [{"start": at(-2, 11, 30), "end": at(-2, 12, 0), "stage": "Main hall (keynote)", "title": "",
                      "kind": "keynote"}],
            ILSE: [{"start": at(2, 15, 0), "end": at(2, 15, 30), "stage": "Stage 2", "title": ILSE_TITLE,
                    "kind": "talk"},
                   {"start": at(-1, 10, 0), "end": at(-1, 10, 30), "stage": "Stage 3", "title": "Sounding the shelf",
                    "kind": "talk"}],
            ROWAN: [{"start": rowan_start, "end": flip, "stage": "Stage 1", "title": ROWAN_TITLE, "kind": "talk"}],
        }
        self.speaking = {BRUNO: None, PETRA: PETRA_SPEAKING}
        for slug in (TAMSIN, ILSE, ROWAN):
            t = self.talks[slug][0]
            self.speaking[slug] = (f"{t['start']:%a %b} {t['start'].day}, {span(t['start'], t['end'])}, {t['stage']}"
                                   + (f": {t['title']}" if t["title"] else ""))

    def line(self, slug: str, now: float) -> tuple[str, str, str] | None:
        """(w12) The line, its state and its countdown on the phone at `now`, in the phone's zone."""
        return phone_talk_line(self.talks[slug], self.speaking[slug], now, APP_TZ)

    def people(self) -> dict:
        names = {BRUNO: "Bruno Talvik", PETRA: "Petra Lindqvale", TAMSIN: "Tamsin Eberhardy", ILSE: "Ilse Varnholt",
                 ROWAN: "Rowan Achterberg"}
        out = []
        for slug in SLUGS:
            p = {"slug": slug, "name": names[slug], "one_line": ABOUT[slug][0], "look_for": LOOK_FOR,
                 "openers": ABOUT[slug][1], "photos": [], "kind": "other" if slug == BRUNO else None}
            if self.speaking[slug]:
                p["speaking"] = self.speaking[slug]
            if self.talks[slug]:
                p["talks"] = [{"date": t["start"].date().isoformat(), "start": f"{t['start']:%H:%M}",
                               "day": f"{t['start']:%a %b} {t['start'].day}", "time": span(t["start"], t["end"]),
                               "stage": t["stage"], "kind": t["kind"], "title": t["title"],
                               "url": "https://example.org/schedule/1"} for t in self.talks[slug]]
            out.append(p)
        return {"people": out}

    def want_talks(self, slug: str) -> list[tuple]:
        return sorted((t["start"], t["end"], t["stage"], t["title"]) for t in self.talks[slug])


def seen_talks(card: dict) -> list[tuple] | str:
    try:
        return [(dt.datetime.fromisoformat(t["starts_at"]),
                 dt.datetime.fromisoformat(t["ends_at"]) if t.get("ends_at") else None, t["stage"], t["title"])
                for t in (card.get("person") or {}).get("talks")]
    except (KeyError, TypeError, ValueError) as e:
        return f"unreadable ({e!r}): {(card.get('person') or {}).get('talks')!r}"


class Looks:
    """One person's `person_look` reports: each holds from its look until the next report (or the end of the watch)."""

    def __init__(self, ui: UiResult, slug: str):
        rows = [r for r in ui.all("person_look") if r.get("slug") == slug]
        self.end = end = ts(ui.need("watched", "the end of the watch")["at"])
        self.spans = [(ts(r["at"]), ts(rows[i + 1]["at"]) if i + 1 < len(rows) else end, r)
                      for i, r in enumerate(rows)]

    def shown(self) -> list[tuple[float, float, dict]]:
        return [(a, b, r) for a, b, r in self.spans if r.get("card")]


def judge(ui: UiResult, d: Path, plan: Plan) -> tuple[list[str], list[str], dict]:
    phone: list[str] = []
    seam: list[str] = []
    facts: dict = {}
    flip = plan.flip.timestamp()
    cards = [c for c in read_jsonl(d / "cards.jsonl") if c.get("kind") == "person"]
    renders: dict[str, float] = {}
    for r in read_jsonl(d / "renders.jsonl"):
        renders.setdefault(r["id"], ts(r["rendered_at"]))
    looks = {s: Looks(ui, s) for s in SLUGS}
    print(f"  flip (Rowan's talk ends) {plan.flip.isoformat()} = {local(flip)}")
    for c in cards:
        p = c.get("person") or {}
        r = renders.get(c["id"])
        after = "never" if r is None else f"{r - ts(c['emitted_at']):+.2f} s"
        print(f"  card {c['id']} {p.get('slug')} emitted {c['emitted_at'][11:23]} rendered {after} speaking "
              f"{p.get('speaking')!r} talks {json.dumps(p.get('talks'), ensure_ascii=False)}")
    for s in SLUGS:
        for a, _, row in looks[s].spans:
            print(f"  look {local(a)[11:23]} {s} card {row.get('card')} line {row.get('line')!r} {row.get('state')} "
                  f"{row.get('line_frame')}")
    # 1. The server's seam: the five cards, each with its speaking line and its talks as instants.
    got = [((c.get("person") or {}).get("slug"), c.get("heard")) for c in cards]
    want = [(s, "introduced") for s in SLUGS]
    if got != want:
        seam.append(f"person cards (slug, heard) are {got}; want {want}")
    for c in cards:
        slug = (c.get("person") or {}).get("slug")
        if slug not in plan.talks:
            continue
        have = (c.get("person") or {}).get("speaking", "<missing>")
        if have != plan.speaking[slug]:
            seam.append(f"{slug}'s card carries speaking {have!r}; want {plan.speaking[slug]!r}")
        talks = seen_talks(c)
        if talks != plan.want_talks(slug):
            seam.append(f"{slug}'s card carries talks {talks}; want {plan.want_talks(slug)} (Pacific, by start)")
    # 2. Every card rendered and shown.
    for c in cards:
        slug = (c.get("person") or {}).get("slug")
        emitted, r = ts(c["emitted_at"]), renders.get(c["id"])
        if r is None or r - emitted > RENDER_MAX_S:
            phone.append(f"{slug}'s card was " + ("never rendered" if r is None else
                                                  f"rendered {r - emitted:.1f} s after its emission")
                         + f" (bar {RENDER_MAX_S:.0f} s)")
        if slug in looks:
            # (w13) Showed: whole on screen in the feed, not only in its tree.
            first = next((a for a, _, r in looks[slug].shown() if r.get("whole")), None)
            if first is None or first - emitted > RENDER_MAX_S + CLOCK_SLACK_S:
                phone.append(f"`person.{slug}` " + ("never showed whole on screen" if first is None else
                                                    f"showed whole on screen {first - emitted:.1f} s after its card"))
    # 3. While a card shows, its line is the reference line at that moment (not near the flip).
    for slug in SLUGS:
        for a, _, row in looks[slug].shown():
            if flip - CLOCK_SLACK_S <= a <= flip + FLIP_S:
                continue
            # The look holds what the app drew a moment earlier: the reference then, or now.
            refs = (plan.line(slug, a - CLOCK_SLACK_S), plan.line(slug, a))
            have = ((row.get("line"), row.get("state"), row.get("countdown") or "") if row.get("line") is not None
                    else None)
            if have not in refs:
                ref = refs[1]
                phone.append(f"at {local(a)[11:23]} {slug}'s card showed the line {have!r}; want {ref!r}")
                break
    # 4. Rowan's talk passes while his card shows: `now` before the flip, `past` within FLIP_S after, same size.
    rowan = looks[ROWAN].shown()
    before = [(a, r) for a, _, r in rowan if a < flip - CLOCK_SLACK_S and r.get("state") == "now"]
    after = [(a, r) for a, _, r in rowan if a >= flip - CLOCK_SLACK_S and r.get("state") == "past"]
    if not before:
        phone.append(f"Rowan's line never read `now` before the flip at {local(flip)[11:23]} (his card came too late, "
                     f"or the line was wrong: {[(local(a)[11:23], r.get('line')) for a, _, r in rowan][:3]})")
    elif not after:
        phone.append(f"Rowan's line never turned `past` after his talk ended at {local(flip)[11:23]} (the watch ran "
                     f"to {local(looks[ROWAN].end)[11:23]}; last {rowan[-1][2].get('line')!r})")
    else:
        turned = after[0][0]
        facts["flip"] = turned - flip
        if turned > flip + FLIP_S:
            phone.append(f"Rowan's line turned `past` {turned - flip:.1f} s after his talk ended (bar {FLIP_S:.0f} s)")
        last_now = max(before, key=lambda x: x[0])[1]
        first_past = after[0][1]
        # The card's whole frame; the line's place and height (its width is the width of its words).
        for what, a, b in (("card", last_now.get("card"), first_past.get("card")),
                           ("line", place(last_now.get("line_frame")), place(first_past.get("line_frame"))),
                           ("countdown", edge(last_now.get("countdown_frame")),
                            edge(first_past.get("countdown_frame")))):
            if a != b:
                phone.append(f"Rowan's {what} changed size or place as the talk ended: {a} -> {b}")
        facts["now"] = last_now.get("line")
        facts["past"] = first_past.get("line")
    if any(r.get("line") is not None for _, _, r in looks[BRUNO].spans):
        phone.append("Bruno (no talk, no speaking line) showed a `.speaking` line")
    # 2b. The fuller card: who they are and what to ask, no look-for, one height for every person card. (w13) Each
    # is full size: rule 20 (smaller cards for people introduced together) is cut, so "alone" and "together" are gone.
    heights: dict[str, float] = {}
    for slug in SLUGS:
        one_line, openers = ABOUT[slug]
        for a, _, row in looks[slug].shown():
            if any(LOOK_FOR in t for t in row.get("texts") or []):
                phone.append(f"{slug}'s card shows the look-for text at {local(a)[11:23]} (gone since Nov 30)")
                break
        seen = next((r for _, _, r in looks[slug].shown() if r.get("whole")), None)
        if seen is None:
            phone.append(f"{slug}'s card never lay whole on screen in the feed")
            continue
        heights[slug] = seen["card"][3]
        if seen.get("one_line") != one_line or seen.get("openers") != openers:
            phone.append(f"{slug}'s card on screen carries one_line {seen.get('one_line')!r} and openers "
                         f"{seen.get('openers')!r}; want {one_line!r} and {openers!r}")
    if len(set(heights.values())) > 1:
        phone.append(f"person cards differ in height: {heights} (each card keeps its space)")
    facts["heights"] = sorted(set(heights.values()))
    return phone, seam, facts


def place(frame: list | None) -> list | None:
    """A frame's x, y and height: where a line sits and how tall it is, whatever the width of its words."""
    return None if frame is None else [frame[0], frame[1], frame[3]]


def edge(frame: list | None) -> list | None:
    """(w12) A frame's right edge, y and height: where a countdown, set to the end of its own fixed space, sits,
    whatever the width of its words (`now`, `ended`)."""
    return None if frame is None else [frame[0] + frame[2], frame[1], frame[3]]


def main() -> None:
    with IosRun(CHECK) as run:
        plan = Plan(time.time())
        clip = write_wav(run.dir / "t4s-clip.wav", CLIP_S)
        ref = run.dir / "t4s-ref.json"
        ref.write_text(json.dumps({"turns": [{"start": TURN_S * i, "end": TURN_S * i + 2.6, "text": t}
                                             for i, t in enumerate(TURNS)]}))
        people = run.dir / "people" / "people.json"
        people.parent.mkdir(parents=True, exist_ok=True)
        people.write_text(json.dumps(plan.people(), ensure_ascii=False))
        home = run.home("personal")
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
        until = plan.flip.timestamp() + AFTER_S
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--host", "127.0.0.1") as srv:
            ui = run.ui_test("T4SPhoneSchedule", "testSpeakingLine",
                             app_env(srv["ws"], clip, CHECK_SLUGS=",".join(SLUGS), CHECK_WATCH_UNTIL=f"{until:.3f}",
                                     CHECK_POLL=POLL_S, CHECK_APP_TZ=APP_TZ),
                             timeout=until - time.time() + 90)
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        d = find_session(home)
        if d is None:
            fail("the server holds no session")
        phone, seam, facts = judge(ui, d, plan)
        # The app ran in Tokyo time: its own session.json's start carries that zone's offset.
        sid = json.loads((d / "session.json").read_text()).get("session_id") or d.name
        local_meta = run.local_session(sid) / "session.json"
        started = json.loads(local_meta.read_text()).get("started_at", "") if local_meta.exists() else ""
        if not started.endswith(APP_OFFSET):
            phone.append(f"the app's own session start reads {started!r} (from {local_meta}); want the {APP_TZ} "
                         f"offset {APP_OFFSET}: the app did not run in that zone, so the line's zone is unproven")
        print(run.summary())
        problems = phone + [f"server seam (w6): {s}" for s in seam]
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"T4S when and where a person speaks, on the phone (lines and countdowns in its own {APP_TZ} time): the "
           f"five cards carry speaking and talks as instants; Petra's line as written, Tamsin's past keynote, Ilse's "
           f"next talk of two, no line for Bruno; Rowan's {facts.get('now')!r} turned {facts.get('past')!r} "
           f"{facts.get('flip', 0):.1f} s after his talk ended, his card the same size; who they are and both "
           f"questions whole, no look-for; every person card {facts.get('heights')} pt tall")


if __name__ == "__main__":
    main()
