"""W16 Chat Offer: a line the agent would say in answer to one he typed on a page shows on that page (Atin, Dec 3, 10:07
AM: "when you say say it, I don't see tap say it"; the line had waited on the stage under the page, unseen). Since
Dec 5 (Atin: Familiar never speaks through the phone) it is an ordinary answer card carrying `would_say: true`: no
offer, no SAY IT, nothing to run out, nothing voiced. So SAY IT and its stage path, the bar's `ASK WAITING · CLOSE`
tag, the offer running out unsaid (with its second session) and (F61) SAY OUT LOUD on a card under FAMILIAR_SAY_CARDS
are no longer proved here.

One casual session on `serve --stt off --listener fake` with FAMILIAR_FAKE_ANSWER=1 (a line that opens "Say out
loud:" is answered at once by its words, the line it would say, carrying the line's `ref`; any other line by an answer
card). The UI test is `checks/ios/W16ChatOffer.swift`: from CHAT's page, BEFORE lines, each answered (a conversation
longer than the page), then LINE.

1. The line to say shows in the page's conversation, after the last answer: `chat.message.<n>`, labelled with its
   words, value `listener`, whole between the page's bar and its box (the page moved to it), and so with the keyboard
   up (the box above the keyboard). No `chat.offer.<n>`, no `proposal.` element, no SAY OUT LOUD, no `full.asks`.
2. It is the server's card for that line: kind answer, `would_say`, the line's `ref`.
3. It is still there, hittable, HOLD_S after it showed.
4. A line to say that answers no line on the page (the check's viewer sends ROOM_LINE with no `ref`) is a card with
   `would_say` too: the page's bar shows no `full.asks` for it, the feed shows it as `card.<id>` with its words, with
   no SAY OUT LOUD there (`card.<id>.say`) or on its page (`full.say`).
5. The server sends no proposal and no `speak` (proposals.jsonl stays empty), and the app's speech log holds no
   utterance (FAMILIAR_SPEECH=silent).

`--shots DIR` keeps the UI test's screens (`w16-*.png`, by `simctl io screenshot`) in DIR.

Run: `checks/on_atlas.sh w16_chat_offer.py [--shots DIR]`. Budget: about 90 s plus the build.
"""
import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiTest, app_env, events, find_session, local, session_meta, ts
from lib import Client, check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w16_chat_offer.py"
WORDS = "the tide table posted at the harbour office is wrong by an hour today"
LINE = f"Say out loud: {WORDS}"
ROOM_WORDS = "the ferry to the island leaves from the north pier at noon all this week"
ROOM_LINE = f"Say out loud: {ROOM_WORDS}"
BEFORE = 5      # the fake adds a feed card on every third trigger: LINE (the sixth) brings one, ROOM_LINE none
HOLD_S = 22.0
SPEECH_LOG = "Library/Application Support/Familiar/speech.jsonl"


async def drive(run: IosRun, ui: UiTest, home: Path, ws: str, folder: Path | None) -> None:
    """While the UI test runs: each `shot` it reports, taken from the simulator into `folder` (when given); on
    `room_line`, ROOM_LINE sent once by a viewer of the session, with no `ref` (a line of no page of his)."""
    taken, sent = 0, False
    while ui.running():
        rows = list(ui.checks)
        shots = [row for key, row in rows if key == "shot"]
        for row in shots[taken:]:
            if folder is not None:
                out = folder / f"{row['name']}.png"
                cp = await asyncio.to_thread(subprocess.run, ["xcrun", "simctl", "io", run.sim.udid, "screenshot",
                                                              str(out)], capture_output=True, text=True, timeout=30)
                print(f"  screen {out}: {'kept' if cp.returncode == 0 else cp.stderr.strip()[-200:]}", flush=True)
        taken = len(shots)
        if not sent and any(key == "room_line" for key, _ in rows):
            sent = True
            d = find_session(home)
            if d is not None:
                sid = json.loads((d / "session.json").read_text())["session_id"]
                async with Client(ws) as c:
                    await c.send(type="watch", session_id=sid)
                    await c.next(timeout=5)
                    await c.send(type="say", text=ROOM_LINE)
                    await asyncio.sleep(1.0)
                print(f"  viewer sent {ROOM_LINE!r} to {sid}", flush=True)
        await asyncio.sleep(0.1)


def card_of(d: Path, text: str) -> dict:
    rows = [c for c in read_jsonl(d / "cards.jsonl") if c.get("text") == text]
    if len(rows) != 1:
        fail(f"want one card {text!r}; cards.jsonl: {read_jsonl(d / 'cards.jsonl')}")
    return rows[0]


