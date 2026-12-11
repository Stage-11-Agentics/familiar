"""W14 Leave on the phone, *(w13 My Card)* since Thu Dec 3: SHARE MY CONTACT is a QR code and a row each for Signal, X
and Email, at once, from the card the phone keeps (Atin, 9:55 AM: "shouldn't my card be Just a QR code and an easy way
to connect with me on signal and X and email"; layout: W12 Settings, 9:59 AM). Nothing is written by a model, approved
or waited for.

One personal session: `serve --stt off --listener off` with a synthetic `personal/leave.json` (Ada Quill, made up,
with a Signal username and link, an X address and an email). The app reaches the server through a proxy here that
notes every HTTP request the app makes and can cut the network. Once the app is live and has fetched the card (`GET
/leave`), the proxy cuts it; the app's link drops. Asserted, with no network:

1. SHARE MY CONTACT shows the sheet at once (`card`, within 3 s of the tap, XCTest's own wait included), and from the
   tap until DONE the app asks for nothing but its link and the record of the card he left (the Captain, Dec 3, 10:10
   AM), which waits on the phone. The code, read from a screenshot with Core Image's QR detector, is exactly the
   contract's vCard of Ada's card (the Signal link as a URL, `NOTE:Signal: <username>`) and equals the code's Debug
   value; the name and `Scan to save my contact` under it.
2. Three rows, Signal, X and Email, in that order, each 56 pt, one under the next below the name and its line, labelled
   with the handle (`Signal, ada.42`, `X, @AdaQuill`, `Email, ada@example.com`), value `off`.
3. Each row's tap puts its link in the code (read back from the screen: the Signal link, `https://x.com/AdaQuill`,
   `mailto:ada@example.com`), the row reads `on` and the line says what the code does; a second tap gives the vCard
   back.
4. The layout (W12 Settings): the bar's CLOSE 118 x 40; the code the sheet's width less 12 a side, square; DONE 52 pt
   high and 14 above the safe area's foot; one `record.toggle` (the sheet's).
5. The network back, the card left goes on the session's link behind the audio before it (the review of 9e134f3)
   and is answered (`leave.open`'s Debug value back to 0); the server keeps one `leave.jsonl` row for it, dated when
   he left it: its line the head alone (nothing was heard), rev 1, with a ref. Nothing was posted to `/leave`.
6. Off the record, SHARE MY CONTACT shows the same sheet at once, under the paused state's striped frame (light and
   dark pixels at the screen's edge beside the sheet's top line and beside the code), and records nothing; the sheet's
   own recording key goes back on the record and the sheet stays open.
7. *(w13)* 0.8's place (W12 Settings' spec ca404a8): the key (`leave.open`) at the right of the CHAT band under the
   feed, in CHAT's row, *(w22)* after CHAT and HIGHLIGHT (141 pt after CHAT: 8, HIGHLIGHT's 125, 8), 112 x 42, CHAT
   125 x 42, labelled `Share my contact` (it reads MY CARD); END not on the live screen.

The Signal row absent when unset is proved by `W14Probes` (ios/probe.py), with the code drawn and read back there too.

Run: `checks/on_atlas.sh w14_leave_phone.py [--shots DIR]` (`--shots`: pictures of the simulator's screen with the
sheet on the contact card, on X, and off the record) or `uv run --frozen python checks/w14_leave_phone.py` on Atlas.
Budget: about 60 s plus the build (cold on every on_atlas.sh run), within the harness's one 270 s deadline.
"""
import argparse
import contextlib
import json
import re
import select
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, find_session, local, quiet_simctl, ts
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w14_leave_phone.py"
EVENT = "CheckCon"
SIGNAL, SIGNAL_LINK = "ada.42", "https://signal.me/#eu/Zm9vYmFyYmF6"
CONTACT = {"name": "Ada Quill", "org": "Tide Lab", "title": "Researcher", "phones": ["+1 555 0100"],
           "emails": ["ada@example.com"], "urls": ["https://x.com/AdaQuill", "https://example.com/ada"],
           "signal": [SIGNAL_LINK, "@" + SIGNAL]}
