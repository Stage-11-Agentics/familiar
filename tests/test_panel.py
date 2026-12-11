"""The panel is one static file: it must speak PROTOCOL.md's viewer messages and load nothing from outside."""
import re
import shutil
import subprocess

import pytest

from familiar.panel import INDEX_HTML


def test_panel_speaks_the_viewer_protocol():
    html = INDEX_HTML.read_text()
    for needle in ("watch", "rendered", "say", "ai_out", "ai_in", "session", "/ws"):
        assert needle in html, needle


def test_panel_loads_nothing_external():
    html = INDEX_HTML.read_text()
    assert not re.search(r"(src|href)=[\"']https?://", html)
    assert "@import" not in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_panel_script_parses(tmp_path):
    html = INDEX_HTML.read_text()
    js = html.split("<script>", 1)[1].split("</script>", 1)[0]
    f = tmp_path / "panel.js"
    f.write_text(js)
    assert subprocess.run(["node", "--check", str(f)], capture_output=True).returncode == 0
