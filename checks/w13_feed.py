"""W13 Feed: Familiar 0.8's live screen as W12 Settings' spec draws it (docs/research/w12-settings.md on
w12/settings-spec), driven on a simulator against a real server.

Two personal sessions in talk mode, one after the other, on `serve --stt script:<ref> --listener fake` with
FAMILIAR_FAKE_ANSWER=1: every typed line is answered at once by an `answer` card carrying the line's `ref`, every third
also makes a `comment` card, and MORE answers "fake more: <first 6 words>". The UI test (`checks/ios/W13Feed.swift`):

1. The top line: the recording key is centred on the screen, its touch area 72 x 40, reads Recording/on, and the
   day's time counts; a tap pauses (Paused/off, `record.state` off, the time stands still, CHAT off); a second tap
   records again.
2. CHAT on the listening page opens a page of its own over the whole screen (the Menu key out of the tree, the
   recording key centred in its bar), the keyboard up. Three questions: each is answered in the page's conversation,
   his first words became his own card (`card.y1`), and the third trigger's comment card arrived under the page
   without moving the feed. One tap on the page's recording key goes off the record: PAUSED, the keyboard down, the
   box off, the page open; a second comes back with the box on and the keyboard still down.
3. After CLOSE the feed is on his card and LATEST reads `1 new`; LATEST takes it to the comment card; its page shows
   MORE (`fake more: fake card 1`).
4. ✕ takes the card out (the next earlier one in view) and UNDO puts it back in view.
5. The Menu: its last line names the app version (the label comes from ios/project.yml) and GregorOvich, and the
   link; Tech opens in its place with ← MENU;
   SIDEWAYS (in New card settings since Dec 6) turns the feed into pages (a swipe moves one card); END SESSION
   ends the session. *(Dec 3, 8:35 AM)* It is
   a sheet over the whole screen (spec 731fcb0): a double tap on the menu key leaves it open, and one on its ✕ CLOSE
   leaves it closed; it covers the top line,
   what it hears, the feed and CHAT, none of them touchable or in the tree; its bar is a card page's (the white
   ✕ CLOSE, 118 x 40, where the menu key was; the recording key centred, 72 x 56; SINCE <time>); *(Atin, Dec 6)*
   Schedule,
   People, Transcript and Tech are four square tiles in one row under the bar, its link rows (identifier
   `<name>.open`) 48 pt each, one under the other under two settings, and END SESSION a 64 pt key in the right half
   of the last row, beside TALK WITH; one tap
   goes off the record and back with the sheet open, framed in stripes while off; a flick up on it
   closes it, one that starts on the STAYS ON cell too, which takes no tap. Tech opens in the same sheet with ← MENU in
   ✕ CLOSE's place and TECH · $ at the right, and a flick up on its bar closes it, one that starts on ← MENU too,
   without the Menu coming back. The start screen's menu key opens the same sheet (settings and the last line, over
   START).
6. Start again: the day's cards are still there, the newest in view under `SESSION ENDED <t> · NEW SESSION <t>`. A
   question on the earlier card goes to the new session with that card as its subject (`say.about`); this session's
   new card sits above the line and the earlier session's cards below it.

The server's files say the same: each typed line has its ref, its answer carries it, the questions on the earlier card
name it in `about`, MORE was asked once for the comment card and stored, and both sessions stopped.

Run: `checks/on_atlas.sh w13_feed.py [--shots DIR]` (`--shots`: pictures of the simulator's screen at seven moments,
written to DIR on Atlas). Budget: about 150 s plus the build.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, app_env, events, quiet_simctl, session_meta
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w13_feed.py"


def app_label() -> str:
    """The Menu's label, `FAMILIAR <marketing> (<build>)`, read from ios/project.yml so a bump never breaks it."""
    text = (Path(__file__).resolve().parent.parent / "ios" / "project.yml").read_text()
    found = [re.search(rf'^\s*{key}:\s*"?([^"\s#]+)"?', text, re.M) for key in
             ("MARKETING_VERSION", "CURRENT_PROJECT_VERSION")]
    if not all(found):
        raise SystemExit("w13_feed: MARKETING_VERSION or CURRENT_PROJECT_VERSION missing from ios/project.yml")
    return f"FAMILIAR {found[0].group(1)} ({found[1].group(1)})"


