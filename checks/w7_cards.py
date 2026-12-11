"""W7 Cards: the card he can open, and feedback sent once (PROTOCOL.md w7, seat W7 Cards; Atin, Nov 30, 11:42 PM: "I
want to be able to tap that and get way more details ... the card name shouldn't be who ... It's who? Ronan Varga
... and then maybe the time underneath that ... whenever I tap like and excellent, that should mark the card as sent
... a one-time thing").

One personal talk session: `serve --stt script:<ref> --listener fake` with a synthetic people file, one photo and one
dossier (no real people), FAMILIAR_SEND_PAUSE SEND_PAUSE_S. The transcript names Tobias (`status` "not coming", a
`status_note`, nothing else) and later Mara (everything the file can hold). A viewer the check opens says until the
fake listener makes a card, twice, when the UI test asks. Before the last feedback the check freezes the server
(SIGSTOP: the link still looks live and nothing is read), then kills it (SIGKILL: what the phone sent is gone) and, once
the phone has said it is not sent, starts it again on the same port and home. Then:

*(w13)* On the 0.8 feed (W12 Settings, "The feed", "A card's page") the strip, its tiles, REST and the swipe are gone:
what they checked is checked on the feed card, ✕ and UNDO, and the card's page.

1. The card in the feed: each person's card is labelled with the name (never WHO), and its head reads
   `Person · <HH:MM>` (`person.<slug>.head`; the time moved up from under the name, `person.<slug>.time` is gone),
   with Tobias's status beside it (`person.<slug>.status`, `not coming`) and none for Mara; each comes into view as it
   arrives (`feed` reads its id). ✕ (`person.<slug>.close`) takes Tobias's card out of the feed and `↩ CLOSED · UNDO`
   (`feed.undo`) shows; UNDO puts it back, in view (rule 11).
2. The card's page: a tap on a card in the feed opens it (`full.card`, valued with the card's id) over the whole
   screen under the status bar (it covers the top line, what it hears, the stage and the keys, so `record.state` is
   not there), and nothing it covers is left to VoiceOver. Mara's holds everything: the photo 96 x 96 pt beside the
   name, the name, listed-as, one_line, both openers, both talks with time, stage, title and description, her own
   profile,
   lately, the dossier's opening (no citation marks, nothing past its first section), her five links (w12: X read
   from her handles) and the line that named her. (w12) The app's talk clock reads CLOCK (FAMILIAR_CLOCK), three
   days before her first talk, and the app runs in Pacific time, so her talks read `SAT 11:40 AM` whatever the day
   and the host. Tobias's shows his status and its
   note, and no section he has nothing for. Another card's shows its text and the lines before it. CLOSE returns to
   the same screen: the same card in view, in the same place, and the same cards (rule 12).
3. Feedback is sent once: like then excellent gives one `react`, excellent via phone with a `ref`, logged within
   REACT_S of the tap; then `feedback.<id>.state` reads `sent`, "Sent: Like · Excellent", here and on the full card,
   and taps on dislike and useful change nothing. A like alone reads `choosing`, goes SEND_PAUSE_S after its tap, and
   reads "Sent: Like". ✕ closes that card without opening it, and UNDO shows (rule 11; a swipe did this in w7).
4. It never says Sent before the server has it, and nothing is lost or doubled: dislike then too_basic go out to the
   frozen server and read `sending`, "Not sent yet: no answer from the server"; with the server killed, "Not sent yet:
   no link...", and so do like then useful on Tobias's page (the feed moved back to his card), tapped with no link; no
   react of either is on disk.
   After the restart both read `sent`, and each react is there exactly once. Every react the phone made is one of
   these four, each with its own ref.

Run: `checks/on_atlas.sh w7_cards.py [--shots DIR]` or `uv run --frozen python checks/w7_cards.py` on Atlas (`--shots`:
pictures of the simulator's screen at six moments, written to DIR there).
Budget: about 125 s plus the build (cold on every on_atlas.sh run).
"""
import argparse
import asyncio
import contextlib
import json
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiTest, app_env, events, find_session, quiet_simctl, session_meta, ts, wait_session
from lib import TALK_ZONE, Client, check_env, fail, passed, read_jsonl, server, write_wav
from t4p_phone_photo import portrait

