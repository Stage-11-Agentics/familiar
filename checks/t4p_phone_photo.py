"""T4P A person's photo, on the phone (PROTOCOL.md, "The iPhone app", w4).

On Atlas, one build and one simulator (checks/ios.py), one personal session: `serve --stt script:<ref> --listener off`
with FAMILIAR_PEOPLE a synthetic people file (no real people) beside a `photos/` folder the check writes. The app
(autostart, FAMILIAR_RESET=1, a tone file input) is pointed at a TCP proxy in front of the server (`ws://`, so photos
load over `http://` from the same origin), and its WebSocket and every load from that origin pass through the proxy,
which notes each HTTP request, when its response's last byte went on to the phone, and holds one photo's request 8 s
before the server sees it (a slow load). The reference transcript names five people:

- Wren Halvorsen, whose photo is a real 96 x 96 PNG the check writes (top half near black, bottom half near white),
  named outside an introduction first, then introduced: two cards of one person;
- Odile Marchetti, with no photo, and Caspian Ferreira, whose photo's file is missing (both: `photo_url` null);
- Ottoline Brask, whose photo's file holds bytes that are not an image (a load that fails);
- Linnea Strand, whose photo is a real PNG held 8 s at the proxy (no photo 3 s after the card first showed).

The UI test reads the screen every 0.3 s (`person.<slug>`, `person.<slug>.photo`, image elements inside a person's
card) and samples the screen's pixels inside a photo element. On the phone:

1. every person card the server sent was rendered (renders.jsonl, from the app's `rendered`) within 5 s of its
   emission, and each person's `person.<slug>` showed within 5 s of their first card;
2. Wren: the phone loaded `/people/wren-halvorsen/photo` from its server's origin; `person.wren-halvorsen.photo` showed
   with a non-zero frame, and the screen inside it showed the PNG (top darker than bottom by 60 of 255), within 5 s of
   the first card's emission; each Wren card's `rendered` reached the server after the photo's last byte went to the
   phone; after the second card was rendered, a look shows as many Wren photos as Wren cards;
3. Odile and Caspian: no photo load, and never a `person.<slug>.photo` or other image element in their cards;
4. Ottoline: the phone loaded the photo; its `rendered` came after that failed load's last byte; once the load was over,
   no photo element or other image in the card (never a broken image);
5. Linnea: the phone asked for the photo; its `rendered` came at least 3 s (less 0.5 s) after the card's emission (so
   after it first showed) and before the proxy let the request through at 8 s; from then until 3 s after the photo was
   let through, the card still shows and has no photo element or other image (a photo that arrives after the 3 s is
   not drawn on that card).

And the server's seams the phone relies on (w4, built apart from the phone): the person cards are, in order, Wren
`mentioned`, then `introduced` for Wren, Odile, Caspian, Ottoline and Linnea, each `photo_url` `/people/<slug>/photo`
when that person's photo file exists, else null; `GET /people/<slug>/photo` answers 200 `image/png` with the file's
bytes, else 404. Every problem found is in the one FAIL line, the phone's first.

Run: `checks/on_atlas.sh t4p_phone_photo.py` or `uv run --frozen python checks/t4p_phone_photo.py` on Atlas.
Budget: about 80 s plus the build, within the harness's one 270 s deadline.
"""
import contextlib
import json
import re
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, find_session, local, ts
from lib import RENDER_MAX_S, check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "t4p_phone_photo.py"
CLIP_S = 60.0
WATCH_S = 50.0          # how long the UI test reads the screen once live: past Linnea's held photo (her card at 32 s of
                        # session time, its photo let through 8 s later) by more than 3 s
POLL_S = 0.3
HOLD_S = 8.0            # the slow photo's request waits this long at the proxy
SLOW_S = 3.0            # PROTOCOL.md: no photo 3 s after the card first showed: rendered without it, and never drawn
SLACK_S = 0.5           # a look's timing slack
PIXEL_SLACK_S = 1.0     # a pixel sample follows a look and a screenshot
CONTRAST = 60.0         # the PNG's top half is darker than its bottom by at least this (of 255), as drawn