APP_LABEL = app_label()
SLACK = 1.0
TURNS = [(1.0, 3.0, "Welcome back to the tide session."), (3.5, 6.0, "The tables were wrong all summer.")]
QUESTIONS = ["Where is the tide table from", "Who wrote the tables", "When were they wrong",
             "What was the first card about", "And the second", "And the third one"]


def sessions(home: Path) -> list[Path]:
    found = [p.parent for p in home.glob("*/sessions/*/*/session.json")]
    return sorted(found, key=lambda d: session_meta(d).get("started_at") or "")


def judge(ui, dirs: list[Path]) -> list[str]:
    p: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            p.append(what)

    on1, on2 = ui.need("rec_on_1", "the top line"), ui.need("rec_on_2", "the top line")
    off1, off2, back = ui.need("rec_off_1", "paused"), ui.need("rec_off_2", "paused"), ui.need("rec_back", "back on")
    width = on1["screen"][0]
    f = on1["toggle_frame"]
    want(len(f) == 4 and abs(f[0] + f[2] / 2 - width / 2) <= SLACK and f[2] >= 72 and f[3] >= 40,
         f"the recording key {f} is not centred on the {width:g} pt screen with a touch area of 72 x 40")
    want((on1["toggle"], on1["toggle_label"], on1["state"]) == ("on", "Recording", "on"),
         f"on the record the top line read {on1['toggle']}/{on1['toggle_label']}/{on1['state']}")
    want(int(on2["time"] or 0) > int(on1["time"] or 0),
         f"the day's time did not count: {on1['time']} then {on2['time']}")
    want((off1["toggle"], off1["toggle_label"], off1["state"]) == ("off", "Paused", "off"),
         f"paused, the top line read {off1['toggle']}/{off1['toggle_label']}/{off1['state']}")
    want(off1["time"] == off2["time"], f"paused, the time moved: {off1['time']} then {off2['time']}")
    want(off1["chat_enabled"] is False, "off the record CHAT was not off")
    want((back["toggle"], back["chat_enabled"]) == ("on", True), f"a second tap left {back['toggle']}")

    new = ui.need("page_new", "CHAT on the listening page")
    pf = new["toggle_frame"]
    want((new["page"], new["menu_in_tree"]) == ("new", False),
         f"CHAT on the listening page: page {new['page']!r}, the Menu key in the tree {new['menu_in_tree']}")
    want(len(pf) == 4 and abs(pf[0] + pf[2] / 2 - width / 2) <= SLACK and pf[2] >= 72 and pf[3] >= 56,
         f"on the page the recording key {pf} is not centred in the bar with a touch area of 72 x 56")
    paused, resumed = ui.need("page_paused", "off the record from the page"), ui.need("page_resumed", "back on")
    want(paused["keyboard_before"] and not paused["keyboard"] and paused["page"] == "y1"
         and paused["kind"].upper() == "PAUSED" and paused["field_enabled"] is False,
         f"off the record from the page: {paused}")
    want(resumed["page"] == "y1" and resumed["field_enabled"] is True and not resumed["keyboard"],
         f"back on the record on the page: {resumed}")
    for key in ("page_new", "page_answered"):
        close = ui.need(key, "the page's CLOSE")["close"]
        fr = close.get("frame") or []
        want(len(fr) == 4 and fr[1] >= on1["toggle_frame"][1] - 20 and close.get("luminance", -1) >= 200,
             f"{key}: CLOSE is not drawn at the top of the page (frame {fr}, luminance {close.get('luminance')})")
    for n, key in enumerate(("ask_1", "ask_2", "ask_3", "ask_4", "ask_5", "ask_6")):
        row = ui.need(key, "a question on a page")
        words = " ".join(QUESTIONS[n].split()[:8])
        want(row["answered"] and row["answer"] == f"fake answer: {words}" and row["you"] == "you",
             f"{key}: answered {row['answered']}, answer {row['answer']!r}")
        want(row["keyboard_up"] or n not in (0, 3), f"{key}: the keyboard was not up when the page opened")
    first = ui.need("ask_1", "")["page"]
    want(first == "y1", f"his first words did not become card y1: {first}")

    s1, s2 = dirs
    cards1 = read_jsonl(s1 / "cards.jsonl")
    comments1 = [c for c in cards1 if c.get("kind") == "comment"]
    answers1 = [c for c in cards1 if c.get("kind") == "answer"]
    if len(comments1) != 1 or len(answers1) != 3:
        return p + [f"session 1 made {[(c['id'], c['kind']) for c in cards1]}; want three answers and a comment"]
    comment = comments1[0]["id"]
    says1 = events(s1, "say")
    want([e.get("text") for e in says1] == QUESTIONS[:3] and all(e.get("ref") for e in says1)
         and [a.get("ref") for a in answers1] == [e.get("ref") for e in says1],
         f"session 1's says {[(e.get('text'), e.get('ref')) for e in says1]} and answers' refs "
         f"{[a.get('ref') for a in answers1]}")
    want("about" not in says1[0] and all(e.get("about", {}).get("id") == "y1" and e["about"].get("kind") == "chat"
                                         for e in says1[1:]),
         f"the first question (the listening page) has no `about` and the next two name his card y1: "
         f"{[e.get('about') for e in says1]}")

    after = ui.need("after_page", "the feed after the page")
    want((after["feed"], after["latest"], after["latest_label"]) == ("y1", "1", "1 new"),
         f"after CLOSE the feed was on {after['feed']!r} with LATEST {after['latest']!r} {after['latest_label']!r}")
    want(after["own_head"].startswith("Chat · "), f"his card's head read {after['own_head']!r}")
    want(after["own_thread"] == f"GregorOvich · 3 replies · fake answer: {QUESTIONS[2]}",
         f"his card's conversation line read {after['own_thread']!r}")
    want(set(after["cards"]) == {"y1", comment}, f"the feed held {after['cards']}; want y1 and {comment} only")

    newest = ui.need("newest", "LATEST")
    want((newest["feed"], newest["text"], newest["latest_gone"]) == (comment, "fake card 1", True)
         and newest["head"].startswith("Comment · "),
         f"LATEST went to {newest['feed']!r} ({newest['head']!r}, {newest['text']!r}, "
         f"key gone {newest['latest_gone']})")
    more = ui.need("more", "MORE")
    want((more["here"], more["more"], more["page"]) == (True, "fake more: fake card 1", comment),
         f"MORE on the comment's page: {more}")
    stored = read_jsonl(s1 / "more.jsonl")
    want([(r.get("id"), r.get("text")) for r in stored] == [(comment, "fake more: fake card 1")],
         f"session 1's more.jsonl: {stored}")

    closed, undone = ui.need("closed", "close"), ui.need("undone", "undo")
    want((closed["feed"], closed["undo"], comment in closed["cards"]) == ("y1", True, False),
         f"after ✕ the feed was on {closed['feed']!r}, UNDO {closed['undo']}, cards {closed['cards']}")
    want(undone["feed"] == comment and comment in undone["cards"], f"after UNDO: {undone}")

    menu, tech = ui.need("menu", "the Menu"), ui.need("tech", "Tech from the Menu")
    want(menu["version"] == f"{APP_LABEL} · GREGOROVICH"
         and menu["server"].endswith("· LINK LIVE") and menu["end"] and menu["screen_auto"] == "on",
         f"the Menu read {menu}")
    p.extend(judge_sheet(ui, on1))
    want(tech["back"] and not tech["close"] and tech["menu_value"] == "" and tech["cards_row"] == "VERTICAL",
         f"Tech from the Menu: ← MENU {tech['back']}, ✕ CLOSE {tech['close']} (want none: ← MENU in its place), "
         f"the menu key {tech['menu_value']!r} (want none: under the sheet), Cards row {tech['cards_row']!r}")
    side, swipe = ui.need("sideways", "SIDEWAYS"), ui.need("sideways_swipe", "a swipe")
    fr = side["frame"]
    want(side["feed"] == comment and len(fr) == 4 and abs(fr[0] - 12) <= SLACK and abs(fr[2] - (width - 24)) <= SLACK,
         f"sideways the card in view was {side['feed']!r} at {fr}")
    want(ui.need("sideways_set", "")["help"] == "One at a time, newest first",
         "the Cards row's line (in New card settings) did not follow")
    double = ui.need("close_double", "a double tap on ✕ CLOSE")
    spot = double.get("spot") or []
    want(len(spot) == 4 and spot[2] > 0 and spot[3] > 0,
         f"the control failed: ✕ CLOSE and the menu key under it do not overlap ({spot})")
    want(double["menu_view"] is False,
         f"a double tap on ✕ CLOSE at {spot}, over the menu key, opened the Menu again (the key takes no tap for "
         "0.3 s after a close)")
    want(swipe["feed"] == "y1", f"a swipe sideways went to {swipe['feed']!r}, not the next earlier card y1")
    want(ui.need("ended", "End from the Menu")["start"] is True, "End from the Menu did not reach the start screen")

    sid1 = session_meta(s1)["session_id"]
    day = ui.need("day", "the second session's start")
    want(day["feed"] == f"{sid1}/{comment}", f"after Start the feed was on {day['feed']!r}; want {sid1}/{comment}")
    want(day["mark"].startswith("SESSION ENDED ") and " · NEW SESSION " in day["mark"],
         f"the line between sessions read {day['mark']!r}")
    want(set(day["earlier"]) == {f"earlier.{sid1}.{comment}", f"earlier.{sid1}.y1"},
         f"the earlier session's cards: {day['earlier']}")
    page = ui.need("page_earlier", "the earlier card's page")
    want((page["page"], page["more"]) == (comment, "here"), f"the earlier card's page: {page}")

    cards2 = read_jsonl(s2 / "cards.jsonl")
    comments2 = [c for c in cards2 if c.get("kind") == "comment"]
    says2 = events(s2, "say")
    want([e.get("text") for e in says2] == QUESTIONS[3:]
         and all(e.get("about", {}).get("id") == comment and e["about"].get("kind") == "comment"
                 and e["about"].get("text") == "fake card 1" for e in says2),
         f"session 2's says: {[(e.get('text'), e.get('about')) for e in says2]}")
    two = ui.need("two_sessions", "both sessions' cards")
    if len(comments2) != 1:
        return p + [f"session 2 made {[(c['id'], c['kind']) for c in cards2]}; want one comment"]
    c2 = comments2[0]["id"]
    want(two["feed"] == c2, f"LATEST in session 2 went to {two['feed']!r}, not {c2}")
    want(two["order"] == [f"card.{c2}", "session.mark", f"earlier.{sid1}.{comment}", f"earlier.{sid1}.y1"],
         f"the feed's order: {two['order']}")
    ys = [two["new_frame"][1] if two["new_frame"] else -1, two["mark_frame"][1] if two["mark_frame"] else -1]
    want(len(two["new_frame"]) == 4 and len(two["mark_frame"]) == 4 and ys[0] < ys[1],
         f"this session's card ({two['new_frame']}) is not above the line ({two['mark_frame']})")
    want(two["thread"] == f"GregorOvich · 3 replies · fake answer: {QUESTIONS[5]}",
         f"the earlier card's conversation line read {two['thread']!r}")
    for d in dirs:
        want(session_meta(d).get("stopped_at") is not None, f"session {d.name} did not stop")
    return p


