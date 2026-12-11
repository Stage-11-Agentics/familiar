"""W14 Pages: a talk page is made from an attended record once its talk has ended, on the server's clock, and not
before; the model's reply is checked and, when it fails, asked once more with what failed; the page's card reaches the
live session; his copy is served on the tailnet with what the page was unsure of, the shared copy without it; sharing
puts exactly that copy on the host; the speaker's seal re-publishes it; and a shared page the speaker has not seen
comes down 14 days after the talk, on a simulated clock. With node on the machine, the Worker's own tests run too.

    checks/on_atlas.sh w14_pages.py

The Messages API is a local recorder (no model, no spend); the host is a local stand-in for the Worker's admin API.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import http.server
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib  # noqa: E402

Z = dt.timezone(dt.timedelta(hours=-8))
T0 = dt.datetime(2026, 12, 5, 16, 30, tzinfo=Z)
END = T0 + dt.timedelta(minutes=30)
SPEECH = ("Models keep their character across long contexts when the training rewards a stable second answer and "
          "not a polished first one, so we measured how often the second answer changes under pressure.")
ASKED = "What happens if you train on the second answer only?"


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat()


def record(rid: str) -> dict:
    lines = [{"start": at(20 + i * 40), "end": at(50 + i * 40), "who": "stage", "text": SPEECH, "id": f"l{i}"}
             for i in range(12)]
    lines.append({"start": at(500), "end": at(506), "who": "room", "text": ASKED, "id": "q1"})
    return {"id": rid, "talk": {"title": f"The Second Answer ({rid})", "track": "Memory", "stage": "Stage 1",
                                "starts_at": T0.isoformat(), "ends_at": END.isoformat(),
                                "speakers": [{"slug": "ada", "name": "Ada Specimen",
                                              "links": [{"kind": "site", "url": "https://ada.example/"}]}]},
            "arrived_at": T0.isoformat(), "left_at": END.isoformat(), "finished": True, "kept": None, "chatham": False,
            "lines": lines, "gaps": [{"start": at(900), "end": at(1080), "why": "left_out"}],
            "talk_cards": [{"id": "c9", "at": at(880), "n": 1, "minutes": 15, "question": "Ask about drift.",
                            "lines": [{"agent": "gregorovich", "text": "Is a stable answer a true one?"},
                                      {"agent": "phosphor", "text": "Measure the third answer."}]}]}


GOOD = {"five_lines": ["One.", "Two.", "Three.", "Four.", "Five."],
        "shape": [{"start": "00:00", "end": "08:00", "label": "The talk", "kind": "talk"},
                  {"start": "08:00", "end": "15:00", "label": "Questions", "kind": "qa"},
                  {"start": "15:00", "end": "18:00", "label": "Left out", "kind": "gap"},
                  {"start": "18:00", "end": "30:00", "label": "The end", "kind": "talk"}],
        "claims": [{"at": "00:40", "head": "A stable second answer.", "body": "It was measured under pressure."}],
        "words": [], "lines": [{"text": "the training rewards a stable second answer", "at": "00:20"}],
        "room": [{"about": "Training on the second answer", "asked": ASKED, "answer": "Not yet tried.", "at": "08:20"}],
        "open_questions": [{"by": "GregorOvich", "text": "Is a stable answer a true one?"}],
        "one_move_away": {"by": "Phosphor", "text": "Measure the third answer."}, "mentioned": [],
        "check": [{"at": "01:00", "heard": "Wren", "why": "could not confirm"}]}
BAD = {**GOOD, "five_lines": GOOD["five_lines"][:4]}


class Host:
    """The Worker's admin API as a local stand-in: PUT keeps the bytes, DELETE takes a token down for good."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.auth: set[str] = set()
        self.expiry: dict[str, str | None] = {}                  # the last X-Expires-At each path was put with

    def __enter__(self) -> "Host":
        host = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a) -> None:
                pass

            def answer(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_PUT(self) -> None:
                host.auth.add(self.headers.get("Authorization") or "")
                token = self.path.rsplit("/", 1)[-1].removesuffix(".txt")
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if token in host.deleted:
                    return self.answer(409, {"ok": False, "error": "gone"})
                host.objects[self.path] = body
                host.expiry[self.path] = self.headers.get("X-Expires-At")
                self.answer(200, {"ok": True})

            def do_DELETE(self) -> None:
                host.auth.add(self.headers.get("Authorization") or "")
                token = self.path.rsplit("/", 1)[-1]
                host.deleted.append(token)
                host.objects = {k: v for k, v in host.objects.items() if f"/{token}" not in k}
                self.answer(200, {"ok": True})

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"


def http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if resp.headers.get_content_type() == "application/json" else raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw


def state(home: Path, rid: str) -> dict:
    return json.loads((home / "personal" / "pages" / rid / "page.json").read_text())


def wait_for(what: str, test, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while not test():
        if time.monotonic() > deadline:
            lib.fail(f"{what} within {timeout:.0f} s")
        time.sleep(0.2)


def worker_tests() -> str:
    """The Worker's own tests (local wrangler dev, a SQLite Durable Object), when node is on this machine."""
    if not shutil.which("node") or not shutil.which("npm"):
        return "the Worker's own tests skipped here (no node on this machine)"
    cp = subprocess.run(["bash", str(lib.REPO / "cloudflare" / "pages" / "test" / "run.sh")], capture_output=True,
                        text=True, timeout=600)
    if cp.returncode != 0:
        lib.fail("the Worker's tests failed: " + (cp.stdout + cp.stderr)[-900:])
    passed = next((ln for ln in cp.stdout.splitlines() if "pass" in ln and "ℹ" in ln), "pass")
    return f"the Worker's own tests pass ({passed.replace('ℹ', '').strip()})"


def main() -> None:
    replies = {"failed these checks": json.dumps(GOOD), "<talk>": json.dumps(BAD)}   # order: the retry first
    with lib.temp_home("familiar-w14-pages-") as home, lib.Recorder(replies) as rec, Host() as host:
        (home / "personal" / "attended").mkdir(parents=True)
        for rid in ("talk-a", "talk-b"):
            (home / "personal" / "attended" / f"{rid}.json").write_text(json.dumps(record(rid)))
        # An earlier talk, over before the first clock, with too little heard: the maker writes it `skipped` with no
        # request, which shows its pass ran while talk-a and talk-b were still waiting.
        early = record("talk-early")
        early["talk"].update(starts_at=(T0 - dt.timedelta(hours=1)).isoformat(),
                             ends_at=(T0 - dt.timedelta(minutes=30)).isoformat())
        early.update(arrived_at=early["talk"]["starts_at"], left_at=early["talk"]["ends_at"], gaps=[], talk_cards=[],
                     lines=[{"start": (T0 - dt.timedelta(minutes=50)).isoformat(), "who": "stage", "text": "Hello."}])
        (home / "personal" / "attended" / "talk-early.json").write_text(json.dumps(early))
        key = home / "pages.env"
        key.write_text("PAGES_ADMIN_TOKEN=check-admin-secret\n")
        base = lib.check_env(home, extra={**rec.env(home), "FAMILIAR_PAGES": "on", "FAMILIAR_PAGES_HOST": host.url,
                                          "FAMILIAR_PAGES_KEY_FILE": str(key),
                                          "FAMILIAR_EVENT": "the conference"})
        base.pop("FAMILIAR_PAGES_MODEL", None)                # the production model's name goes out, to the recorder

        # 1. A minute before the talk ends on the server's clock: nothing is asked and no page exists.
        with lib.server({**base, "FAMILIAR_CLOCK": (END - dt.timedelta(minutes=1)).isoformat()},
                        "--stt", "off", "--listener", "off") as info:
            wait_for("the maker's first pass", lambda: (home / "personal" / "pages" / "talk-early" / "page.json")
                     .exists(), 20)
            code, listed = http_json(info["url"] + "/pages")
            if code != 200 or [(p["id"], p["state"], p["reason"]) for p in listed["pages"]] != [
                    ("talk-early", "skipped", "too_little_heard")] or rec.requests:
                lib.fail(f"before the talk ended: /pages {code} {listed}, {len(rec.requests)} model requests")

        # 2. A minute after: both pages are made (each asked twice: the first reply fails a check), carded, served.
        with lib.server({**base, "FAMILIAR_CLOCK": (END + dt.timedelta(minutes=1)).isoformat()},
                        "--stt", "off", "--listener", "off") as info:
            async def phone() -> list[dict]:
                async with lib.Client(info["ws"]) as c:
                    await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file",
                                 sample_rate=16000)
                    await c.expect("started", timeout=10)
                    first = await c.wait("card", timeout=60, kind="page")
                    await c.wait("card", timeout=60, since=c.seen.index(first) + 1, kind="page")
                    return [m for m in c.seen if m.get("type") == "card" and m.get("kind") == "page"]
            cards = asyncio.run(phone())
            if sorted(c["page"]["id"] for c in cards) != ["talk-a", "talk-b"]:
                lib.fail(f"the page cards were {[c.get('page') for c in cards]}")
            if any(len(c["text"].split()) >= 40 or "1 name to check" not in c["text"] for c in cards):
                lib.fail(f"a page card's text: {[c['text'] for c in cards]}")
            asks = rec.requests
            if len(asks) != 4 or {r["model"] for r in asks} != {"claude-opus-5-5"}:
                lib.fail(f"expected 4 requests to claude-opus-5-5 (two per page), got "
                         f"{[(r.get('model'), len(r.get('messages') or [])) for r in asks]}")
            user = asks[0]["messages"][0]["content"]
            for must in ("<talk>", "Ada Specimen", "STAGE: Models keep", f"ROOM: {ASKED}", "left out at the speaker",
                         "GregorOvich: Is a stable answer", "Scheduled: Sat Dec 5, 4:30–5:00 PM"):
                if must not in user:
                    lib.fail(f"the composing request lacks {must!r}")
            again = asks[1]["messages"][-1]["content"]
            if "five_lines must be exactly five" not in again or len(asks[1]["messages"]) != 3:
                lib.fail(f"the second request did not carry what failed: {again[:200]}")
            if asks[0].get("output_config", {}).get("effort") != "high":
                lib.fail(f"the composing request's effort: {asks[0].get('output_config')}")
            page = cards[0]["page"]
            code, mine = http_json(info["url"] + page["read_url"])
            if code != 200 or "What this page was unsure of" not in mine or "<script" in mine:
                lib.fail(f"his copy at {page['read_url']}: {code}")
            code, text = http_json(info["url"] + page["read_url"] + ".txt")
            if code != 200 or not str(text).startswith("# The Second Answer"):
                lib.fail(f"the plain text: {code} {str(text)[:80]}")

            shared = {}
            for c in cards:
                code, shared[c["page"]["id"]] = http_json(f"{info['url']}/pages/{c['page']['id']}/share", "POST", {})
                if code != 200:
                    lib.fail(f"share {c['page']['id']}: {code} {shared[c['page']['id']]}")
            for rid, answer in shared.items():
                token = state(home, rid)["token"]
                local = (home / "personal" / "pages" / rid / "page.html").read_bytes()
                if answer["url"] != f"{host.url}/t/{token}" or host.objects.get(f"/admin/t/{token}") != local:
                    lib.fail(f"{rid}: the host does not hold exactly page.html at {answer['url']}")
                if b"What this page was unsure of" in local or b"Wren" in local:
                    lib.fail(f"{rid}: the shared copy carries what the page was unsure of")
                if f"/admin/t/{token}.txt" not in host.objects:
                    lib.fail(f"{rid}: the plain text was not put on the host")
                want = str(int((END + dt.timedelta(days=14)).timestamp()))
                if {host.expiry.get(f"/admin/t/{token}"), host.expiry.get(f"/admin/t/{token}.txt")} != {want}:
                    lib.fail(f"{rid}: the host was not given the page's expiry {want}: {host.expiry}")
            if host.auth != {"Bearer check-admin-secret"}:
                lib.fail(f"the host was called with {host.auth}")
            code, seen = http_json(f"{info['url']}/pages/talk-b/seen", "POST", {"changes": 1})
            token_b = state(home, "talk-b")["token"]
            if code != 200 or b"Seen by the speaker" not in host.objects[f"/admin/t/{token_b}"]:
                lib.fail(f"seen did not re-publish talk-b: {code} {seen}")
            if host.expiry.get(f"/admin/t/{token_b}") is not None:
                lib.fail(f"talk-b, seen, was put again with an expiry: {host.expiry}")

        # 3. Fifteen days after the talk on the server's clock: the unseen shared page comes down; the seen one stays.
        with lib.server({**base, "FAMILIAR_CLOCK": (END + dt.timedelta(days=15)).isoformat()},
                        "--stt", "off", "--listener", "off"):
            wait_for("talk-a taken down", lambda: state(home, "talk-a").get("state") == "down", 20)
            token_a = state(home, "talk-a")["token"]
            if host.deleted != [token_a] or state(home, "talk-b")["state"] != "made":
                lib.fail(f"after 15 days: deleted {host.deleted}, talk-b {state(home, 'talk-b')['state']}")
            if state(home, "talk-a").get("down_reason") != "expired":
                lib.fail(f"talk-a came down for {state(home, 'talk-a').get('down_reason')}")
        if len(rec.requests) != 4:
            lib.fail(f"a made page was asked for again: {len(rec.requests)} requests")
        worker = worker_tests()
    lib.passed("a page waits for its talk to end on the server's clock, a failed check is asked again with what "
               "failed, both pages carded once, his copy keeps what it was unsure of and the shared copy is exactly "
               "page.html without it, put with its expiry (cleared once seen), the seal re-publishes, an unseen page "
               f"comes down after 14 days; {worker}")


if __name__ == "__main__":
    main()