ROWS = {"signal": ("Signal, ada.42", SIGNAL_LINK, "Scan to message me on Signal"),
        "x": ("X, @AdaQuill", "https://x.com/AdaQuill", "Scan to find me on X"),
        "email": ("Email, ada@example.com", "mailto:ada@example.com", "Scan to email me")}
SAVE = "Scan to save my contact"
AT_ONCE_S = 3.0          # from the tap's start until the sheet reads `card`, XCTest's own wait after a tap included
ROW_H, CLOSE, DONE_H, MARGIN = 56.0, (118.0, 40.0), 52.0, 12.0
DONE_FOOT = 14.0   # DONE above the safe area's foot, clear of the striped frame (W12 Settings, Dec 3, 10:34 AM)
HOME = 34.0   # the home indicator's inset on a Face ID iPhone: the sheet's frame runs under it, its keys stop above
STRIPE_SHARE = 0.2      # under the stripes, at least this share of light pixels and of dark ones
REQUEST = re.compile(rb"(GET|POST|PUT|DELETE|HEAD) (/[^ \r\n]*) HTTP/1\.[01]\r\n")


def vcard(contact: dict) -> str:
    """The contract's vCard 3.0 (PROTOCOL.md, The vCard), first and last from the name as the server splits it."""
    def esc(s: str) -> str:
        s = s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
        return s.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")
    first, _, last = contact["name"].rpartition(" ")
    rows = ["BEGIN:VCARD", "VERSION:3.0", f"N:{esc(last)};{esc(first)};;;", f"FN:{esc(contact['name'])}"]
    rows += [f"ORG:{esc(contact['org'])}"] if contact.get("org") else []
    rows += [f"TITLE:{esc(contact['title'])}"] if contact.get("title") else []
    rows += [f"TEL;TYPE=CELL:{p}" for p in contact.get("phones", [])]          # addresses and numbers as written
    rows += [f"EMAIL;TYPE=INTERNET:{e}" for e in contact.get("emails", [])]
    rows += [f"URL:{u}" for u in contact.get("urls", [])]
    rows += [f"URL:{SIGNAL_LINK}", f"NOTE:{esc('Signal: ' + SIGNAL)}"]
    rows.append("END:VCARD")
    return "".join(r + "\r\n" for r in rows)


