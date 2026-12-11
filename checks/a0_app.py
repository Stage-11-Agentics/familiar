"""A0 The app builds and starts a session.

On Atlas, through the harness (checks/ios.py): the app and checks/ios mirrored into a build workspace, `xcodegen
generate` there, the generated project's FamiliarChecks target a UI-testing bundle compiling exactly checks/ios/*.swift,
build-for-testing the Familiar scheme, a fresh simulator. Launched with no autostart (FAMILIAR_RESET=1,
FAMILIAR_STILL=1, a generated tone as the file input, a `--stub` server), the UI test takes the ordinary path: the
start screen offers the agent (`agent.gregorovich`, `agent.phosphor`) and Start, and no realm or mode choice (no
`realm.` or `mode.` identifier; Atin, Nov 30, items 1 and 3); "Knows you" (`canon.knows`) is text, not a button (item
2); the test taps Start. The app goes live: the accessibility values of `status.connection` and `input.live` are
`live` and `file:<basename>`; the server's session began after the Start tap, and its session.json says the
defaults: realm personal, agent gregorovich, canon private, mode casual. The built app is
com.gregorovich.familiar, display name Familiar, iOS 26.0, background mode audio. The run leaves the sources as it
found them: no tracked file under ios/ or checks/ios changed or deleted, in the tree or in the build's copy (the union
of the paths before and after), and anything the build writes under ios/ (the generated .xcodeproj included) is
git-ignored.

Run: `checks/on_atlas.sh a0_app.py` (from any machine) or `uv run --frozen python checks/a0_app.py` on Atlas.
Budget: the harness's one deadline, 270 s from start, a cold build (empty derived data) included; about 60 s warm.
"""
import plistlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import (
    BUNDLE_ID,
    CHECK_SOURCES,
    TEST_TARGET,
    IosRun,
    app_env,
    find_session,
    ios_dir,
    local,
    not_ignored,
    require_app,
    require_atlas,
    session_meta,
    snapshot,
    tree_root,
    ts,
)
from lib import check_env, fail, passed, server, write_wav

CHECK = "a0_app.py"


def differs(a: dict[str, str], b: dict[str, str]) -> list[str]:
    """Every path in either snapshot whose content is not the same in both (changed, deleted or added)."""
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def source_problems(app_dir: Path, app_before: dict[str, str], app_after: dict[str, str], built_app: dict[str, str],
                    checks_before: dict[str, str], checks_after: dict[str, str],
                    built_checks: dict[str, str]) -> list[str]:
    """What the run did to the sources, judged by the .gitignore rules of the app's tree (and the repo's for
    checks/ios): a tracked file changed or deleted anywhere, or a file the build wrote that git would see."""
    root = tree_root(app_dir)
    app_rel = str(app_dir.relative_to(root))
    checks_rel = str(CHECK_SOURCES.relative_to(tree_root(CHECK_SOURCES)))
    in_tree = differs(app_before, app_after)
    in_build = differs(app_before, built_app)
    tracked = set(not_ignored(root, sorted({f"{app_rel}/{k}" for k in in_tree + in_build})))
    out = []
    for k in in_tree:
        if f"{app_rel}/{k}" in tracked:
            out.append(f"{app_rel}/{k} {'changed' if k in app_after else 'deleted'} in the tree")
    for k in in_build:
        if f"{app_rel}/{k}" not in tracked:
            continue
        if k in app_before:
            out.append(f"{app_rel}/{k} {'changed' if k in built_app else 'deleted'} by the build")
        else:
            out.append(f"{app_rel}/{k} written by the build and not git-ignored (add it to .gitignore)")
    for k in differs(checks_before, checks_after):
        out.append(f"{checks_rel}/{k} {'changed' if k in checks_after else 'deleted'} in the tree")
    for k in differs(checks_before, built_checks):
        out.append(f"{checks_rel}/{k} differs in the build's copy")
    return out


