"""W12 Card: the full card Atin asked for while testing 0.6 (PROTOCOL.md w12, seat W12 Card; Atin, Wed Dec 2, about
8:08 PM Pacific: "instead of saying Saturday 5 p.m., it should say today at 5 p.m. ... it'll count us down ... clear
links to their Twitter and maybe core website or core pages should be both at the top of the page, just quick buttons
... move asks down and move lately up and click clickable links for everything ... make icons for the people and
schedules link and have those be first class").

One personal talk session: `serve --stt script:<ref> --listener fake` with a synthetic people file and one dossier (no
real people). The app runs in New York time (`TZ`), and its talk clock (FAMILIAR_CLOCK, debug builds) reads, at launch,
1 h 25 min and LEAD_S s before Mara's first talk, so her countdown reads `in 1 h 26 min` until LEAD_S s after launch
and `in 1 h 25 min` after. The transcript names Tobias (no `links` in the file: handles, a profile, a talk) and later
Mara (everything, `links` in the file's order x, site, profile, schedule, github; markdown links in `one_line`, `lately`
and an opener; a quoted title with no link; a dossier with a link). Asserted:

1. Talk times on the phone's clock and zone, counting down: on the stage and in full, Mara's line is "Speaks today 8:10
   PM, Stage 2 · Tidal memory" (5:10 PM Pacific is 8:10 PM in New York) with its countdown beside it; each talk in full
   reads
   `Today 8:10 PM to 8:40 PM · Stage 2 · in 1 h 26 min` and `Tomorrow 5:10 PM to 5:40 PM · Stage 1 · in 22 h`. The
   countdown turns to `in 1 h 25 min` with nothing tapped, LEAD_S s after launch (within FLIP_S), and neither the
   line beside it nor where the countdown ends moves, on the stage or in full.
2. The keys: Mara's are Profile, Talk, X, Site, GitHub with the file's addresses (profile and schedule first whatever
   the file's order); Tobias's, with no `links`, are Profile, Talk, X and GitHub, read from his handles, profile and
   talk, his handles shown as written. *(w13)* On both pages the link keys and his own key (`full.leave`) are one row
   (Atin, Thu Dec 3, 8:33 AM: "I want the icons across the top to be one row. Right now they merge across two rows";
   W12 Settings, "A person's link keys: one row"): one top, 60 pt high, side by side in order from the page's left
   edge, his key pinned at its right edge; every key one width, by the number of links (Mara's five: 55; Tobias's
   four: 67.6, his key in the fifth place). His key reads `Share my contact with <name>` (0.8: MY CARD).
3. The order: name, keys, Who, Lately, Talks, In their own words, the dossier, Ask, Links, the line that named her.
4. Everything clickable, never a bracket: no label in either full card holds `](`; Who, Lately, an opener and the
   dossier's opening each hold their links (`.link` elements), and Tobias's "Writes first drafts." none (his talk is
   "First drafts": a two-word name links again only in its own case); her opener written whole in quotes and the words
   quoted in Lately (speech, not a title) are no works; every element of a full card is its own (`full.*`). A link in
   Lately, the talk's title and the first key each open Safari's view on their page, and one tap on its DONE returns to
   the same card. The quoted title in Lately opens its panel; Search opens a web search for it and her name; Ask sends
   "Tell me about <it>, from Mara Quillfeather's card" as a typed line (the server's `say` event, *(w13)* about her
   card) and, *(w13)* the page having the conversation now, the page stays open with the question as his own message
   in it (`chat.message.0`, value `you`; W12 Settings, "A card's page": 0.7 closed the card).

*(w13)* The 0.8 feed: REST is gone (Tobias's card stays; Mara's comes into view over it), the countdown "on the stage"
is the one on her card in the feed, and her card is in view (`feed`) before her page opens and after it closes.

Run: `checks/on_atlas.sh w12_card.py` or `uv run --frozen python checks/w12_card.py` on Atlas.
Budget: about 130 s plus the build (cold on every on_atlas.sh run), within the harness's one 270 s deadline.
"""
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, events, find_session, local, ts
from lib import TALK_ZONE, check_env, fail, passed, phone_countdown, phone_talk_line, phone_talk_when, server, write_wav