class Proxy:
    """A TCP proxy on 127.0.0.1 in front of the server that notes each HTTP request line the app sends, as (unix time,
    method, path); a WebSocket is noted at its upgrade and not read after. `cut()` drops every connection and refuses
    the next (each still noted, as a try), as no network would; `restore()` lets them through again."""

    def __init__(self, target_port: int):
        self.target = target_port
        self.requests: list[tuple[float, str, str]] = []
        self.cut_at: float | None = None
        self.restored_at: float | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._cut = threading.Event()
        self._srv = socket.create_server(("127.0.0.1", 0))
        self._srv.settimeout(0.1)
        self.port = self._srv.getsockname()[1]
        self._thread = threading.Thread(target=self._accept, daemon=True)

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def __enter__(self) -> "Proxy":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._srv.close()
        self._thread.join(3)

    def cut(self) -> None:
        self.cut_at = time.time()
        self._cut.set()

    def restore(self) -> None:
        self.restored_at = time.time()
        self._cut.clear()

    def seen(self, method: str, path: str) -> list[float]:
        with self._lock:
            return [t for t, m, p in self.requests if m == method and p == path]

    def between(self, start: float, end: float) -> list[tuple[str, str, str]]:
        """Every request but the link's own (`/ws`, which tries again while the network is cut)."""
        with self._lock:
            return [(local(t), m, p) for t, m, p in self.requests
                    if start <= t <= end and p.split("?")[0] != "/ws"]

    def _note(self, data: bytes) -> None:
        for m in REQUEST.finditer(data):
            with self._lock:
                self.requests.append((time.time(), m.group(1).decode(), m.group(2).decode()))

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._srv.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            if self._cut.is_set():
                threading.Thread(target=self._refuse, args=(client,), daemon=True).start()
                continue
            try:
                upstream = socket.create_connection(("127.0.0.1", self.target), timeout=5)
            except OSError:
                client.close()
                continue
            threading.Thread(target=self._pump, args=(client, upstream), daemon=True).start()

    def _refuse(self, client: socket.socket) -> None:
        """No network: what the app tried is noted, and the connection closes with no answer."""
        with contextlib.suppress(OSError):
            client.settimeout(0.5)
            self._note(client.recv(4096))
        with contextlib.suppress(OSError):
            client.close()

    def _pump(self, client: socket.socket, upstream: socket.socket) -> None:
        carry, reading = b"", True
        try:
            client.settimeout(None)
            upstream.settimeout(None)
            while not self._stop.is_set() and not self._cut.is_set():
                ready, _, _ = select.select([client, upstream], [], [], 0.1)
                for s in ready:
                    data = s.recv(65536)
                    if not data:
                        return
                    if s is client and reading:
                        buf = carry + data
                        for m in REQUEST.finditer(buf):
                            if m.end() > len(carry):      # a line wholly in `carry` was noted already
                                with self._lock:
                                    self.requests.append((time.time(), m.group(1).decode(), m.group(2).decode()))
                                reading = reading and m.group(2) != b"/ws"
                        carry = buf[-256:]
                    (upstream if s is client else client).sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            for s in (client, upstream):
                with contextlib.suppress(OSError):
                    s.close()


def write_inputs(run: IosRun, home: Path) -> Path:
    clip = write_wav(run.dir / "w14-leave-clip.wav", 60)
    (home / "personal").mkdir(parents=True, exist_ok=True)
    (home / "personal" / "leave.json").write_text(json.dumps({"contact": CONTACT, "event": EVENT}))
    return clip


def drive(ui, run: IosRun, proxy: Proxy, shots: Path | None) -> None:
    """Beside the UI test: cuts the network once the app is live and has fetched the card, restores it once the
    sheet has closed, and takes a picture for each `shot` (with --shots)."""
    done = 0
    while ui.running():
        keys = [k for k, _ in list(ui.checks)]
        if proxy.cut_at is None and "live" in keys and proxy.seen("GET", "/leave"):
            time.sleep(1.0)                                # the card's answer reaches the app
            proxy.cut()
        if proxy.cut_at is not None and proxy.restored_at is None and "closed" in keys:
            proxy.restore()
        if shots is not None:
            rows = [row for k, row in list(ui.checks) if k == "shot"]
            for row in rows[done:]:
                quiet_simctl("io", run.sim.udid, "screenshot", str(shots / f"my-card-{row['name']}.png"), timeout=10)
                done += 1
        time.sleep(0.1)


# (w13) The key's size and CHAT's, the gap between them (spec ca404a8; *(w22)* HIGHLIGHT sits in that gap), and the
# key's label and the sheet's title (0.8: MY CARD and LEAVE MY CARD).
KEY_SIZE, CHAT_SIZE, KEY_GAP = (112.0, 42.0), (125.0, 42.0), 141.0
MY_CONTACT, SHEET = "Share my contact", "My contact"