CHECK = "w7_cards.py"
SEND_PAUSE_S = 4.0
REACT_S = 2.0
SLACK = 0.6                     # points: frames read from two snapshots may differ by rounding
PHOTO_SIDE = 96                 # (w13) the photo on a person's page: 96 x 96 pt beside the name
PAGE_TOP_MAX = 70               # (w13) the page starts under the status bar (at most 62 pt), over the top line's place
AWAY, MARA = "tobias-renwick", "mara-quillfeather"
AWAY_LINE = "I was told that Tobias Renwick wrote the first draft."
MARA_LINE = "Later on I hope to meet Mara Quillfeather in the hall."
TURNS = [(1.0, 3.0, "Welcome back to the afternoon session."), (3.2, 6.0, AWAY_LINE),
         (34.0, 37.0, "The tide tables were wrong all summer."), (37.2, 40.0, MARA_LINE)]
CLOCK = "2026-12-02T12:00:00-08:00"  # (w12) the app's talk clock at launch: Wed noon Pacific (talks read SAT, SUN),
                                     # the app in Pacific time (CHECK_APP_TZ) whatever the host's zone
NOTE = "The organisers say this guest can no longer come."
LATELY = "Example lately line: a sample note for the card check."
ABOUT = ["Example about paragraph one.", "Example about paragraph two."]
PRIVATE = "These notes are never sent to the phone."
OPENERS = ["Example opener one for the card check?",
           "Example opener two for the card check?"]
TALKS = [{"date": "2026-12-05", "start": "11:40", "time": "11:40 AM–12:10 PM", "stage": "Stage 2",
          "title": "Shared memory", "description": "What a team remembers, and what it costs.",
          "url": "https://example.org/schedule/7"},
         {"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Stage 1",
          "title": "Forgetting on purpose"}]
PEOPLE = {"people": [
    {"slug": AWAY, "name": "Tobias Renwick", "one_line": "Example guest.", "look_for": "Example.",
     "openers": [], "photos": [], "status": "not coming", "status_note": NOTE},
    {"slug": MARA, "name": "Mara Quillfeather", "one_line": "Runs a lab on shared memory for agent teams.",
     "look_for": "Example look-for line.", "openers": OPENERS, "photos": [{"src": "photos/mara.png", "kind": "photo"}],
     "listed_as": "Director, Shared Memory Lab", "track": "Commons", "handles": "@mara (X)", "lately": LATELY,
     "talks": TALKS,
     "site_profile": {"line": "Founder, Shared Memory Lab", "about": "\n\n".join(ABOUT),
                      "links": ["https://example.org/mara", "https://example.com"],
                      "url": "https://example.org/people/7"}},
]}
DOSSIER = ("---\nname: Mara Quillfeather\nslug: mara-quillfeather\n---\n\n## Who\nMara runs a small lab [3][r45].\n\n"
           f"She was trained as a **hydrographer** (Source 2).\n\n## Lately\n{PRIVATE}\n")
DOSSIER_SHOWN = ["Mara runs a small lab.", "She was trained as a hydrographer."]
LINKS = 5                       # two of her own, her ticket-site page, one talk's page, (w12) X read from her handles


def write_inputs(run: IosRun) -> tuple[Path, Path, dict[str, str]]:
    clip = write_wav(run.dir / "w7-cards-clip.wav", 60)
    ref = run.dir / "w7-cards-ref.json"
    ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
    folder, dossiers = run.dir / "people", run.dir / "dossiers"
    (folder / "photos").mkdir(parents=True)
    dossiers.mkdir()
    (folder / "photos" / "mara.png").write_bytes(portrait())
    (folder / "people.json").write_text(json.dumps(PEOPLE))
    (dossiers / f"{MARA}.md").write_text(DOSSIER)
    # The Threshold (myday.py) opens a part of the day with its own card; after midnight it arrives first as c1 and the
    # UI test takes it for the card it waits on. This check is about the room's cards, so it runs without it.
    return clip, ref, {"FAMILIAR_PEOPLE": str(folder / "people.json"), "FAMILIAR_DOSSIERS": str(dossiers),
                       "FAMILIAR_THRESHOLD": "off"}