WREN, ODILE, CASPIAN, OTTOLINE, LINNEA = (
    "wren-halvorsen", "odile-marchetti", "caspian-ferreira", "ottoline-brask", "linnea-strand")
SLUGS = [WREN, ODILE, CASPIAN, OTTOLINE, LINNEA]
SRC = {WREN: "photos/wren-halvorsen-1.png", ODILE: None, CASPIAN: "photos/caspian-ferreira-1.jpg",
       OTTOLINE: "photos/ottoline-brask-1.png", LINNEA: "photos/linnea-strand-1.png"}
WRITTEN = {WREN, OTTOLINE, LINNEA}      # Caspian's photo file is never written
TURNS = [
    "Good morning, and welcome back to the storage track.",
    "Our first speaker is Wren Halvorsen, who maps tidal currents.",
    "Hello everyone, I'm Wren Halvorsen, and thank you for having me.",
    "The currents near the headland run faster than the charts say.",
    "My name is Odile Marchetti, and I chair the morning sessions.",
    "This is Caspian Ferreira, who keeps the instruments running.",
    "And meet Ottoline Brask from the materials lab.",
    "I am Linnea Strand, joining from the north office.",
    "We will take questions at the end of the hour.",
]
EXPECTED = [(WREN, "mentioned"), (WREN, "introduced"), (ODILE, "introduced"), (CASPIAN, "introduced"),
            (OTTOLINE, "introduced"), (LINNEA, "introduced")]


def person(slug: str, name: str, one_line: str, look_for: str) -> dict:
    return {"slug": slug, "name": name, "one_line": one_line, "look_for": look_for,
            "openers": [f"What brought you here, {name.split()[0]}?"],
            "photos": [{"src": SRC[slug], "kind": "photo", "what": "synthetic"}] if SRC[slug] else []}


PEOPLE = {"people": [
    person(WREN, "Wren Halvorsen", "Maps tidal currents along the north coast.", "Tall, a blue rain shell."),
    person(ODILE, "Odile Marchetti", "Chairs the morning storage sessions.", "Short dark hair, a red lanyard."),
    person(CASPIAN, "Caspian Ferreira", "Keeps the field instruments running.", "A beard and a tool belt."),
    person(OTTOLINE, "Ottoline Brask", "Tests membrane materials for flow cells.", "Glasses on a chain."),
    person(LINNEA, "Linnea Strand", "Runs the north office's battery pilots.", "Silver rings, a green coat."),
]}


def photo_path(slug: str) -> str:
    return f"/people/{slug}/photo"


def want_url(slug: str) -> str | None:
    return photo_path(slug) if slug in WRITTEN else None


def png(width: int, height: int, pixel: Callable[[int, int], tuple[int, int, int]]) -> bytes:
    """An 8-bit RGB PNG, standard library only."""
    rows = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def portrait() -> bytes:
    """96 x 96, the top half near black and the bottom half near white: however the phone crops, scales, masks, tints
    or greys it, the photo as drawn is darker a quarter of the way down than three quarters of the way down, and no
    flat placeholder is."""
    return png(96, 96, lambda x, y: (24, 24, 24) if y < 48 else (232, 232, 232))


def write_inputs(run: IosRun) -> tuple[Path, Path, Path, dict[str, bytes]]:
    clip = write_wav(run.dir / "t4p-clip.wav", CLIP_S)
    ref = run.dir / "t4p-ref.json"
    ref.write_text(json.dumps({"turns": [{"start": 4.0 * i, "end": 4.0 * i + 3.8, "text": t}
                                         for i, t in enumerate(TURNS)]}))
    folder = run.dir / "people"
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    files = {WREN: portrait(), OTTOLINE: b"synthetic check bytes, not an image\n" * 16, LINNEA: portrait()}
    for slug, data in files.items():
        (folder / SRC[slug]).write_bytes(data)
    people = folder / "people.json"
    people.write_text(json.dumps(PEOPLE))
    return clip, ref, people, files