def on_the_page(run: IosRun, clip: Path, folder: Path | None) -> str:
    home = run.home("offer")
    env = check_env(home, extra={"FAMILIAR_FAKE_ANSWER": "1"})
    with server(env, "--stt", "off", "--listener", "fake", "--host", "127.0.0.1") as srv:
        ui = run.ui_test("W16ChatOffer", "testLineToSayShowsOnThePage",
                         app_env(srv["ws"], clip, CHECK_LINE=LINE, CHECK_HOLD=HOLD_S, CHECK_BEFORE=BEFORE,
                                 CHECK_ROOM_WORDS=ROOM_WORDS),
                         timeout=240, during=lambda t: asyncio.run(drive(run, t, home, srv["ws"], folder)))
    if not ui.ok:
        fail(f"the line to say on the page: {ui.why()}")
    d = find_session(home)
    if d is None:
        fail("the server holds no session")
    if session_meta(d).get("mode") != "casual":
        fail(f"the session is {session_meta(d).get('mode')!r}; with no FAMILIAR_MODE it is casual")

    # 1. On the page, where he is, after a conversation longer than the page; whole and in view.
    if len(ui.all("before")) != BEFORE:
        fail(f"{len(ui.all('before'))} lines went before the line to say; want {BEFORE}")
    seen, key = ui.need("line_seen", "the line on the page"), ui.need("line_place", "the line's place")
    typing = ui.need("line_place_typing", "the line's place with the keyboard up")
    if seen["slot"] != f"chat.message.{2 * BEFORE + 1}" or seen["label"] != WORDS or seen["value"] != "listener":
        fail(f"the line on the page: {seen}; want message {2 * BEFORE + 1}, the listener's, labelled {WORDS!r}")
    if not seen["page"]:
        fail("the page (`full.card`) was gone when the line showed")
    if seen["asks"] or seen["offers"] or seen["proposals"] or seen["say"]:
        fail(f"the line came as an offer or with a key to say it: {seen}")
    for name, k in (("keyboard down", key), ("keyboard up", typing)):
        if not k["hittable"] or k["y"] < k["bar"] or k["box"] < 0 or k["y"] + k["h"] > k["box"]:
            fail(f"{name}: the line is not whole between the page's bar ({k['bar']}) and its box ({k['box']}): {k}")
    if typing.get("keyboard", -1) >= 0 and typing["box"] > typing["keyboard"]:
        fail(f"with the keyboard up the box is under the keyboard: {typing}")

    # 2. The server's card for his line.
    says = [e for e in events(d, "say") if e.get("text") == LINE]
    card = card_of(d, WORDS)
    if len(says) != 1 or card.get("kind") != "answer" or card.get("would_say") is not True:
        fail(f"want one `say` of the line and an answer card with would_say; says {says}, card {card}")
    if card.get("ref") != says[0].get("ref"):
        fail(f"the card is not the answer to his line (ref {says[0].get('ref')!r}): {card}")

    # 3. Still there well after.
    held = ui.need("held", "the line after the hold")
    if not held["exists"] or not held["hittable"]:
        fail(f"the line was gone {HOLD_S:.0f} s after it showed: {held}")

    # 4. A line to say of no page of his: a card in the feed, with nothing to say it.
    room = card_of(d, ROOM_WORDS)
    if room.get("kind") != "answer" or room.get("would_say") is not True or "ref" in room:
        fail(f"the viewer's line (sent with no ref) did not bring an answer card with would_say and no ref: {room}")
    bar, feed = ui.need("room_bar", "the page's bar"), ui.need("room_feed", "the card in the feed")
    page = ui.need("room_page", "the card's page")
    if bar["asks"] or bar["proposals"]:
        fail(f"the page's bar asked for it: {bar}")
    if feed["card"] != room["id"] or feed["label"] != ROOM_WORDS or feed["proposals"] or feed["say"]:
        fail(f"the feed does not show {room['id']} as a plain card: {feed}")
    if page["label"] != ROOM_WORDS or page["say"] or page["asks"]:
        fail(f"{room['id']}'s page offers to say it: {page}")

    # 5. Nothing offered, nothing spoken.
    offered = read_jsonl(d / "proposals.jsonl")
    spoke = [e for e in events(d) if e.get("kind") in ("speak", "spoken", "proposal_closed", "react")]
    if offered or spoke:
        fail(f"something was offered, spoken or reacted to: proposals {offered}, events {spoke}")
    log = run.sim.data_container() / SPEECH_LOG
    since = ui.at("launching")
    voiced = [r for r in (read_jsonl(log) if log.exists() else []) if ts(r["started_at"]) >= since - 0.05]
    if voiced:
        fail(f"the phone voiced something: {voiced}")
    print(f"{d.name}: {card['id']} on the page {local(ts(seen['at']))[11:23]} after {BEFORE} answers, y {key['y']:.0f} "
          f"to {key['y'] + key['h']:.0f} (bar {key['bar']:.0f}, box {key['box']:.0f}); keyboard up y {typing['y']:.0f} "
          f"(box {typing['box']:.0f}, keyboard {typing.get('keyboard', -1):.0f}); the room's {room['id']} a card")
    return (f"on the page after {BEFORE} answers as {card['id']}, an answer with would_say, whole in view with the "
            f"keyboard up too and still there after {HOLD_S:.0f} s; a line to say of no page of his is a card in the "
            f"feed; nothing offered or spoken")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="a folder to keep the UI test's screens in")
    folder = parser.parse_args().shots
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w16-clip.wav", 180)        # a tone: speech-to-text is off
        page = on_the_page(run, clip, folder)
        print(run.summary())
    passed(f"a line to say answering one typed on a page: {page}")


if __name__ == "__main__":
    main()