def main() -> None:
    require_atlas(CHECK)
    app_dir = require_app()
    app_before, checks_before = snapshot(app_dir), snapshot(CHECK_SOURCES)

    with IosRun(CHECK) as run:
        built = run.built_app()
        info = plistlib.loads((built / "Info.plist").read_bytes())
        if "audio" not in (info.get("UIBackgroundModes") or []):
            fail(f"the built app's UIBackgroundModes is {info.get('UIBackgroundModes')}; it must include `audio`")
        if info.get("CFBundleDisplayName") != "Familiar":
            fail(f"display name is {info.get('CFBundleDisplayName')!r}, not 'Familiar'")
        if str(info.get("MinimumOSVersion")) != "26.0":
            fail(f"MinimumOSVersion is {info.get('MinimumOSVersion')!r}, not 26.0")
        if not list(run.products().glob(f"**/{TEST_TARGET}.xctest")):
            fail(f"no {TEST_TARGET}.xctest was built (the scheme Familiar must test FamiliarChecks)")

        clip = write_wav(run.dir / "a0-clip.wav", 20)       # a tone: the `--stub` server needs no speech
        home = run.home("a0")
        env = check_env(home)
        with server(env, "--stub", "--host", "127.0.0.1") as srv:
            ui = run.ui_test("A0AppStarts", "testOrdinaryStartGoesLive", app_env(srv["ws"], clip, autostart=False),
                             timeout=150)

        if not ui.ok:
            fail(f"the app did not start a session through Start: {ui.why()}")
        screen = ui.need("start_screen", "the start screen's identifiers")
        choices = [i for i in screen["ids"] if i.startswith(("realm.", "mode."))]
        if choices:
            fail(f"the start screen still offers {choices}; Atin, Nov 30: no realm or mode choice")
        missing = [i for i in ("agent.gregorovich", "agent.phosphor", "session.start", "canon.knows")
                   if i not in screen["ids"]]
        if missing:
            fail(f"the start screen lacks {missing} (it shows {screen['ids']})")
        if screen.get("knows_button") or not screen.get("knows_text"):
            fail(f"`canon.knows` must be plain text, not a button (text {screen.get('knows_text')}, button "
                 f"{screen.get('knows_button')})")
        tapped = ui.need("start", "the session.start tap")
        connection = ui.need("connection", "status.connection")["value"]
        if connection != "live":
            fail(f"status.connection's accessibility value is {connection!r}, not `live`")
        shown = ui.need("input", "input.live")["value"]
        if shown != f"file:{clip.name}":
            fail(f"input.live's accessibility value is {shown!r}, not `file:{clip.name}`")
        d = find_session(home)
        if d is None:
            fail("the server holds no session: the app went `live` without a `start` it answered")
        meta = session_meta(d)
        if ts(meta["started_at"]) < ts(tapped["start"]):
            fail(f"the server's session started at {meta['started_at']}, before the session.start tap "
                 f"({local(ts(tapped['start']))}): the app started a session by itself (no FAMILIAR_AUTOSTART was set)")

        built_app, built_checks = snapshot(run.mirror / "ios"), snapshot(run.mirror / "checks" / "ios")
        generated = [k for k in built_app if k.startswith(run.project.name + "/")]
        problems = source_problems(app_dir, app_before, snapshot(app_dir), built_app, checks_before,
                                   snapshot(CHECK_SOURCES), built_checks)
        if problems:
            fail(f"the run left the sources changed: {'; '.join(problems[:6])}")

        want = {"realm": "personal", "agent": "gregorovich", "canon": "private", "mode": "casual"}
        wrong = {k: meta.get(k) for k, v in want.items() if meta.get(k) != v}
        if wrong:
            fail(f"session.json {wrong}; nothing was picked, and the defaults are {want}")
        print(f"session {meta['session_id']}: {want}, started on the Start tap; input {shown}; {TEST_TARGET} compiles "
              f"the {len(run.check_sources)} files of checks/ios; {len(generated)} generated project files ignored")
        print(run.summary())
    passed(f"A0 the app at {ios_dir()} builds, starts with one Start (no realm or mode choice), and goes live on a "
           f"{meta['input']!s} input; bundle {BUNDLE_ID}")


if __name__ == "__main__":
    main()