# --- the proxy in front of the server ---------------------------------------------------------------------------

REQUEST_LINE = re.compile(rb"([A-Z]+) (\S+) HTTP/1\.[01]\r\n")
CONTENT_LENGTH = re.compile(r"(?im)^content-length:\s*(\d+)\s*$")
CONTENT_TYPE = re.compile(r"(?im)^content-type:\s*(.+?)\s*$")


class PhotoTap:
    """A TCP proxy on 127.0.0.1 in front of the server, given to the app as its FAMILIAR_SERVER: its WebSocket and
    every load from its server's origin pass through. For each HTTP request on a connection that is not the WebSocket
    it keeps a row: `path`, `at` (its request line arrived), `sent` (it went on to the server), `status`, `type`,
    `bytes`, `done` (the response's last byte, by Content-Length, went on to the phone). A request for a path in `hold`
    waits `hold_s` seconds before it goes on."""

    def __init__(self, target_port: int, hold: set[str], hold_s: float):
        self.target = target_port
        self.hold, self.hold_s = hold, hold_s
        self.requests: list[dict] = []
        self.errors: list[str] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._socks: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(64)
        self._srv.settimeout(0.1)
        self.port = self._srv.getsockname()[1]

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def loads(self, path: str) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.requests if r["path"].split("?")[0] == path]

    def __enter__(self) -> "PhotoTap":
        self._spawn(self._accept)
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._srv.close()
        with self._lock:
            socks = list(self._socks)
        for s in socks:
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError):
                s.close()
        for t in list(self._threads):
            t.join(2)

    def _spawn(self, fn: Callable, *args) -> None:
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        self._threads.append(t)

    def _accept(self) -> None:
        n = 0
        while not self._stop.is_set():
            try:
                client, _ = self._srv.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            try:
                upstream = socket.create_connection(("127.0.0.1", self.target), timeout=5)
            except OSError as e:
                self.errors.append(f"upstream refused: {e}")
                with contextlib.suppress(OSError):
                    client.close()
                continue
            client.settimeout(None)
            upstream.settimeout(None)
            n += 1
            conn = {"n": n, "ws": False, "pending": []}
            with self._lock:
                self._socks += [client, upstream]
            self._spawn(self._up, conn, client, upstream)
            self._spawn(self._down, conn, upstream, client)

    @staticmethod
    def _cut(*socks: socket.socket) -> None:
        for s in socks:
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)

    def _up(self, conn: dict, src: socket.socket, dst: socket.socket) -> None:
        """The phone to the server: notes each request line (until the connection becomes the WebSocket)."""
        try:
            while not self._stop.is_set():
                data = src.recv(65536)
                if not data:
                    return
                m = None if conn["ws"] else REQUEST_LINE.match(data)
                if m:
                    path = m.group(2).decode("latin-1")
                    if path.split("?")[0] == "/ws":
                        conn["ws"] = True
                    else:
                        row = {"conn": conn["n"], "method": m.group(1).decode("latin-1"), "path": path,
                               "at": time.time(), "sent": None, "status": None, "type": "", "bytes": 0,
                               "done": None}
                        with self._lock:
                            self.requests.append(row)
                            conn["pending"].append(row)
                        if path.split("?")[0] in self.hold:
                            self._stop.wait(self.hold_s)
                        row["sent"] = time.time()
                dst.sendall(data)
        except OSError:
            pass
        finally:
            self._cut(src, dst)

    def _down(self, conn: dict, src: socket.socket, dst: socket.socket) -> None:
        """The server to the phone: each response's status, type and the moment its last byte went on."""
        buf, cur, left = b"", None, None
        try:
            while not self._stop.is_set():
                data = src.recv(65536)
                if not data:
                    return
                dst.sendall(data)
                now = time.time()
                if conn["ws"]:
                    continue
                buf += data
                while True:
                    if cur is None:
                        end = buf.find(b"\r\n\r\n")
                        if end < 0:
                            break
                        head, buf = buf[:end].decode("latin-1"), buf[end + 4:]
                        with self._lock:
                            if conn["pending"]:
                                cur = conn["pending"].pop(0)
                            else:
                                cur = {"conn": conn["n"], "method": "", "path": "<no request>", "at": now,
                                       "sent": None, "status": None, "type": "", "bytes": 0, "done": None}
                                self.requests.append(cur)
                        status = head.split(" ", 2)
                        cur["status"] = int(status[1]) if len(status) > 1 and status[1].isdigit() else None
                        m = CONTENT_TYPE.search(head)
                        cur["type"] = m.group(1) if m else ""
                        m = CONTENT_LENGTH.search(head)
                        left = int(m.group(1)) if m else None
                    take = len(buf) if left is None else min(left, len(buf))
                    cur["bytes"] += take
                    buf = buf[take:]
                    if left is None:
                        cur["done"] = now        # no length: the response runs to the connection's end
                        break
                    left -= take
                    if left:
                        break
                    cur["done"] = now
                    cur = None
        except OSError:
            pass
        finally:
            self._cut(src, dst)