CHECK = "w12_card.py"
APP_TZ = "America/New_York"
LEAD_S = 70.0           # the countdown changes this long after launch (Mara is open in full by about 40 s)
FLIP_S = 10.0           # it shows the change within this of LEAD_S after `launching` (the app sets its clock as it
                        # starts, a few seconds later; the test reads it every 0.3 s)
SLACK = 0.6             # points: frames read from two snapshots may differ by rounding
PT = ZoneInfo(TALK_ZONE)
AWAY, MARA = "tobias-renwick", "mara-quillfeather"
NAME = "Mara Quillfeather"
TURNS = [(1.0, 3.0, "Welcome back to the afternoon session."),
         (3.2, 6.0, "I was told that Tobias Renwick wrote the first draft."),
         (16.0, 19.0, "The tide tables were wrong all summer."),
         (19.2, 22.0, f"Later on I hope to meet {NAME} in the hall.")]
START = dt.datetime(2026, 12, 5, 17, 10, tzinfo=PT)
SECOND = dt.datetime(2026, 12, 6, 14, 10, tzinfo=PT)
PREPRINT, WORK = "Tidal memory preprint", "Notes on Tidal Memory"
URLS = {"x": "https://x.com/mara", "site": "https://example.org/mara", "profile": "https://example.org/people/7",
        "schedule": "https://example.org/schedule/7", "github": "https://github.com/mara",
        "preprint": "https://example.org/preprint"}
LATELY = (f'In October she posted the preprint "[{PREPRINT}]({URLS["preprint"]})", and [Nature]'
          f'(https://example.org/nature) covered it. She also wrote "{WORK}", and {PREPRINT} drew replies. She '
          'said "I think teams forget on purpose" at the launch.')
ONE_LINE = "Runs [a small lab](https://example.org/lab) on shared memory for agent teams."
OPENERS = ["What did your team choose to forget this year, and who decided it?",
           "With [the tide tables](https://example.org/tides) wrong all summer, what did you keep?",
           '"Your lab keeps tide tables for agent teams. Which table would you keep if you kept one?"']
PEOPLE = {"people": [
    {"slug": AWAY, "name": "Tobias Renwick", "one_line": "Writes first drafts.", "look_for": "", "openers": [],
     "photos": [], "handles": "X @tobias_r; GitHub tobiasr; LessWrong \"Tobias\"",
     "talks": [{"date": "2026-12-06", "start": "10:00", "time": "10:00–10:30 AM", "stage": "Stage 3",
                "title": "First drafts", "url": "https://example.org/schedule/9"}],
     "site_profile": {"line": "Writer", "about": "", "links": [], "url": "https://example.org/people/9"}},
    {"slug": MARA, "name": NAME, "one_line": ONE_LINE, "look_for": "", "openers": OPENERS, "photos": [],
     "listed_as": "Director, Shared Memory Lab", "track": "Commons", "handles": "@mara (X)", "lately": LATELY,
     "talks": [{"date": "2026-12-05", "start": "17:10", "time": "5:10–5:40 PM", "stage": "Stage 2",
                "title": "Tidal memory", "description": "What a team remembers, and what it costs.",
                "url": URLS["schedule"]},
               {"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Stage 1",
                "title": "Forgetting on purpose"}],
     "site_profile": {"line": "Founder, Shared Memory Lab", "about": "Mara studies what a team of agents remembers.",
                      "links": [URLS["site"]], "url": URLS["profile"]},
     "links": [{"kind": "x", "url": URLS["x"], "label": "X @mara"},
               {"kind": "site", "url": URLS["site"], "label": "example.org/mara"},
               {"kind": "profile", "url": URLS["profile"], "label": "Conference profile"},
               {"kind": "schedule", "url": URLS["schedule"], "label": "Sat Dec 5, 5:10–5:40 PM, Stage 2: Tidal memory"},
               {"kind": "github", "url": URLS["github"], "label": "GitHub mara"}]},
]}
DOSSIER = (f"---\nname: {NAME}\nslug: {MARA}\n---\n\n## Who\nMara runs [a small lab](https://example.org/lab) "
           "[3][r45].\n\n## Lately\nThese notes are never sent to the phone.\n")
