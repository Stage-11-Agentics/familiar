"""W14 Pages on the phone: a talk page's card, READ and SHARE CODE (docs/research/w14-pagesbuild.md, seat W14 Pages
Build; Atin, Wed Dec 2, 10:38 PM: "Really cool HTML pages that capture summaries of that talk"; the Captain, 11:54 PM:
SHARE CODE reviews unsure names first).

One personal session against `serve --stt off --listener off` with FAMILIAR_PAGES=on and the fake model: one attended
record for a talk that ended ten minutes before the run, so the maker's first pass makes its page (one name unsure, as
every fake page has) before the phone connects, and the session's start cards it. The host is a local stand-in for the
Worker's admin API (checks/w14_pages.py's `Host`); the app reaches the server through checks/w14_leave_phone.py's proxy,
which notes every HTTP request the app (and Safari's view) makes. Asserted:

1. The page card shows in the feed with the page's own card text, and opens in full headed TALK PAGE with READ and
   SHARE CODE directly under it: two cells side by side in one row, READ first, each 44 pt high and of equal width.
2. SHARE CODE, with a name unsure and his copy never opened, shows the review first: his copy in a web view at the first
   unsure name (`#unsure-1`), and SHARE ANYWAY; SHARE ANYWAY shows the code. Read back from a screenshot with Core
   Image's QR detector, the code is the page's address on the host (`<host>/t/<token>`), the code's Debug value is the
   same, the title is the page's and the status reads TALK PAGE. The host was put the page with the admin key.
3. SHARE CODE again shows the same code at once and never the review (the address is kept by page id).
4. READ opens his copy (`/pages/<token>` on the server) in Safari's view over the card; DONE returns to the card, and
   Safari's view fetched that page through the proxy.
5. On the server: `page.json` is `made` and `carded_at` (the phone's own render of the card), its card is the session's
   (`card_keys`), its `url` is the code's and `shared_at` is set; the app posted `/pages/<id>/share` twice.

Run: `checks/on_atlas.sh w14_pages_phone.py` or `uv run --frozen python checks/w14_pages_phone.py` on Atlas.
Budget: about 60 s plus the build, within the harness's one 270 s deadline.
"""
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, find_session, local
from lib import check_env, fail, passed, write_wav
from w14_leave_phone import Proxy
from w14_pages import SPEECH, Host

CHECK = "w14_pages_phone.py"
RID = "phone-talk"
TITLE = "The Second Answer on the Phone"
KEY = "check-admin-secret"
KEY_H = 44.0


def record() -> dict:
    """A talk that ended ten minutes ago, heard whole: twelve stage lines of SPEECH, one question from the room."""
    z = dt.datetime.now().astimezone().tzinfo
    t0 = (dt.datetime.now(z) - dt.timedelta(minutes=40)).replace(microsecond=0)
    end = t0 + dt.timedelta(minutes=30)

    def at(s: float) -> str:
        return (t0 + dt.timedelta(seconds=s)).isoformat()
    lines = [{"start": at(20 + i * 40), "end": at(50 + i * 40), "who": "stage", "text": SPEECH, "id": f"l{i}"}
             for i in range(12)]
    return {"id": RID, "talk": {"title": TITLE, "track": "Memory", "stage": "Stage 1",
                                "starts_at": t0.isoformat(), "ends_at": end.isoformat(),
                                "speakers": [{"slug": "ada", "name": "Ada Specimen",
                                              "links": [{"kind": "site", "url": "https://ada.example/"}]}]},
            "arrived_at": t0.isoformat(), "left_at": end.isoformat(), "finished": True, "kept": None,
            "chatham": False, "lines": lines, "gaps": [], "talk_cards": []}