# --- what the UI test saw -----------------------------------------------------------------------------------------

class Looks:
    """One person's `person_state` reports: each state holds from its look until the next report (or the end of the
    watch)."""

    def __init__(self, ui: UiResult, slug: str):
        rows = [r for r in ui.all("person_state") if r.get("slug") == slug]
        self.end = end = ts(ui.need("watched", "the end of the watch")["at"])
        self.spans = [(ts(r["at"]), ts(rows[i + 1]["at"]) if i + 1 < len(rows) else end, r)
                      for i, r in enumerate(rows)]

    def first(self, pred: Callable[[dict], bool], after: float = float("-inf"),
              before: float = float("inf")) -> tuple[float, dict] | None:
        """The first state holding at some moment in [after, before) for which pred holds, with its look's time."""
        for a, b, r in self.spans:
            if b > after and a < before and pred(r):
                return a, r
        return None


def photos_shown(state: dict) -> int:
    return sum(1 for _, _, w, h in state.get("photos", []) if w > 0 and h > 0)


def images_shown(state: dict) -> list[dict]:
    return [i for i in state.get("images", []) if i["frame"][2] > 0 and i["frame"][3] > 0]


def pictured(state: dict) -> bool:
    """A photo element or any other image shows for this person: wrong for a card that must show no photo."""
    return photos_shown(state) > 0 or bool(images_shown(state))


def describe(state: dict) -> str:
    parts = [f"`.photo` {p}" for p in state.get("photos", []) if p[2] > 0 and p[3] > 0]
    parts += [f"an image ({i['id'] or 'no id'}, {i['label']!r}, {i['frame']})" for i in images_shown(state)]
    return ", ".join(parts)


def slug_of(card: dict) -> str:
    return str((card.get("person") or {}).get("slug"))


def short(rows: list[tuple]) -> str:
    return ", ".join(f"{s}:{h or '-'}:{'url' if u == photo_path(s) else (u or '-')}" for s, h, u in rows)