WANT_KEYS = {MARA: [("Profile", URLS["profile"]), ("Talk", URLS["schedule"]), ("X", URLS["x"]),
                    ("Site", URLS["site"]), ("GitHub", URLS["github"])],
             AWAY: [("Profile", "https://example.org/people/9"), ("Talk", "https://example.org/schedule/9"),
                    ("X", "https://x.com/tobias_r"), ("GitHub", "https://github.com/tobiasr")]}
ORDER = ["full.name", "full.button.0", "full.one_line", "full.lately", "full.talk.0", "full.site_profile",
         "full.dossier", "full.opener.0", "full.link.0", "full.heard"]
LINKED = {"full.one_line": ["a small lab"], "full.lately": [PREPRINT, "Nature", WORK, PREPRINT],
          "full.opener.1": ["the tide tables"], "full.opener.2": [], "full.dossier": ["a small lab"]}
ASK = f"Tell me about {WORK}, from {NAME}'s card"
# (w13) His own key's label on a person's page (0.8: MY CARD, "not sure what that is"), and each page's key width by
# its number of links (Mara five, Tobias four), on the 402-pt phone's 370-pt page (W12 Settings, rows 55 to 57).
MY_CONTACT = {MARA: f"Share my contact with {NAME}", AWAY: "Share my contact with Tobias Renwick"}
KEY_WIDTH, KEY_HEIGHT, MARGIN = {MARA: 55.0, AWAY: 67.6}, 60.0, 16.0
SEARCH = "https://www.google.com/search?q=" + quote(f"{WORK} {NAME}")


def write_inputs(run: IosRun) -> tuple[Path, Path, dict[str, str]]:
    clip = write_wav(run.dir / "w12-card-clip.wav", 60)
    ref = run.dir / "w12-card-ref.json"
    ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
    folder, dossiers = run.dir / "people", run.dir / "dossiers"
    folder.mkdir(parents=True)
    dossiers.mkdir()
    (folder / "people.json").write_text(json.dumps(PEOPLE, ensure_ascii=False))
    (dossiers / f"{MARA}.md").write_text(DOSSIER)
    return clip, ref, {"FAMILIAR_PEOPLE": str(folder / "people.json"), "FAMILIAR_DOSSIERS": str(dossiers)}


# --- the verdict ----------------------------------------------------------------------------------------------------