def judge_phone(ui: UiResult, state: dict, host_url: str, server_origin: str) -> list[str]:
    problems: list[str] = []
    card = ui.need("card", "the page card in the feed")
    want_text = f"Talk page ready: {TITLE}, Ada Specimen. 1 name to check before sharing."
    if not card.get("arrived") or card.get("text") != want_text:
        problems.append(f"the feed's page card read {card.get('text')!r}; want {want_text!r}")
    full = ui.need("full", "the card in full")
    read, share = full.get("read") or [], full.get("share") or []
    if not (full.get("kind") or "").startswith("TALK PAGE · "):              # the kind, then the card's time
        problems.append(f"the card in full is headed {full.get('kind')!r}; want TALK PAGE · <time>")
    if len(read) != 4 or len(share) != 4:
        problems.append(f"READ {read} or SHARE CODE {share} was not found under the card")
    else:
        if not (read[0] < share[0] and abs(read[1] - share[1]) <= 1 and abs(read[2] - share[2]) <= 1):
            problems.append(f"READ {read} and SHARE CODE {share} are not two equal cells in one row, READ first")
        if abs(read[3] - KEY_H) > 1 or abs(share[3] - KEY_H) > 1:
            problems.append(f"the keys are {read[3]:.1f} and {share[3]:.1f} pt high; want {KEY_H:.0f}")
    review = ui.need("review", "the review")
    if not (review.get("shown") and review.get("web") and str(review.get("url", "")).endswith("#unsure-1")
            and not review.get("code")):
        problems.append(f"SHARE CODE's review: {review}; want the web view at #unsure-1 and SHARE ANYWAY, no code")
    url = state.get("url") or ""
    want_url = f"{host_url}/t/{state.get('token')}"
    for key in ("code", "again"):
        got = ui.need(key, f"the code ({key})")
        if (got.get("showing"), got.get("decoded"), got.get("value"), got.get("title"), got.get("status")) != (
                True, want_url, want_url, TITLE, "TALK PAGE"):
            problems.append(f"the code ({key}): {got}; want it to read back as {want_url!r}, the same Debug value, "
                            f"title {TITLE!r}, status TALK PAGE")
    if url != want_url:
        problems.append(f"page.json's url is {url!r}; want {want_url!r}")
    if ui.need("again", "").get("review"):
        problems.append("SHARE CODE showed the review again after the page was shared")
    rd = ui.need("read", "READ")
    want_web = f"{server_origin}/pages/{state.get('token')}"
    if (rd.get("safari"), rd.get("gone"), rd.get("back"), rd.get("web")) != (True, True, True, want_web):
        problems.append(f"READ: {rd}; want Safari's view of {want_web!r}, gone at DONE, the card back")
    return problems


def judge_server(state: dict, session: Path, proxy: Proxy, host: Host) -> list[str]:
    problems: list[str] = []
    if state.get("state") != "made" or not state.get("carded_at"):
        problems.append(f"page.json: state {state.get('state')!r}, carded_at {state.get('carded_at')!r}; want made "
                        "and carded (the phone drew its card)")
    if not any(k.startswith(session.name + "/") for k in state.get("card_keys") or []):
        problems.append(f"the page's cards {state.get('card_keys')} are not the session's ({session.name})")
    if not state.get("shared_at"):
        problems.append("page.json has no shared_at")
    shares = proxy.seen("POST", f"/pages/{RID}/share")
    if len(shares) != 2:
        problems.append(f"POST /pages/{RID}/share at {[local(t) for t in shares]}; want twice")
    if not proxy.seen("GET", f"/pages/{state.get('token')}"):
        problems.append(f"nothing fetched /pages/{state.get('token')} (READ, or the review) through the proxy")
    put = [p for p in host.objects if p.endswith(f"/{state.get('token')}")]
    if not put or host.auth != {f"Bearer {KEY}"}:
        problems.append(f"the host holds {sorted(host.objects)} put with {host.auth}; want the page, with the admin "
                        "key")
    return problems


def main() -> None:
    with IosRun(CHECK) as run, Host() as host:
        home = run.home("personal")
        (home / "personal" / "attended").mkdir(parents=True, exist_ok=True)
        (home / "personal" / "attended" / f"{RID}.json").write_text(json.dumps(record()))
        key = home / "pages.env"
        key.write_text(f"PAGES_ADMIN_TOKEN={KEY}\n")
        clip = write_wav(run.dir / "w14-pages-clip.wav", 40)
        env = check_env(home, extra={"FAMILIAR_PAGES": "on", "FAMILIAR_PAGES_MODEL": "fake",
                                     "FAMILIAR_PAGES_HOST": host.url, "FAMILIAR_PAGES_KEY_FILE": str(key),
                                     "FAMILIAR_EVENT": "the conference", "FAMILIAR_THRESHOLD": "off"})
        env.pop("FAMILIAR_CLOCK", None)
        with server(env) as srv:
            port = urlsplit(srv["ws"]).port
            if port is None:
                fail(f"the server's ready file names no port: {srv['ws']}")
            with Proxy(port) as proxy:
                origin = f"http://127.0.0.1:{urlsplit(proxy.ws).port}"
                ui = run.ui_test("W14Pages", "testTalkPageKeys",
                                 app_env(proxy.ws, clip, FAMILIAR_MODE="talk", CHECK_TITLE=TITLE), timeout=200)
        for t, method, path in proxy.requests:
            print(f"  request {local(t)} {method} {path}")
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        session = find_session(home)
        if session is None:
            fail("the server holds no session")
        state = json.loads((home / "personal" / "pages" / RID / "page.json").read_text())
        problems = judge_phone(ui, state, host.url, origin) + judge_server(state, session, proxy, host)
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"W14 pages on the phone: the page card in the feed opened in full as a talk page with READ and SHARE CODE "
           f"under it (two {KEY_H:.0f} pt cells, READ first); SHARE CODE reviewed the unsure name first (his copy at "
           f"#unsure-1), SHARE ANYWAY showed a code that reads back as {state['url']!r} (the host was put the page "
           "with the admin key); SHARE CODE again showed it at once with no review; READ opened his copy in Safari's "
           "view and DONE came back; page.json carded by the phone's own render, shared")


def server(env: dict):
    from lib import server as serve
    return serve(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1")


if __name__ == "__main__":
    main()