def fetch(url: str) -> tuple[int | None, str, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") if e.headers else "", b""
    except OSError as e:
        return None, repr(e), b""


# --- the verdict ----------------------------------------------------------------------------------------------------

def judge(ui: UiResult, d: Path, tap: PhotoTap, routes: dict, files: dict[str, bytes]) -> tuple[list[str], list[str],
                                                                                                 dict]:
    phone: list[str] = []
    seam: list[str] = []
    facts: dict = {}
    cards = [c for c in read_jsonl(d / "cards.jsonl") if c.get("kind") == "person"]
    renders: dict[str, float] = {}
    for r in read_jsonl(d / "renders.jsonl"):
        renders.setdefault(r["id"], ts(r["rendered_at"]))
    by_slug: dict[str, list[dict]] = {}
    for c in cards:
        by_slug.setdefault(slug_of(c), []).append(c)
    pixels = {s: [r for r in ui.all("photo_pixels") if r.get("slug") == s] for s in SLUGS}
    looks = {s: Looks(ui, s) for s in SLUGS}

    for c in cards:
        r = renders.get(c["id"])
        after = "never" if r is None else f"{r - ts(c['emitted_at']):+.2f} s"
        print(f"  card {c['id']} {slug_of(c)} heard={c.get('heard')} photo_url={c.get('photo_url')} emitted "
              f"{c['emitted_at'][11:23]} rendered {after}")
    for r in tap.requests:
        print(f"  load {r['method']} {r['path']} at {local(r['at'])[11:23]} status {r['status']} {r['type']} "
              f"{r['bytes']} B, done {local(r['done'])[11:23] if r['done'] else 'never'}"
              + (f", held until {local(r['sent'])[11:23]}" if r['sent'] and r['sent'] - r['at'] > 1 else ""))
    for s, rows in pixels.items():
        for p in rows:
            print(f"  pixels {s} at {p['at'][11:23]} top {p['top']:.0f} bottom {p['bottom']:.0f} frame {p['frame']}")

    # The server's seams (w4), which the phone's half relies on.
    got = [(slug_of(c), c.get("heard"), c.get("photo_url")) for c in cards]
    want = [(s, h, want_url(s)) for s, h in EXPECTED]
    if got != want:
        seam.append(f"person cards (slug:heard:photo_url, url = /people/<slug>/photo) are [{short(got)}]; want "
                    f"[{short(want)}]")
    for slug in SLUGS:
        status, ctype, body = routes[slug]
        if slug in files:
            if status != 200 or ctype.split(";")[0].strip() != "image/png" or body != files[slug]:
                seam.append(f"GET {photo_path(slug)} answered {status} {ctype} ({len(body)} B); want 200 image/png "
                            f"with the file's {len(files[slug])} B")
        elif status != 404:
            seam.append(f"GET {photo_path(slug)} answered {status}; want 404 "
                        f"({'no photo' if SRC[slug] is None else 'its file is missing'})")

    # 1. Every person card rendered, every person shown.
    for c in cards:
        emitted, r = ts(c["emitted_at"]), renders.get(c["id"])
        if r is None:
            phone.append(f"person card {c['id']} ({slug_of(c)}) was never rendered on the phone")
        elif r - emitted > RENDER_MAX_S:
            phone.append(f"person card {c['id']} ({slug_of(c)}) rendered {r - emitted:.1f} s after its emission "
                         f"(bar {RENDER_MAX_S:.0f} s)")
    for slug, cs in by_slug.items():
        if slug not in looks:
            continue
        emitted = ts(cs[0]["emitted_at"])
        seen = looks[slug].first(lambda s: s["cards"] >= 1)
        if seen is None or seen[0] - emitted > RENDER_MAX_S + SLACK_S:
            phone.append(f"`person.{slug}` "
                         + ("never showed" if seen is None else f"showed {seen[0] - emitted:.1f} s after its card")
                         + f" (bar {RENDER_MAX_S:.0f} s)")

    # 2. Wren: the photo, drawn, before `rendered`; and on the second card too.
    wren = by_slug.get(WREN, [])
    if wren:
        first = ts(wren[0]["emitted_at"])
        loads = tap.loads(photo_path(WREN))
        ok = [r for r in loads if r["status"] == 200 and r["done"]]
        seen = looks[WREN].first(lambda s: photos_shown(s) > 0, after=first)
        drawn = next((ts(p["at"]) for p in pixels[WREN] if p["bottom"] - p["top"] >= CONTRAST), None)
        if seen is None:
            phone.append(f"`person.{WREN}.photo` never showed with a non-zero frame (the card's photo_url "
                         f"{wren[0].get('photo_url')!r}; the phone "
                         + ("made no request for it)" if not loads else
                            f"loaded it {len(loads)} time(s), status {[r['status'] for r in loads]})"))
        elif seen[0] - first > RENDER_MAX_S + SLACK_S:
            phone.append(f"`person.{WREN}.photo` first showed {seen[0] - first:.1f} s after the card "
                         f"(bar {RENDER_MAX_S:.0f} s)")
        if seen is not None and drawn is None:
            phone.append(f"the screen inside `person.{WREN}.photo` never showed the photo (top/bottom luminance "
                         f"{[(round(p['top']), round(p['bottom'])) for p in pixels[WREN]]}; want the top darker by "
                         f"{CONTRAST:.0f})")
        elif drawn is not None and drawn - first > RENDER_MAX_S + PIXEL_SLACK_S:
            phone.append(f"Wren's photo drew {drawn - first:.1f} s after the card (bar {RENDER_MAX_S:.0f} s)")
        if loads and not ok:
            phone.append(f"the phone's loads of {photo_path(WREN)} got {[r['status'] for r in loads]}, none whole")
        if ok:
            done = ok[0]["done"]
            for c in wren:
                r = renders.get(c["id"])
                if r is not None and r < done:
                    phone.append(f"Wren's card {c['id']} was reported rendered {done - r:.2f} s before its photo's "
                                 "last byte went to the phone")
        if len(wren) > 1 and renders.get(wren[1]["id"]) is not None:
            r2 = renders[wren[1]["id"]]
            both = looks[WREN].first(lambda s: s["cards"] >= 1 and photos_shown(s) >= s["cards"], after=r2 + 1.0,
                                     before=r2 + RENDER_MAX_S)
            if both is None:
                phone.append(f"after Wren's second card was rendered, no look within {RENDER_MAX_S:.0f} s showed as "
                             "many Wren photos as Wren cards")
        facts["wren"] = (drawn - first) if drawn is not None else None

    # 3. No photo: no load, never a picture.
    for slug in (ODILE, CASPIAN):
        if tap.loads(photo_path(slug)):
            phone.append(f"the phone asked for {photo_path(slug)}, though {slug} has no photo_url")
        bad = looks[slug].first(pictured)
        if bad:
            phone.append(f"{slug}'s card (no photo) showed {describe(bad[1])} at {local(bad[0])[11:23]}")

    # 4. A load that fails: rendered after it, and never a broken image once it is over.
    ottoline = by_slug.get(OTTOLINE, [])
    if ottoline:
        loads = tap.loads(photo_path(OTTOLINE))
        if not loads:
            phone.append(f"the phone never asked for {photo_path(OTTOLINE)} (the card's photo_url "
                         f"{ottoline[0].get('photo_url')!r})")
        elif loads[0]["done"] is None:
            phone.append(f"the phone's load of {photo_path(OTTOLINE)} never finished at the proxy")
        else:
            done = loads[0]["done"]
            r = renders.get(ottoline[0]["id"])
            if r is not None and r < done:
                phone.append(f"Ottoline's card was rendered {done - r:.2f} s before its failed load's last byte went "
                             "to the phone")
            bad = looks[OTTOLINE].first(pictured, after=done + SLACK_S)
            if bad:
                phone.append(f"after its photo failed to load, Ottoline's card showed {describe(bad[1])} at "
                             f"{local(bad[0])[11:23]} (never a broken image)")

    # 5. A load over 3 s: rendered without the photo, after 3 s, before the photo could arrive.
    linnea = by_slug.get(LINNEA, [])
    if linnea:
        loads = tap.loads(photo_path(LINNEA))
        r = renders.get(linnea[0]["id"])
        emitted = ts(linnea[0]["emitted_at"])
        if not loads:
            phone.append(f"the phone never asked for {photo_path(LINNEA)} (the card's photo_url "
                         f"{linnea[0].get('photo_url')!r})")
        elif r is not None:
            asked = loads[0]["at"]
            released = loads[0]["sent"] or asked + HOLD_S
            # The card cannot show before its emission, so 3 s after it first showed is at least 3 s after emission.
            if r < emitted + SLOW_S - SLACK_S:
                phone.append(f"Linnea's card was rendered {r - emitted:.2f} s after its emission, before "
                             f"{SLOW_S:.0f} s without its photo had passed since it first showed (rendered: once the "
                             f"photo has drawn, or no photo {SLOW_S:.0f} s after the card first showed)")
            elif r >= released:
                phone.append(f"Linnea's card was rendered {r - emitted:.1f} s after its emission, only once the proxy "
                             f"let its photo's request through ({released - emitted:.1f} s): it waited on the photo "
                             f"past {SLOW_S:.0f} s")
            else:
                # No photo from the render on, through 3 s after the held photo was let through: a photo that arrives
                # after those 3 s is not drawn on that card.
                until = released + SLOW_S
                watched = looks[LINNEA].end
                bad = looks[LINNEA].first(pictured, after=r + SLACK_S, before=until)
                shown = looks[LINNEA].first(lambda s: s["cards"] >= 1, after=until - SLACK_S, before=until)
                if bad:
                    when = "while its photo was held" if bad[0] < released else "after its late photo was let through"
                    phone.append(f"Linnea's card, rendered without its photo, showed {describe(bad[1])} at "
                                 f"{local(bad[0])[11:23]} {when} (a photo arriving after the 3 s is not drawn)")
                elif watched < until:
                    phone.append(f"the UI test stopped watching {until - watched:.1f} s too early to see Linnea's card "
                                 f"for {SLOW_S:.0f} s after her held photo was let through")
                elif shown is None:
                    phone.append(f"Linnea's card was gone from the screen {SLOW_S:.0f} s after her held photo was let "
                                 "through (no look showed `person.linnea-strand` then)")
            facts["linnea"] = r - emitted
    return phone, seam, facts


def main() -> None:
    with IosRun(CHECK) as run:
        clip, ref, people, files = write_inputs(run)
        home = run.home("personal")
        env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
        with server(env, "--stt", f"script:{ref}", "--listener", "off", "--host", "127.0.0.1") as srv:
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            with PhotoTap(port, {photo_path(LINNEA)}, HOLD_S) as tap:
                ui = run.ui_test("T4PPhonePhoto", "testPersonPhotos",
                                 app_env(tap.ws, clip, CHECK_SLUGS=",".join(SLUGS), CHECK_WATCH_SECONDS=WATCH_S,
                                         CHECK_POLL=POLL_S, CHECK_CONTRAST=CONTRAST), timeout=WATCH_S + 100)
            routes = {slug: fetch(f"{srv['url']}{photo_path(slug)}") for slug in SLUGS}
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        if tap.errors:
            fail(f"the proxy in front of the server failed: {tap.errors[:3]}")
        d = find_session(home)
        if d is None:
            fail("the server holds no session")
        phone, seam, facts = judge(ui, d, tap, routes, files)
        print(run.summary())
        problems = phone + [f"server seam (w4): {s}" for s in seam]
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"T4P a person's photo on the phone: Wren's photo drew {facts.get('wren', 0):.1f} s after the card and was "
           f"rendered after its last byte, on both Wren cards; Odile, Caspian and Ottoline's failed load show no "
           f"picture; Linnea's held photo: rendered without it {facts.get('linnea', 0):.1f} s after her card, and "
           f"not drawn {SLOW_S:.0f} s after it was let through")


if __name__ == "__main__":
    main()