def judge_bar(ui: UiResult) -> list[str]:
    """(w13) The key at the right of CHAT in its row, KEY_SIZE, KEY_GAP after it, labelled MY_CONTACT; CHAT CHAT_SIZE;
    no END on the live screen."""
    bar = ui.need("bar", "the CHAT band")
    leave, chat = bar.get("leave") or [], bar.get("chat") or []
    if len(leave) != 4 or len(chat) != 4:
        return [f"the key or CHAT was not found: {bar}"]
    problems = []
    if bar.get("label") != MY_CONTACT:
        problems.append(f"the key reads {bar.get('label')!r}; want {MY_CONTACT!r} (w13: MY CARD did not say what it "
                        "does)")
    if abs(chat[2] - CHAT_SIZE[0]) > 1 or abs(chat[3] - CHAT_SIZE[1]) > 1:
        problems.append(f"CHAT is {chat[2]:.1f} x {chat[3]:.1f} pt; want {CHAT_SIZE[0]:.0f} x {CHAT_SIZE[1]:.0f}")
    if abs(leave[2] - KEY_SIZE[0]) > 1 or abs(leave[3] - KEY_SIZE[1]) > 1:
        problems.append(f"the key is {leave[2]:.1f} x {leave[3]:.1f} pt; want {KEY_SIZE[0]:.0f} x {KEY_SIZE[1]:.0f}")
    gap = leave[0] - chat[0] - chat[2]
    if abs(gap - KEY_GAP) > 1 or abs(leave[1] - chat[1]) > 1:
        problems.append(f"the key sits {gap:.1f} pt after CHAT at y {leave[1]:.1f} (CHAT {chat[1]:.1f}); want "
                        f"{KEY_GAP:.0f} pt after it, in its row")
    if len(bar.get("end") or []) == 4:
        problems.append(f"END is on the live screen at {bar['end']}; in 0.8 it is only in the Menu")
    return problems