def covers(frame: list, top: float, bottom: float, width: float) -> bool:
    """A frame [x, y, w, h] over the whole live screen: the top line's top to the CHAT band's foot, edge to edge."""
    return (len(frame) == 4 and frame[0] <= SLACK and frame[2] >= width - SLACK and frame[1] <= top + SLACK
            and frame[1] + frame[3] >= bottom - 1.5)


def centred_key(frame: list, width: float, height: float) -> bool:
    """The recording key centred on the screen with a touch area of at least 72 x `height`."""
    return (len(frame) == 4 and abs(frame[0] + frame[2] / 2 - width / 2) <= SLACK and frame[2] >= 72
            and frame[3] >= height)


def judge_sheet(ui, on1: dict) -> list[str]:
    """The Menu as a sheet over the whole screen (Atin, Dec 3, 8:35 AM; spec 731fcb0, "The Menu")."""
    p: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            p.append(what)

    width, height = on1["screen"]
    top = on1["toggle_frame"][1]
    before, menu = ui.need("menu_before", "the live screen before the Menu"), ui.need("menu", "the Menu")
    chat = before["chat_frame"]
    # The CHAT band's foot: 10 pt under CHAT (W14 Leave's band, 62 pt).
    bottom = chat[1] + chat[3] + 10 if len(chat) == 4 else height - 34
    want(before["lines"] > 0 and "chat.open" in before["touchable"],
         f"the control failed: before the Menu the hearing band held {before['lines']} lines and could touch "
         f"{before['touchable']}")
    want(ui.need("menu_double", "a double tap on the menu key")["open"] is True,
         "a double tap on the menu key did not leave the Menu open (its ✕ CLOSE takes no tap for 0.3 s)")
    want(covers(menu["frame"], top, bottom, width),
         f"the Menu {menu['frame']} does not cover the whole screen (y {top:g} to {bottom:g}, {width:g} wide)")
    want(menu["touchable"] == [] and menu["lines"] == 0 and menu["menu"] == "",
         f"under the Menu the live screen still shows: touchable {menu['touchable']}, {menu['lines']} hearing lines, "
         f"the menu key {menu['menu']!r}")
    close, key = menu["close"], before["menu_frame"]
    cf = close.get("frame") or []
    in_place = (len(cf) == 4 and len(key) == 4 and cf[0] <= key[0] + key[2] / 2 <= cf[0] + cf[2]
                and cf[1] <= key[1] + key[3] / 2 <= cf[1] + cf[3])
    want(len(cf) == 4 and abs(cf[2] - 118) <= SLACK and abs(cf[3] - 40) <= SLACK and in_place
         and close.get("luminance", -1) >= 200,
         f"the Menu's ✕ CLOSE is not the white 118 x 40 key where the menu key was ({key}): frame {cf}, "
         f"luminance {close.get('luminance')}")
    want(centred_key(menu["toggle_frame"], width, 56) and menu["toggle"] == "on",
         f"the Menu's recording key {menu['toggle_frame']} ({menu['toggle']!r}) is not centred in its 56 pt bar")
    want(menu["since"].startswith("SINCE "), f"the Menu's bar reads {menu['since']!r}, not SINCE <time>")
    # The Menu's tiles, rows and two keys (Atin, Sun Dec 6, 9:20 and 9:36 AM: "End session could probably be
    # half-width in the bottom right-hand corner. I think it's good for it to be very prominent"; then Schedule,
    # People, Transcript and Tech as four quarter-width square tiles in one row near the top, and Cards and Words as
    # you speak out of the Menu). Under the bar (56 pt, 8 pt between) the four tiles, left to right, square, as wide
    # as each other, from 12 pt to the right edge less 12; 8 pt under them two settings of 58 pt; then the link rows,
    # 48 pt each, one under the other (FEEDBACK and CHAT share the first). END SESSION is 64 pt tall in the right
    # half, at the right edge less 12 pt, beside TALK WITH (`menu.converse`, as tall and as wide), under the last row
    # with at least 8 pt between. Until Dec 6 every `.open` was a 48 pt row from 350 pt down and End was the screen's
    # width, 8 pt under the last (Captain, Dec 3, 12:30 PM).
    ef, tf = menu["end_frame"], menu.get("converse_frame") or []
    links = sorted((r for r in menu.get("links", []) if len(r.get("frame", [])) == 4), key=lambda r: r["frame"][1])
    named = ", ".join(f"{r['id']} {r['frame']}" for r in links)
    want({"transcript.open", "tech.open"} <= {r["id"] for r in links},
         f"the Menu's link rows ({named or 'none'}) lack Transcript or Tech")
    if height == 874 and links:
        tile_ids = ["schedule.open", "people.open", "transcript.open", "tech.open"]
        by_id = {r["id"]: r["frame"] for r in links}
        tiles = [by_id.get(i) or [] for i in tile_ids]
        tiled = (all(len(t) == 4 for t in tiles)
                 and all(abs(t[1] - tiles[0][1]) <= SLACK and abs(t[2] - tiles[0][2]) <= SLACK
                         and abs(t[3] - t[2]) <= SLACK for t in tiles)
                 and all(b[0] >= a[0] + a[2] for a, b in zip(tiles, tiles[1:], strict=False))
                 and abs(tiles[0][0] - 12) <= SLACK and abs(tiles[3][0] + tiles[3][2] - (width - 12)) <= SLACK
                 and abs(tiles[0][1] - (top + 56 + 8)) <= 2)
        want(tiled, f"Schedule, People, Transcript and Tech are not four square tiles in one row, left to right "
                    f"across the Menu, 8 pt under its bar: {named}")
        rows = [r for r in links if r["id"] not in tile_ids]
        tops = sorted({round(r["frame"][1]) for r in rows})
        first = tiles[0][1] + tiles[0][3] + 8 + 2 * 58 if tiled else 0
        stacked = bool(rows) and tiled and all(abs(t - (first + 48 * k)) <= 2 for k, t in enumerate(tops)) and all(
            abs(r["frame"][3] - 48) <= SLACK for r in rows)
        want(stacked, f"the Menu's link rows are not 48 pt each, one under the other from {first:g} pt down (two "
                      f"settings of 58 pt under the tiles): {named}")
        foot = max((r["frame"][1] + r["frame"][3] for r in rows), default=0)
        want(len(ef) == 4 and abs(ef[3] - 64) <= SLACK and ef[0] >= width / 2 - SLACK
             and abs(ef[0] + ef[2] - (width - 12)) <= 2 and ef[1] >= foot + 8 - SLACK and ef[1] + ef[3] <= bottom,
             f"END SESSION {ef} is not a 64 pt key in the right half of the Menu's last row, at the right edge, under "
             f"the link rows (which end at {foot:g})")
        want(len(ef) == 4 and len(tf) == 4 and abs(tf[1] - ef[1]) <= SLACK and abs(tf[3] - ef[3]) <= SLACK
             and abs(tf[2] - ef[2]) <= 2 and tf[0] + tf[2] <= ef[0],
             f"TALK WITH {tf} is not beside END SESSION {ef}, as tall and as wide, on its left")
    paused, resumed = ui.need("menu_paused", "off the record from the Menu"), ui.need("menu_resumed", "back on")
    want(paused["menu"] and paused["toggle"] == "off" and paused["state"].upper() == "PAUSED" and paused["edge"] >= 60,
         f"off the record from inside the Menu: {paused} (want the sheet open, `record.toggle` off, PAUSED, the "
         f"striped frame at the edge)")
    want(resumed["menu"] and resumed["toggle"] == "on" and resumed["since"].startswith("SINCE "),
         f"back on the record from inside the Menu: {resumed}")
    mf = ui.need("menu_flicked", "a flick up on the Menu from the STAYS ON cell")
    want(mf["closed"] is True and mf["menu"] == "closed",
         f"a flick up on the Menu from the STAYS ON cell: {mf} (want it closed, `menu.open` closed)")

    tech = ui.need("tech", "Tech from the Menu")
    bf = tech["back_frame"]
    want(covers(tech["frame"], top, bottom, width) and tech["touchable"] == [],
         f"Tech {tech['frame']} is not in the same sheet over the whole screen (touchable {tech['touchable']})")
    want(len(bf) == 4 and len(cf) == 4 and all(abs(a - b) <= SLACK for a, b in zip(bf, cf, strict=True)),
         f"Tech's ← MENU {bf} is not where the Menu's ✕ CLOSE {cf} is")
    want(centred_key(tech["toggle_frame"], width, 56) and tech["label"].upper().startswith("TECH · $"),
         f"Tech's bar: the recording key {tech['toggle_frame']}, the label {tech['label']!r}")
    tf = ui.need("tech_flicked", "a flick up on Tech's bar from ← MENU")
    want(tf["closed"] is True and tf["menu"] == "closed" and tf.get("menu_view") is False,
         f"a flick up on Tech's bar from ← MENU: {tf} (want the sheet gone, `menu.open` closed, not the Menu back)")
    back = ui.need("back", "← MENU")
    want(len(back["close_frame"]) == 4 and not back["tech"], f"← MENU from Tech: {back}")
    want(back.get("stays_on") == "off",
         f"the STAYS ON cell a flick up began on read {back.get('stays_on')!r} after it (want off: it took no tap)")

    start = ui.need("start_menu", "the start screen's Menu")
    sc = start["close"]
    want(covers(start["frame"], top, bottom, width) and start["touchable"] == [],
         f"the start screen's Menu {start['frame']} does not cover the whole screen (touchable {start['touchable']})")
    want(not start["toggle"] and not start["end"] and not start["links"] and start["screen"] == "on"
         and start["version"].startswith(APP_LABEL) and sc.get("luminance", -1) >= 200,
         f"the start screen's Menu: {start} (want the settings and the last line only, ✕ CLOSE at the left)")
    want(ui.need("start_menu_flicked", "a flick up on the start screen's Menu")["closed"] is True,
         "a flick up on the start screen's Menu did not close it")
    return p