def parts_of(row: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in row.get("parts") or []:
        out.setdefault(p["id"], p)
    return out


def keys_of(parts: dict[str, dict]) -> list[tuple[str, str]]:
    n = sum(1 for i in parts if i.startswith("full.button."))
    return [(parts[f"full.button.{i}"]["label"], parts[f"full.button.{i}"]["value"]) for i in range(n)
            if f"full.button.{i}" in parts]


def edge(f: list[float]) -> list[float] | None:
    """Where a frame ends on the right, its top and its height."""
    return [f[0] + f[2], f[1], f[3]] if len(f) == 4 else None


def same(a: list[float], b: list[float]) -> bool:
    return len(a) == len(b) == 4 and all(abs(x - y) <= SLACK for x, y in zip(a, b, strict=True))


def app_clock(ui: UiResult, at: float) -> float:
    """What the app's talk clock read at epoch `at`: it read 1 h 25 min and LEAD_S s before the talk at launch."""
    launched = ts(ui.need("launching", "the launch")["at"])
    return START.timestamp() - (85 * 60 + LEAD_S) + (at - launched)


def judge_time(ui: UiResult) -> tuple[list[str], dict]:
    problems: list[str] = []
    facts: dict = {}
    talks = [{"start": START, "end": START + dt.timedelta(minutes=30), "stage": "Stage 2", "title": "Tidal memory"},
             {"start": SECOND, "end": SECOND + dt.timedelta(minutes=30), "stage": "Stage 1",
              "title": "Forgetting on purpose"}]
    rows = {k: ui.need(k, "the countdown") for k in ("stage_before", "full_before", "full_after", "stage_after")}
    for key, row in rows.items():
        now = app_clock(ui, ts(row["at"]))
        text, state, _ = phone_talk_line(talks, None, now, APP_TZ)
        countdown = "in 1 h 25 min" if key.endswith("after") else "in 1 h 26 min"
        p = parts_of(row)
        line, slot = ("full.speaking", "full.countdown") if key.startswith("full") else (
            f"person.{MARA}.speaking", f"person.{MARA}.countdown")
        got = (p.get(line, {}).get("label"), p.get(line, {}).get("value"), p.get(slot, {}).get("label"))
        if got != (text, state, countdown):
            problems.append(f"{key}: the line, its state and countdown read {got}; want {(text, state, countdown)}")
        if key.startswith("full"):
            for i, t in enumerate(talks):
                when = phone_talk_when(t["start"], t["end"], t["stage"], now, APP_TZ).upper()
                want = f"{when} · {(countdown if i == 0 else phone_countdown(t['start'], t['end'], now)).upper()}"
                have = p.get(f"full.talk.{i}", {}).get("label", "")
                if not have.startswith(want):
                    problems.append(f"{key}: `full.talk.{i}` reads {have!r}; want it to start {want!r}")
        facts[key] = got
    if not ui.need("full_after", "")["ticked"]:
        problems.append("the countdown in full never changed while the card was open")
    flip = ts(ui.need("full_after", "")["at"]) - ts(ui.need("launching", "")["at"]) - LEAD_S
    facts["flip"] = flip
    if not 0 <= flip <= FLIP_S:
        problems.append(f"the countdown turned {flip:+.1f} s from its moment (LEAD_S after launch); bar 0 to {FLIP_S}")
    for a, b, line, slot in (("full_before", "full_after", "full.speaking", "full.countdown"),
                             ("stage_before", "stage_after", f"person.{MARA}.speaking", f"person.{MARA}.countdown")):
        pa, pb = parts_of(rows[a]), parts_of(rows[b])
        # A countdown is set to the end of its own fixed space: its end, top and height stay, whatever its words.
        ea, eb = (edge(p.get(slot, {}).get("frame", [])) for p in (pa, pb))
        if ea is None or eb is None or any(abs(x - y) > SLACK for x, y in zip(ea, eb, strict=True)):
            problems.append(f"{slot} moved as it ticked: {pa.get(slot, {}).get('frame')} -> "
                            f"{pb.get(slot, {}).get('frame')}")
        if not same(pa.get(line, {}).get("frame", []), pb.get(line, {}).get("frame", [])):
            problems.append(f"{line} moved or changed size as the countdown ticked: {pa.get(line, {}).get('frame')} "
                            f"-> {pb.get(line, {}).get('frame')}")
    return problems, facts


def judge_row(slug: str, p: dict[str, dict]) -> list[str]:
    """(w13) The link keys and his own key last, in one row: one top, KEY_HEIGHT high, side by side in order from the
    page's left edge (MARGIN in), his key pinned at its right edge; every key KEY_WIDTH[slug] wide."""
    ids = [f"full.button.{i}" for i in range(len(keys_of(p)))] + ["full.leave"]
    frames = {i: p.get(i, {}).get("frame") or [] for i in ids}
    page = p.get("full.card", {}).get("frame") or []
    if any(len(f) != 4 for f in frames.values()) or len(page) != 4:
        return [f"{slug}: a key or the page has no frame: {frames}, page {page}"]
    problems: list[str] = []
    label = p["full.leave"]["label"]
    if label != MY_CONTACT[slug]:
        problems.append(f"{slug}: his key reads {label!r}; want {MY_CONTACT[slug]!r} (w13: MY CARD did not say what it "
                        "does)")
    tops = {f[1] for f in frames.values()}
    if max(tops) - min(tops) > SLACK:
        problems.append(f"{slug}: the keys are not one row (tops {sorted(tops)}): {[(i, frames[i]) for i in ids]}")
    off = [(i, f[2], f[3]) for i, f in frames.items()
           if abs(f[2] - KEY_WIDTH[slug]) > SLACK or abs(f[3] - KEY_HEIGHT) > SLACK]
    if off:
        problems.append(f"{slug}: keys not {KEY_WIDTH[slug]} x {KEY_HEIGHT:.0f} pt: {off}")
    for a, b in zip(ids, ids[1:], strict=False):
        if frames[b][0] < frames[a][0] + frames[a][2] - SLACK:
            problems.append(f"{slug}: `{b}` {frames[b]} is not to the right of `{a}` {frames[a]}")
    left, right = page[0] + MARGIN, page[0] + page[2] - MARGIN
    first, mine = frames[ids[0]], frames["full.leave"]
    if abs(first[0] - left) > SLACK or abs(mine[0] + mine[2] - right) > SLACK:
        problems.append(f"{slug}: the row runs {first[0]} to {mine[0] + mine[2]}; want {left} to {right}, his key "
                        "pinned at the right end")
    return problems


def judge_card(ui: UiResult) -> list[str]:
    problems: list[str] = []
    mara, away = parts_of(ui.need("full_before", "Mara in full")), parts_of(ui.need("full_away", "Tobias in full"))
    for slug, p in ((MARA, mara), (AWAY, away)):
        if keys_of(p) != WANT_KEYS[slug]:
            problems.append(f"{slug}'s keys are {keys_of(p)}; want {WANT_KEYS[slug]}")
        problems += judge_row(slug, p)
        bracketed = [(i, x["label"]) for i, x in p.items() if "](" in x["label"] or "[" in x["label"]]
        if bracketed:
            problems.append(f"{slug} in full shows brackets: {bracketed[:3]}")
    if away.get("full.handles", {}).get("label") != PEOPLE["people"][0]["handles"]:
        problems.append(f"Tobias's handles, with no `links`, read {away.get('full.handles')}; want them as written")
    if "full.handles" in mara:
        problems.append("Mara's handles show though her card has `links`")
    ys = [(i, (mara.get(i, {}).get("frame") or [0, -1])[1]) for i in ORDER]
    if any(y < 0 for _, y in ys) or [i for i, _ in sorted(ys, key=lambda x: x[1])] != ORDER:
        problems.append(f"Mara in full: the parts from the top are {[i for i, _ in sorted(ys, key=lambda x: x[1])]} "
                        f"(y {dict(ys)}); want {ORDER}")
    for part, names in LINKED.items():
        if mara.get(part, {}).get("links") != names:
            problems.append(f"`{part}` holds the links {mara.get(part, {}).get('links')}; want {names}")
    if away.get("full.one_line", {}).get("links") != []:
        problems.append(f"Tobias's one_line ({PEOPLE['people'][0]['one_line']!r}) links "
                        f"{away.get('full.one_line', {}).get('links')}: a two-word talk title links only in its case")
    stray = [i for p in (mara, away) for i in p if not i.startswith("full.")]
    if stray:
        problems.append(f"the full card shows elements that are not its own (`full.*`): {stray[:4]}")
    mara_id = parts_of(ui.need("full_before", "")).get("full.card", {}).get("value")
    for key in ("stage_before", "stage_after"):
        if ui.need(key, "the feed")["in_view"] != mara_id:
            problems.append(f"{key}: the card in view (`feed`) is {ui.need(key, '')['in_view']!r}; want Mara's "
                            f"{mara_id!r} (w13: it comes into view as it arrives, and CLOSE returns to it)")
    stage = parts_of(ui.need("stage_before", "the stage"))
    plain = "Runs a small lab on shared memory for agent teams."
    if stage.get(f"person.{MARA}.one_line", {}).get("label") != plain:
        problems.append(f"the stage's one_line reads {stage.get(f'person.{MARA}.one_line')}; want {plain!r}")
    return problems


def judge_taps(ui: UiResult, d: Path) -> list[str]:
    problems: list[str] = []
    card = parts_of(ui.need("full_before", "")).get("full.card", {}).get("value")
    for key, url in (("web_text", URLS["preprint"]), ("web_talk", URLS["schedule"]), ("web_key", URLS["profile"]),
                     ("web_search", SEARCH)):
        row = ui.need(key, "a page opened")
        if (row["safari"], row["gone"], row["back"], row["web"], row["card"]) != (True, True, True, url, card):
            problems.append(f"{key}: Safari shown {row['safari']}, gone after one tap on DONE {row['gone']}, the card "
                            f"back {row['back']}, page {row['web']!r}, card {row['card']!r}; want {url!r} and {card!r}")
    work = ui.need("work", "the named work")
    if (work["name"], work["label"]) != (WORK, WORK):
        problems.append(f"the named work's panel reads {work}; want {WORK!r}")
    asked = ui.need("asked", "the ask")
    if (asked["stayed"], asked["card"], asked["message"], asked["role"]) != (True, card, ASK, "you"):
        problems.append(f"Ask: the page stayed {asked['stayed']} on {asked['card']!r}, its first message "
                        f"{asked['message']!r} ({asked['role']}); want the page open on {card!r} with {ASK!r} as his "
                        "own message (w13: the answer comes in the page's conversation)")
    says = events(d, "say")
    said = [e.get("text") for e in says]
    if said.count(ASK) != 1:
        problems.append(f"the server's say events are {said}; want {ASK!r} once")
    else:
        about = next(e for e in says if e.get("text") == ASK).get("about") or {}
        if about.get("id") != card:
            problems.append(f"the Ask's `say` is about {about}; want Mara's card {card!r} (w13: a line typed on a "
                            "card's page has it as its subject)")
    return problems


def main() -> None:
    with IosRun(CHECK) as run:
        clip, ref, files = write_inputs(run)
        home = run.home("personal")
        env = check_env(home, extra=files)
        with server(env, "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv:
            ui = run.ui_test("W12Card", "testTheFullCard",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk", CHECK_AWAY=AWAY, CHECK_PERSON=MARA,
                                     CHECK_APP_TZ=APP_TZ, CHECK_TALK_START=f"{START.timestamp():.0f}",
                                     CHECK_CLOCK_LEAD=f"{LEAD_S:g}", CHECK_LINK=PREPRINT, CHECK_WORK=WORK),
                             timeout=240)
        for key in ("link_missing", "safari_missing"):
            for row in ui.all(key):
                print(f"  {key}: {json.dumps(row)[:3000]}")
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        d = find_session(home)
        if d is None:
            fail("the server holds no session")
        cards = [c for c in (json.loads(x) for x in (d / "cards.jsonl").read_text().splitlines() if x.strip())
                 if c.get("kind") == "person"]
        if [c["person"]["slug"] for c in cards] != [AWAY, MARA]:
            fail(f"the server's person cards are {[c['person']['slug'] for c in cards]}; want Tobias then Mara")
        time_problems, facts = judge_time(ui)
        problems = time_problems + judge_card(ui) + judge_taps(ui, d)
        print(f"  launched {local(ts(ui.need('launching', '')['at']))}; lines {facts}")
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"W12 card: in {APP_TZ} time, {facts['full_before'][0]!r} counted down {facts['full_before'][2]!r} to "
           f"{facts['full_after'][2]!r} with nothing tapped ({facts['flip']:+.1f} s from its moment), on the stage and "
           "in full, nothing moving; keys Profile, Talk, X, Site, GitHub from the file's links and Profile, Talk, X, "
           "GitHub read from handles, one row on both pages with his key pinned at its right end; name, keys, Who, "
           "Lately, Talks, own words, dossier, Ask, Links in that order; no brackets, links in Who, Lately, an opener "
           "and the dossier; a link, a talk title and a key each opened Safari's view on their page and DONE returned "
           "to the card; a quoted title offered Search (a web search) and Ask (one typed line about her card, the page "
           "open with it as his message)")


if __name__ == "__main__":
    main()