def judge_sheet(ui: UiResult) -> list[str]:
    problems: list[str] = []
    card = vcard(CONTACT)
    if not ui.need("cut", "the link dropped").get("cut"):
        problems.append("the link never dropped when the network was cut")
    s = ui.need("sheet", "the sheet")
    if not s.get("shown") or s.get("state") != "card" or s.get("seconds", 99) > AT_ONCE_S:
        problems.append(f"the sheet read {s.get('state')!r} {s.get('seconds', 0):.2f} s after the tap; want `card` "
                        f"within {AT_ONCE_S:.0f} s")
    if s.get("title") != SHEET:
        problems.append(f"the sheet reads {s.get('title')!r}; want {SHEET!r}")
    if (s.get("decoded"), s.get("value")) != (card, card):
        problems.append(f"the code read {s.get('decoded')!r}, its value {s.get('value')!r}; want both {card!r}")
    got = (s.get("label"), s.get("name"), s.get("note"))
    if got != ("Contact code", CONTACT["name"], SAVE):
        problems.append(f"the code's label, the name and the line are {got}; want "
                        f"{('Contact code', CONTACT['name'], SAVE)}")
    rows = s.get("rows") or {}
    tops = []
    for kind, (label, _, _) in ROWS.items():
        row = rows.get(kind) or {}
        box = row.get("box") or []
        if (row.get("label"), row.get("value")) != (label, "off") or len(box) != 4:
            problems.append(f"the {kind} row is {row}; want label {label!r}, value `off`")
            continue
        if abs(box[3] - ROW_H) > 1:
            problems.append(f"the {kind} row is {box[3]:.1f} pt high; want {ROW_H:.0f}")
        tops.append(box[1])
    if len(tops) == 3 and any(abs(b - a - ROW_H) > 1 for a, b in zip(tops, tops[1:], strict=False)):
        problems.append(f"the rows start at y {tops}; want Signal, X, Email one under the next, {ROW_H:.0f} pt apart")
    sheet, code, close, done = (s.get(k) or [] for k in ("sheet_box", "code", "close", "done"))
    if len(sheet) == 4 and len(code) == 4:
        side = sheet[2] - 2 * MARGIN
        if abs(code[2] - side) > 1 or abs(code[3] - side) > 1:
            problems.append(f"the code is {code[2]:.1f} x {code[3]:.1f} pt; want {side:.0f} square (the sheet's width "
                            f"less {MARGIN:.0f} a side)")
        if tops and abs(tops[0] - (code[1] + code[3] + MARGIN + 46 + 24)) > 1.5:
            problems.append(f"the first row starts at y {tops[0]:.1f}; want it under the code's band, the name (46) "
                            "and its line (24)")
    else:
        problems.append(f"the sheet or the code has no frame: {sheet}, {code}")
    if len(close) != 4 or abs(close[2] - CLOSE[0]) > 1 or abs(close[3] - CLOSE[1]) > 1:
        problems.append(f"CLOSE is {close}; want {CLOSE[0]:.0f} x {CLOSE[1]:.0f}")
    if len(done) != 4 or len(sheet) != 4 or abs(done[3] - DONE_H) > 1 or abs(sheet[1] + sheet[3] - HOME - done[1]
                                                                           - done[3] - DONE_FOOT) > 1.5:
        problems.append(f"DONE is {done} in the sheet {sheet}; want {DONE_H:.0f} pt high, {DONE_FOOT:.0f} above the "
                        f"sheet's foot (less the home indicator's {HOME:.0f})")
    if s.get("toggles") != 1:
        problems.append(f"{s.get('toggles')} `record.toggle` in the tree with the sheet open; want 1 (the sheet's)")
    for kind, (_, link, line) in ROWS.items():
        chosen, back = ui.get(f"chosen_{kind}") or {}, ui.get(f"back_{kind}") or {}
        got = (chosen.get("decoded"), chosen.get("value"), chosen.get("note"), chosen.get("row"))
        if got != (link, link, line, "on"):
            problems.append(f"after a tap on {kind} the code read {got[0]!r} (value {got[1]!r}), the line "
                            f"{got[2]!r}, the row {got[3]!r}; want {link!r}, {line!r}, `on`")
        got = (back.get("decoded"), back.get("value"), back.get("row"), back.get("note"))
        if got != (card, card, "off", SAVE):
            problems.append(f"after a second tap on {kind} the code read {str(got[0])[:40]!r}…, the row {got[2]!r}, "
                            f"the line {got[3]!r}; want the vCard back, `off`, {SAVE!r}")
    if ui.need("closed", "DONE").get("waiting") != "1":
        problems.append(f"after DONE with no network {ui.need('closed', '').get('waiting')!r} records wait; want 1, "
                        "the card he left")
    if not (ui.get("sent") or {}).get("sent"):
        problems.append(f"the record never left the phone once the network was back: {ui.get('sent')}")
    off = ui.need("off_sheet", "the sheet off the record")
    if (off.get("shown"), off.get("state"), off.get("code"), off.get("toggles")) != (True, "card", card, 1):
        problems.append(f"off the record the sheet was {off}; want it on the card at once, one `record.toggle`")
    stripes = ui.need("stripes", "the striped frame")
    for band in ("bar", "code"):
        b = stripes.get(band) or {}
        if b.get("n", 0) < 20 or b.get("light", 0) < STRIPE_SHARE or b.get("dark", 0) < STRIPE_SHARE:
            problems.append(f"no stripes over the sheet beside its {band}: {b} (want at least {STRIPE_SHARE:.0%} light "
                            f"and dark of 20+ pixels)")
    on = ui.need("on", "back on the record from the sheet's key")
    if (on.get("on"), on.get("open"), on.get("state")) != (True, True, "card"):
        problems.append(f"the sheet's recording key: {on}; want it back on, the sheet still open on the card")
    done = ui.need("closed_on", "DONE back on the record")
    if (done.get("record"), done.get("waiting")) != ("on", "0"):
        problems.append(f"after DONE `record.state` and the records waiting read {done}; want `on` and 0 (an open "
                        "off the record records nothing)")
    return problems