def feed_log(run: IosRun) -> list[str]:
    """The app's own account of the feed's moves (unified log, category `feed`), from the simulator, in full."""
    cp = quiet_simctl("spawn", run.sim.udid, "log", "show", "--last", "15m", "--style", "compact", "--info",
                      "--predicate", 'subsystem == "com.gregorovich.familiar" AND category == "feed"', timeout=60)
    lines = [ln for ln in (cp.stdout if cp else "").splitlines() if "familiar:feed" in ln]
    (run.dir / "feed.log").write_text("\n".join(lines) + "\n")
    return lines


def take_shots(run: IosRun, ui, folder: Path) -> None:
    """A picture of the simulator's screen for each `shot` the UI test reports, while it holds still."""
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    while ui.running():
        rows = [row for k, row in list(ui.checks) if k == "shot"]
        for row in rows[done:]:
            quiet_simctl("io", run.sim.udid, "screenshot", str(folder / f"w13-{row['name']}.png"), timeout=10)
            done += 1
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="write pictures of the simulator's screen here")
    args = parser.parse_args()
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w13-feed-clip.wav", 240)
        ref = run.dir / "w13-feed-ref.json"
        ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
        home = run.home("personal")
        env = check_env(home, extra={"FAMILIAR_FAKE_ANSWER": "1"})
        with server(env, "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv:
            def during(ui) -> None:
                if args.shots:
                    take_shots(run, ui, args.shots.expanduser())

            ui = run.ui_test("W13Feed", "testTheFeedTheMenuAndAPage",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk",
                                     CHECK_SHOT_PAUSE="1.5" if args.shots else "0"), timeout=300, during=during)
        moves = feed_log(run)
        if not ui.ok:
            print("\n".join(moves[-60:]))
            fail(f"the session: {ui.why()}")
        dirs = sessions(home)
        if len(dirs) != 2:
            fail(f"the server holds {len(dirs)} sessions; want two")
        problems = judge(ui, dirs)
        print(run.summary())
        if problems:
            print("\n".join(moves[-80:]))
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed("W13 feed: the recording key centred, counting on the record and still off it; CHAT on the listening page "
           "made his own card with three answers in its conversation (each by its ref) and the comment card waited "
           "under the page for LATEST (1 new); its page showed MORE, stored once; ✕ and UNDO; the Menu, a sheet over "
           "the whole screen with nothing of the live screen touchable (a double tap left it open, one on ✕ CLOSE "
           f"closed it), named {APP_LABEL} (the label read from ios/project.yml), "
           "paused and resumed in one tap each from inside it, closed by a flick from a row, opened Tech in the same "
           "sheet with ← MENU (a flick from it closed the sheet), turned the feed sideways and ended the session; the "
           "start screen's Menu was the same sheet; the next session opened on the day's newest card under "
           "SESSION ENDED · NEW SESSION, its questions named that card in `about`, and its own "
           "card sat above the line, the earlier session's below")


if __name__ == "__main__":
    main()