# --- beside the UI test ---------------------------------------------------------------------------------------------

def asked(ui: UiTest, key: str, n: int = 1) -> bool:
    return sum(1 for k, _ in list(ui.checks) if k == key) >= n


async def make_cards(ws_url: str, d: Path, ui: UiTest) -> None:
    """Joins the session as a viewer; each time the UI test asks for a card, says until one more plain card is made.
    Returns when the UI test asks for the freeze, or ends."""
    def made() -> int:
        return sum(1 for c in read_jsonl(d / "cards.jsonl") if c.get("kind") != "person")

    async with Client(ws_url) as c:
        await c.send(type="watch", session_id=json.loads((d / "session.json").read_text())["session_id"])

        async def drain() -> None:
            while True:
                msg = await c.next(timeout=3600)
                if msg is None or msg.get("type") == "__closed__":
                    return

        reader = asyncio.create_task(drain())
        try:
            for n in (1, 2):
                while ui.running() and not asked(ui, "want_card", n):
                    await asyncio.sleep(0.1)
                for k in range(6):
                    if not ui.running() or made() >= n:
                        break
                    await c.send(type="say", text=f"w7 cards driver {n}.{k}")
                    await asyncio.sleep(0.7)
            while ui.running() and not asked(ui, "want_freeze"):
                await asyncio.sleep(0.1)
        finally:
            reader.cancel()
            with contextlib.suppress(BaseException):
                await reader


def take_shots(run: IosRun, ui: UiTest, folder: Path) -> None:
    """A picture of the simulator's screen for each `shot` the UI test reports, while it holds still."""
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    while ui.running():
        rows = [row for k, row in list(ui.checks) if k == "shot"]
        for row in rows[done:]:
            quiet_simctl("io", run.sim.udid, "screenshot", str(folder / f"w7-phone-{row['name']}.png"), timeout=10)
            done += 1
        time.sleep(0.1)


# --- the verdict ----------------------------------------------------------------------------------------------------

def same(a: list[float], b: list[float]) -> bool:
    return len(a) == len(b) == 4 and all(abs(x - y) <= SLACK for x, y in zip(a, b, strict=True))


def hm(iso: str) -> str:
    return time.strftime("%H:%M", time.localtime(ts(iso)))


def parts_of(row: dict) -> dict[str, dict]:
    return {p["id"]: p for p in row["parts"]}


def judge_mini(ui, people: dict[str, dict]) -> list[str]:
    """(w13) The person cards in the feed (head, status, name, in view) and ✕ then UNDO on Tobias's; w7's tiles are
    gone (W12 Settings, "What changes for him", 2: no small cards)."""
    problems: list[str] = []
    away, before = ui.need("away", "Tobias's card"), ui.need("before", "Mara's card")
    at = hm(people[AWAY]["emitted_at"])
    got = (away["name"], away["head"], away["status"], away["time"], away["in_view"])
    want = ("Tobias Renwick", f"Person · {at}", "not coming", "<none>", people[AWAY]["id"])
    if got != want:
        problems.append(f"Tobias's card in the feed read (name, head, status, `.time`, card in view) {got}; "
                        f"want {want}")
    if not away["close"]:
        problems.append("Tobias's card has no ✕ (`person.<slug>.close`)")
    closed, undone = ui.need("closed_away", "✕ on Tobias's card"), ui.need("undone", "UNDO")
    if not closed["gone"] or not closed["undo"]:
        problems.append(f"✕ on Tobias's card: {closed}; want it out of the feed and `feed.undo` showing")
    if not undone["back"] or undone["in_view"] != people[AWAY]["id"]:
        problems.append(f"UNDO after ✕: {undone}; want Tobias's card back and in view")
    at = hm(people[MARA]["emitted_at"])
    got = (before["name"], before["head"], before["status"], before["in_view"])
    want = ("Mara Quillfeather", f"Person · {at}", "<none>", people[MARA]["id"])
    if got != want:
        problems.append(f"Mara's card in the feed read (name, head, status, card in view) {got}; want {want} (no "
                        "status: the file has none)")
    return problems