def judge_network(ui: UiResult, proxy: Proxy, session: Path | None) -> list[str]:
    problems: list[str] = []
    fetched = proxy.seen("GET", "/leave")
    if not fetched or proxy.cut_at is None or fetched[0] >= proxy.cut_at:
        problems.append(f"GET /leave at {[local(t) for t in fetched]}; want the card fetched before the network was "
                        "cut")
    opened = ts(ui.need("open", "the tap on SHARE MY CONTACT")["start"])
    closed = ts(ui.need("closed", "DONE")["at"])
    asked = proxy.between(opened, closed)
    if asked:
        problems.append(f"from the tap to DONE the app asked {asked}; want nothing but the link trying again")
    posted = proxy.seen("POST", "/leave") + proxy.seen("POST", "/leave/shown") + proxy.seen("POST", "/leave/opened")
    if posted:
        problems.append(f"the app posted to /leave at {[local(t) for t in posted]}; MY CARD asks for no line over "
                        "HTTP (the card left goes on the session's link)")
    rows = read_jsonl(session / "leave.jsonl") if session is not None else []
    left = [ts(str(r.get("at"))) for r in rows if r.get("at")]
    if len(left) != 1 or not opened - 1 <= left[0] <= closed:
        problems.append(f"leave.jsonl dated {[r.get('at') for r in rows]}; want the card dated when he left it, "
                        f"between the tap ({local(opened)}) and DONE ({local(closed)}), not when the server took it")
    got = [(r.get("line", "")[:len(EVENT) + 2], r.get("composed"), r.get("edited"), r.get("with"), r.get("rev"),
            bool(r.get("ref"))) for r in rows]
    if got != [(f"{EVENT}, ", "", False, "", 1, True)]:
        problems.append(f"leave.jsonl holds {rows}; want one row, the card left with no network, its line the head "
                        f"alone (nothing was heard), rev 1, with a ref")
    if not (ui.get("relive") or {}).get("live"):
        problems.append("the link never came back after the network was restored")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="write pictures of the simulator's screen here")
    args = parser.parse_args()
    shots = args.shots.expanduser() if args.shots else None
    if shots is not None:
        shots.mkdir(parents=True, exist_ok=True)
    with IosRun(CHECK) as run:
        home = run.home("personal")
        clip = write_inputs(run, home)
        env = check_env(home, extra={"FAMILIAR_LEAVE_MODEL": "fake"})   # nothing is heard: no call either way
        with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as srv:
            port = urlsplit(srv["ws"]).port
            if port is None:
                fail(f"the server's ready file names no port: {srv['ws']}")
            with Proxy(port) as proxy:
                ui = run.ui_test("W14Leave", "testMyCard",
                                 app_env(proxy.ws, clip, FAMILIAR_MODE="talk",
                                         CHECK_SHOT_PAUSE="1.5" if shots else "0"),
                                 timeout=200, during=lambda u: drive(u, run, proxy, shots))
        for t, method, path in proxy.requests:
            print(f"  request {local(t)} {method} {path}")
        print(f"  network cut {local(proxy.cut_at) if proxy.cut_at else '-'}, restored "
              f"{local(proxy.restored_at) if proxy.restored_at else '-'}")
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        problems = judge_bar(ui) + judge_sheet(ui) + judge_network(ui, proxy, find_session(home))
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    sheet = ui.need("sheet", "")
    passed(f"W14 leave on the phone (w13 My Card): {MY_CONTACT.upper()} beside CHAT showed, with the network cut and "
           f"nothing asked but the link, the sheet in {sheet['seconds']:.2f} s: a code that reads back as the "
           "contract's vCard (the Signal link as a URL, its username as the NOTE) and equals the app's own, the name, "
           f"{SAVE!r}, and Signal, X and Email rows, 56 pt each in that order; each row's tap put its link in the code "
           "(read back) and a second tap the card again; the network back, the card left went on the session's link, "
           "was answered, and leave.jsonl kept one row dated at the tap (the head alone: nothing heard); off the "
           "record the same sheet under the stripes, nothing recorded, and its own key back on the record with the "
           "sheet open; nothing posted to /leave")


if __name__ == "__main__":
    main()