def judge_full(ui, people: dict[str, dict], plain: list[dict]) -> list[str]:
    problems: list[str] = []
    rows = {k: ui.need(k, "a card open in full") for k in ("full_away", "full_person", "full_card")}
    ids = {"full_away": people[AWAY]["id"], "full_person": people[MARA]["id"], "full_card": plain[0]["id"]}
    for key, row in rows.items():
        p = parts_of(row)
        if p.get("full.card", {}).get("value") != ids[key]:
            problems.append(f"{key}: `full.card` is valued {p.get('full.card', {}).get('value')!r}; want {ids[key]!r}")
        state, card, screen = row["state_frame"], row["card_frame"], row["screen"]
        if len(card) != 4 or card[1] > PAGE_TOP_MAX or card[0] > SLACK or card[2] < screen[0] - SLACK \
                or card[1] + card[3] < screen[1] - 40:
            problems.append(f"{key}: the page {card} does not cover the screen {screen} under the status bar")
        if state:
            problems.append(f"{key}: the top line's state (`record.state` {state}) is still there under the page")
        if row["under"]:
            problems.append(f"{key}: what it covers is still there to VoiceOver: {row['under'][:6]}")

    mara = parts_of(rows["full_person"])
    want = {"full.name": "Mara Quillfeather", "full.listed_as": "Director, Shared Memory Lab",
            "full.one_line": PEOPLE["people"][1]["one_line"], "full.lately": LATELY,
            "full.opener.0": OPENERS[0], "full.opener.1": OPENERS[1], "full.heard": f"“{MARA_LINE}”"}
    for part, text in want.items():
        if mara.get(part, {}).get("label") != text:
            problems.append(f"Mara in full: `{part}` reads {mara.get(part, {}).get('label')!r}; want {text!r}")
    holds = {"full.talk.0": ["SAT 11:40 AM TO 12:10 PM · STAGE 2", "Shared memory", TALKS[0]["description"]],
             "full.talk.1": ["SUN 2:10 PM TO 2:40 PM · STAGE 1", "Forgetting on purpose"],
             "full.site_profile": ["Founder, Shared Memory Lab", *ABOUT], "full.dossier": DOSSIER_SHOWN}
    for part, texts in holds.items():
        label = mara.get(part, {}).get("label", "")
        missing = [t for t in texts if t not in label]
        if missing:
            problems.append(f"Mara in full: `{part}` reads {label!r}, without {missing}")
    if mara.get("full.dossier", {}).get("value") != "shown" or any(
            x in mara.get("full.dossier", {}).get("label", "") for x in ("[", "**", "Source", PRIVATE)):
        problems.append(f"Mara's dossier opening: {mara.get('full.dossier')}")
    links = [i for i in mara if i.startswith("full.link.")]
    if len(links) != LINKS:
        problems.append(f"Mara in full shows the links {links}; want {LINKS}")
    if "full.status" in mara:
        problems.append("Mara in full shows a status; the file has none")
    photo, name = rows["full_person"]["photo_frame"], rows["full_person"]["name_frame"]
    if len(photo) != 4 or abs(photo[2] - PHOTO_SIDE) > SLACK or abs(photo[3] - PHOTO_SIDE) > SLACK:
        problems.append(f"Mara's photo on her page is {photo}; want {PHOTO_SIDE} x {PHOTO_SIDE} pt")
    elif len(name) != 4 or name[0] < photo[0] + photo[2] - SLACK \
            or not photo[1] - SLACK <= name[1] < photo[1] + photo[3]:
        problems.append(f"Mara's name on her page {name} is not beside her photo {photo}")

    away = parts_of(rows["full_away"])
    said = [away.get(part, {}).get("label") for part in ("full.status", "full.status_note")]
    if said != ["not coming", NOTE]:
        problems.append(f"Tobias in full: status {away.get('full.status')}, note {away.get('full.status_note')}")
    extra = [i for i in away if i.startswith(("full.talk", "full.site_profile", "full.lately", "full.dossier",
                                              "full.link", "full.opener", "full.photo", "full.listed_as"))]
    if extra:
        problems.append(f"Tobias in full shows {extra}, which the file has nothing for")

    text = parts_of(rows["full_card"]).get("full.text", {}).get("label")
    before = [p["label"] for p in rows["full_card"]["parts"] if p["id"] == "full.before"]
    if text != plain[0]["text"] or before != [t for _, _, t in TURNS]:
        problems.append(f"the plain card in full: text {text!r}, lines before it {before}")

    a, b = ui.need("before", "the screen before"), ui.need("after", "the screen after")
    moved = [k for k in ("in_view", "people", "cards", "latest") if a[k] != b[k]]
    if moved or a["full"] or b["full"] or not same(a["card_frame"], b["card_frame"]):
        problems.append(f"closing did not return to the same screen ({moved} changed): before {a}, after {b}")
    return problems


def judge_feedback(ui, d: Path, people: dict[str, dict], plain: list[dict], outage: list[float]) -> list[str]:
    """`outage`: when the server was frozen, killed and started again."""
    problems: list[str] = []
    mara, away, first, second = people[MARA]["id"], people[AWAY]["id"], plain[0]["id"], plain[1]["id"]
    frozen, killed, back = outage
    want = {"sent": (mara, "sent", "Sent: Like · Excellent"), "locked": (mara, "sent", "Sent: Like · Excellent"),
            "full_sent": (mara, "sent", "Sent: Like · Excellent"), "choosing": (first, "choosing", None),
            "side_sent": (first, "sent", "Sent: Like"),
            "unanswered": (second, "sending", "Not sent yet: no answer from the server"),
            "unsent": (second, "sending", None), "unsent_full": (away, "sending", None),
            "resent": (second, "sent", "Sent: Don't like · Too basic"),
            "resent_full": (away, "sent", "Sent: Like · Useful")}
    for key, (card, state, line) in want.items():
        row = ui.need(key, "the feedback's line")
        if row["card"] != card or row["state"] != state or (line is not None and row["line"] != line) \
                or row["copies"] != 1:
            problems.append(f"{key}: on {row['card']}, {row['state']!r} {row['line']!r} ({row['copies']} on screen); "
                            f"want on {card}, {state!r} {line!r}, once")
    for key in ("unsent", "unsent_full"):
        if not ui.need(key, "")["line"].startswith("Not sent yet: no link"):
            problems.append(f"{key}: with no link the line read {ui.need(key, '')['line']!r}")
    for key in ("sent", "locked", "full_sent"):
        on = sorted(k for k, v in ui.need(key, "")["values"].items() if v == "on")
        if on != ["excellent", "like"]:
            problems.append(f"{key}: the keys on are {on}; want like and excellent")
    closed = ui.need("closed", "✕ on the first card")
    if not closed["gone"] or closed["opened"] or not closed["undo"]:
        problems.append(f"✕ on {first}: {closed}; want it out of the feed, nothing opened, and `feed.undo` showing")

    reacts = [e for e in events(d, "react") if e.get("via") == "phone"]
    got = [(e.get("target_id"), e.get("verdict")) for e in reacts]
    if got != [(mara, "excellent"), (first, "like"), (second, "too_basic"), (away, "useful")] \
            or len(reacts) != len(events(d, "react")):
        return problems + [f"the server's reacts: {got}; want excellent on {mara}, like on {first}, too_basic on "
                           f"{second}, useful on {away}, each once"]
    if len({e.get("ref") for e in reacts if e.get("ref")}) != 4:
        problems.append(f"each react needs a ref of its own: {[e.get('ref') for e in reacts]}")
    taps = {(t["card"], t["verdict"]): t for t in ui.all("tap")}
    tap = taps[(mara, "excellent")]
    if not ts(tap["start"]) - 0.05 <= ts(reacts[0]["at"]) <= ts(tap["end"]) + REACT_S:
        problems.append(f"excellent was logged at {reacts[0]['at']}; its tap ran {tap['start']} to {tap['end']}")
    tap = taps[(first, "like")]
    if not ts(tap["start"]) + SEND_PAUSE_S - 0.1 <= ts(reacts[1]["at"]) <= ts(tap["end"]) + SEND_PAUSE_S + REACT_S:
        problems.append(f"the like alone was logged at {reacts[1]['at']}; its tap ran {tap['start']} to {tap['end']} "
                        f"and the pause is {SEND_PAUSE_S:g} s")
    for what, e, lo, hi in (((second, "too_basic"), reacts[2], frozen, killed), ((away, "useful"), reacts[3], killed,
                                                                                  back)):
        if not lo < ts(taps[what]["start"]) < hi or ts(e["at"]) < back:
            problems.append(f"{what[1]} was tapped at {taps[what]['start']} and logged at {e['at']}; the server was "
                            f"frozen at {frozen:.3f}, killed at {killed:.3f} and back at {back:.3f}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="write pictures of the simulator's screen here")
    args = parser.parse_args()
    with IosRun(CHECK) as run:
        clip, ref, files = write_inputs(run)
        home = run.home("personal")
        env = check_env(home, extra=files)
        serve = ("--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1")
        outage: list[float] = []        # when the server was frozen, killed, and started again
        held: list[int] = []            # phone reacts on disk before it was started again

        with server(env, *serve) as srv:
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])

            def during(ui: UiTest) -> None:
                if args.shots:
                    threading.Thread(target=take_shots, args=(run, ui, args.shots.expanduser()), daemon=True).start()
                d = wait_session(home, 150, ui.running)
                if d is None:
                    return
                asyncio.run(make_cards(srv["ws"], d, ui))
                if not ui.running():
                    return
                srv["proc"].send_signal(signal.SIGSTOP)
                outage.append(time.time())
                try:
                    while ui.running() and not asked(ui, "want_outage"):
                        time.sleep(0.1)
                finally:
                    srv["proc"].kill()  # as a crash: the session stays open on disk
                    srv["proc"].wait(10)
                outage.append(time.time())
                while ui.running() and not asked(ui, "want_server"):
                    time.sleep(0.1)
                held.append(len(events(d, "react")))
                outage.append(time.time())
                with server(env, *serve, "--port", str(port)):
                    while ui.running():
                        time.sleep(0.2)

            ui = run.ui_test("W7Cards", "testTheCardHeCanOpen",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk", FAMILIAR_SEND_PAUSE=SEND_PAUSE_S,
                                     CHECK_AWAY=AWAY, CHECK_PERSON=MARA, CHECK_SEND_PAUSE=SEND_PAUSE_S,
                                     CHECK_SHOT_PAUSE=1.5 if args.shots else 0, FAMILIAR_CLOCK=CLOCK,
                                     CHECK_APP_TZ=TALK_ZONE),
                             timeout=210, during=during)
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        d = find_session(home)
        if d is None or session_meta(d).get("stopped_at") is None:
            fail("the server holds no finished session")
        cards = read_jsonl(d / "cards.jsonl")
        people = {c["person"]["slug"]: c for c in cards if c.get("kind") == "person"}
        plain = [c for c in cards if c.get("kind") != "person"]
        if [c["person"]["slug"] for c in cards if c.get("kind") == "person"] != [AWAY, MARA] or len(plain) != 2:
            fail(f"the server made the cards {[(c['kind'], c['text'][:40]) for c in cards]}; want Tobias, Mara and "
                 "two more")
        if len(outage) != 3 or held != [2]:
            fail(f"the outage: {outage}, phone reacts on disk before the restart {held}; want two (neither of the "
                 "last two)")
        problems = (judge_mini(ui, people) + judge_full(ui, people, plain)
                    + judge_feedback(ui, d, people, plain, outage))
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed("W7 cards: cards in the feed led by the name, their head `Person · HH:MM` (and `not coming`), closed by ✕ "
           "and back by UNDO; a card in the feed opens a page over the whole screen with everything the people file "
           "holds, the photo 96 pt beside the name and the dossier's opening, and closes to the same card in view; "
           "like then excellent went once (Sent: Like · Excellent, "
           f"keys locked), a like alone after {SEND_PAUSE_S:g} s; with the server frozen the card said no answer, "
           "killed, no link; after its restart the react sent into the frozen server and the one tapped on a page "
           "with no link were each recorded exactly once, and only then did both cards say Sent")


if __name__ == "__main__":
    main()
