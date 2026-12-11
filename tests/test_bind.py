"""A server listening on 0.0.0.0 on a host without a firewall would let any script on the local network open
wss://<LAN address>:8795/ws (no Origin) and watch or drive a session. So `familiar serve` listens on each `--host` it
is given and no other address, and serve.sh gives it loopback and the tailnet address it reads at each start, never
0.0.0.0. The deployed host itself is proven by checks/d1_deploy.py."""
import importlib.machinery
import importlib.util
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deploy"
_loader = importlib.machinery.SourceFileLoader("deploy_script_bind", str(SCRIPT))
_spec = importlib.util.spec_from_loader("deploy_script_bind", _loader)
deploy = importlib.util.module_from_spec(_spec)
_loader.exec_module(deploy)


def lan_address() -> str | None:
    """One of this machine's IPv4 addresses that is neither loopback nor the tailnet's (its LAN's), or None."""
    for argv in (["ifconfig"], ["ip", "-4", "-o", "addr"]):
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        for ip in re.findall(r"inet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", out):
            address = ipaddress.ip_address(ip)
            if not address.is_loopback and address not in ipaddress.ip_network("100.64.0.0/10"):
                return ip
    return None


def refused(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=3).close()
    except ConnectionRefusedError:
        return True
    return False


def test_serve_listens_on_each_address_it_is_given_and_on_no_other(tmp_path):
    ready = tmp_path / "ready.json"
    env = {k: v for k, v in os.environ.items() if k != "FAMILIAR_TAILNET_HOST"}
    env["FAMILIAR_HOME"] = str(tmp_path / "home")
    proc = subprocess.Popen([sys.executable, "-m", "familiar", "serve", "--host", "127.0.0.1", "--host", "::1",
                             "--port", "0", "--ready-file", str(ready), "--stt", "off", "--listener", "off"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 60
        while not ready.exists() and time.monotonic() < end and proc.poll() is None:
            time.sleep(0.05)
        info = json.loads(ready.read_text())
        port = int(info["url"].rsplit(":", 1)[1])
        assert info["url"] == f"http://127.0.0.1:{port}"            # loopback named first: the server's own URL
        for base in (f"http://127.0.0.1:{port}", f"http://[::1]:{port}"):
            with urllib.request.urlopen(base + "/healthz", timeout=5) as r:
                assert r.status == 200, base
        lan = lan_address()
        if lan is not None:
            assert refused(lan, port), f"the LAN address {lan} reached the server"
    finally:
        proc.terminate()
        proc.wait(20)


def test_serve_sh_binds_loopback_and_the_tailnet_address_never_0_0_0_0():
    assert "--host 0.0.0.0" not in deploy.SERVE_SH and deploy.SERVE_SH.count("--host ") == 2
    assert '--host 127.0.0.1 --host "$TS"' in deploy.SERVE_SH
    assert deploy.TAILNET_SH in deploy.SERVE_SH


def tailnet(tmp_path: Path, tool: str | None, wait: int = 0) -> subprocess.CompletedProcess:
    """serve.sh's tailnet lookup, alone, with FAMILIAR_TAILSCALE naming the CLI (a fake, or none)."""
    script = deploy.TAILNET_SH + 'echo "TS=$TS"\n'
    env = {**os.environ, "FAMILIAR_TAILSCALE": tool or str(tmp_path / "no-such-tailscale"),
           "FAMILIAR_TAILNET_WAIT": str(wait), "FAMILIAR_TAILNET_EVERY": "0.2"}
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)


def test_the_tailnet_address_is_read_at_each_start_and_none_means_no_start(tmp_path):
    fake = tmp_path / "tailscale"
    fake.write_text('#!/bin/sh\n[ "$1 $2" = "ip -4" ] && echo 100.64.12.34\n')
    fake.chmod(0o755)
    found = tailnet(tmp_path, str(fake))
    assert found.returncode == 0 and found.stdout.strip() == "TS=100.64.12.34"
    for out in ("", "10.0.0.23", "not an address"):                 # Tailscale down, or something else answering
        fake.write_text(f'#!/bin/sh\necho "{out}"\n')
        none = tailnet(tmp_path, str(fake))
        assert none.returncode != 0 and "TS=" not in none.stdout and "tailnet" in none.stdout, out
    assert tailnet(tmp_path, None).returncode != 0


def late_tailscale(tmp_path: Path, fails: int) -> Path:
    """A Tailscale CLI with no address for its first `fails` answers (a Mac just booted), then 100.64.12.34."""
    fake = tmp_path / "late-tailscale"
    fake.write_text(f"""#!/bin/sh
n=$(cat "{tmp_path}/asked" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "{tmp_path}/asked"
[ $n -gt {fails} ] && echo 100.64.12.34 || echo "Tailscale is stopped." >&2
""")
    fake.chmod(0o755)
    return fake


def test_after_a_reboot_serve_sh_waits_for_the_tailnet_address(tmp_path):
    """(Captain 3:29 PM) Tailscale has no address yet: serve.sh asks again (every 3 s) and starts once it has one."""
    found = tailnet(tmp_path, str(late_tailscale(tmp_path, 2)), wait=20)
    assert found.returncode == 0 and found.stdout.strip().endswith("TS=100.64.12.34"), found.stdout
    assert "waiting up to 20 s for the tailnet address" in found.stdout


def keeper_root(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    """A deploy root as the keeper finds it: serve.sh as deploy writes it, `current`, and a `uv` in $HOME/.local/bin
    (first on serve.sh's PATH) that records how it was asked to serve and says it is ready."""
    root, home = tmp_path / "root", tmp_path / "home"
    (root / "current").mkdir(parents=True)
    (root / "serve.sh").write_text(deploy.SERVE_SH)
    (root / "serve.sh").chmod(0o755)
    (home / ".local" / "bin").mkdir(parents=True)
    uv = home / ".local" / "bin" / "uv"
    uv.write_text('#!/bin/sh\necho "$@" > ../uv-args\necho "{\\"pid\\": $$}" > ../ready.json\n')
    uv.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("FAMILIAR_TAILNET_EVERY", "0.2")
    return root, home


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_keeper_never_starts_a_server_without_the_tailnet_address(tmp_path, monkeypatch):
    """(Captain 3:29 PM) With the Tailscale CLI failing throughout, the keeper's start (start_server running serve.sh)
    fails with the reason from serve.log, and nothing was started: no `uv run`, no listener, never loopback alone. The
    keeper tries again on its backoff, as for any failed start."""
    root, _ = keeper_root(tmp_path, monkeypatch)
    monkeypatch.setenv("FAMILIAR_TAILSCALE", str(late_tailscale(tmp_path, 10**6)))
    monkeypatch.setenv("FAMILIAR_TAILNET_WAIT", "1")
    port = free_port()
    try:
        deploy.start_server(root, port, str(tmp_path / "familiar-home"))
    except deploy.Failed as e:
        assert e.code == 5 and "no tailnet address after 1 s" in str(e), str(e)
    else:
        raise AssertionError("the keeper started a server with no tailnet address")
    log = (root / "serve.log").read_text()
    assert "no tailnet address after 1 s" in log and "never on loopback alone" in log   # (its wait: the next test)
    assert not (root / "uv-args").exists() and not (root / "serve.pid").exists()
    assert refused("127.0.0.1", port)


def test_the_keeper_starts_it_on_loopback_and_the_tailnet_address_once_tailscale_answers(tmp_path, monkeypatch):
    root, _ = keeper_root(tmp_path, monkeypatch)
    monkeypatch.setenv("FAMILIAR_TAILSCALE", str(late_tailscale(tmp_path, 1)))
    monkeypatch.setenv("FAMILIAR_TAILNET_WAIT", "20")
    deploy.start_server(root, free_port(), str(tmp_path / "familiar-home"))
    args = (root / "uv-args").read_text()
    assert "serve --host 127.0.0.1 --host 100.64.12.34 --port" in args, args


def test_a_client_off_loopback_and_the_tailnet_is_refused_whatever_address_it_reached(tmp_path):
    """A host that forwards packets may accept a packet for its tailnet address on another interface, so a neighbour
    on the local network could reach that address with one route. So the server answers loopback and the tailnet
    (100.64.0.0/10, Tailscale's fd7a:115c:a1e0::/48) alone, on every route and the socket: here a server on every
    address, reached from this machine's own LAN address, refuses it."""
    ready = tmp_path / "ready.json"
    env = {k: v for k, v in os.environ.items() if k != "FAMILIAR_TAILNET_HOST"}
    env["FAMILIAR_HOME"] = str(tmp_path / "home")
    proc = subprocess.Popen([sys.executable, "-m", "familiar", "serve", "--host", "0.0.0.0", "--port", "0",
                             "--ready-file", str(ready), "--stt", "off", "--listener", "off"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        end = time.monotonic() + 60
        while not ready.exists() and time.monotonic() < end and proc.poll() is None:
            time.sleep(0.05)
        port = int(json.loads(ready.read_text())["url"].rsplit(":", 1)[1])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert r.status == 200
        lan = lan_address()
        if lan is None:
            pytest.skip("this machine has no address off loopback and the tailnet")
        for path in ("/healthz", "/ws", "/"):
            try:
                urllib.request.urlopen(f"http://{lan}:{port}{path}", timeout=5)
            except urllib.error.HTTPError as e:
                assert e.code == 403 and json.loads(e.read())["reason"] == "not_tailnet", path
                assert e.headers.get("Cache-Control") == "no-store"
            else:
                raise AssertionError(f"{lan} (the LAN) was answered on {path}")
    finally:
        proc.terminate()
        proc.wait(20)
    err = proc.stderr.read()
    assert "remote_refused" in err and lan in err


def test_only_loopback_and_tailnet_remotes_are_its_own():
    from familiar.server import tailnet_or_loopback
    ours = ["127.0.0.1", "127.8.0.1", "::1", "::ffff:127.0.0.1", "100.64.0.1", "100.100.10.2", "100.127.255.254",
            "fd7a:115c:a1e0::1", "fd7a:115c:a1e0:ab12::5%utun4", "::ffff:100.101.1.2"]
    strangers = ["10.0.0.23", "192.168.50.7", "192.168.1.4", "172.17.0.2", "100.63.255.255", "100.128.0.1",
                 "fe80::1", "2001:db8::1", "", None, "not an address", "0.0.0.0"]
    assert [tailnet_or_loopback(r) for r in ours] == [True] * len(ours)
    assert [tailnet_or_loopback(r) for r in strangers] == [False] * len(strangers)


def test_a_hung_tailscale_cli_is_ended_at_each_try(tmp_path):
    """(The verifier of b6b5aa9c, 2) A `tailscale ip -4` that never answers is ended after FAMILIAR_TAILNET_CALL_S at
    each try, and none is left behind: serve.sh gives up within its wait and says why."""
    mark = f"{time.time_ns() % 10**9}.25"
    fake = tmp_path / "hung-tailscale"
    fake.write_text(f"#!/bin/sh\nexec sleep {mark}\n")              # one process, as the real CLI is
    fake.chmod(0o755)
    script = deploy.TAILNET_SH + 'echo "TS=$TS"\n'
    env = {**os.environ, "FAMILIAR_TAILSCALE": str(fake), "FAMILIAR_TAILNET_WAIT": "2",
           "FAMILIAR_TAILNET_EVERY": "0.2", "FAMILIAR_TAILNET_CALL_S": "1"}
    began = time.monotonic()
    done = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode != 0 and "no tailnet address after 2 s" in done.stdout, done.stdout
    assert time.monotonic() - began < 8
    left = subprocess.run(["ps", "-ax", "-o", "command="], capture_output=True, text=True, errors="replace").stdout
    assert f"sleep {mark}" not in left, "a hung CLI was left running"


def test_with_no_host_it_listens_on_loopback_alone(tmp_path):
    """(The verifier of b6b5aa9c, 5) `familiar serve` with no --host listened on every address; now on 127.0.0.1."""
    ready = tmp_path / "ready.json"
    env = {k: v for k, v in os.environ.items() if k != "FAMILIAR_TAILNET_HOST"}
    env["FAMILIAR_HOME"] = str(tmp_path / "home")
    proc = subprocess.Popen([sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready),
                             "--stt", "off", "--listener", "off"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 60
        while not ready.exists() and time.monotonic() < end and proc.poll() is None:
            time.sleep(0.05)
        info = json.loads(ready.read_text())
        port = int(info["url"].rsplit(":", 1)[1])
        assert info["url"] == f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert r.status == 200
        for other in filter(None, (lan_address(), "::1")):
            assert refused(other, port), f"{other} reached a server given no --host"
    finally:
        proc.terminate()
        proc.wait(20)


APP_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"


def test_the_app_cli_is_asked_first_and_a_call_ends_with_every_process_it_started(tmp_path):
    """(The verifier of ce4c7a46, 2) /usr/local/bin/tailscale is a shell wrapper: ending it after its 5 s left its
    child running (returned after 21 s with a 20 s child). The app's own binary (one process; it answers on Atlas)
    is asked first, and a call that outlives its time is ended with everything it started."""
    assert re.search(r'CLIS="\$\{FAMILIAR_TAILSCALE:-' + re.escape(APP_CLI) + " ", deploy.TAILNET_SH)
    lib = (Path(__file__).resolve().parent.parent / "checks" / "lib.py").read_text()
    hosts = lib[lib.index("def tailnet_hosts"):lib.index("def tailnet_host(")]
    assert hosts.index(APP_CLI) < hosts.index('"tailscale"')
    mark = f"{time.time_ns() % 10**9}.75"
    wrapper = tmp_path / "wrapper-tailscale"
    wrapper.write_text(f"#!/bin/sh\nsleep {mark}\necho 100.64.12.34\n")      # a child, not exec: as the wrapper is
    wrapper.chmod(0o755)
    env = {**os.environ, "FAMILIAR_TAILSCALE": str(wrapper), "FAMILIAR_TAILNET_WAIT": "1",
           "FAMILIAR_TAILNET_EVERY": "0.2", "FAMILIAR_TAILNET_CALL_S": "1"}
    began = time.monotonic()
    done = subprocess.run(["bash", "-c", deploy.TAILNET_SH + 'echo "TS=$TS"\n'], env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode != 0 and time.monotonic() - began < 8, (done.stdout, time.monotonic() - began)
    # errors="replace": a process on the machine with a non-UTF-8 command line must not fail this (audit F8).
    left = subprocess.run(["ps", "-ax", "-o", "command="], capture_output=True, text=True, errors="replace").stdout
    assert f"sleep {mark}" not in left, "the wrapper's child was left running"


def test_it_warns_when_its_ready_file_names_the_tailnet_but_it_listens_on_loopback_alone(tmp_path):
    """(The verifier of ce4c7a46, 1) The guide's manual start had no --host: since loopback became the default, it
    came up on 127.0.0.1 alone while its ready file named the tailnet name, a silent outage. It says so now."""
    def events(*args: str, **env: str) -> dict:
        ready = tmp_path / f"ready-{len(args)}-{len(env)}.json"
        base = {k: v for k, v in os.environ.items() if not k.startswith("FAMILIAR_")}
        proc = subprocess.Popen([sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready),
                                 "--stt", "off", "--listener", "off", *args],
                                env={**base, "FAMILIAR_HOME": str(tmp_path / "home"), **env},
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            end = time.monotonic() + 60
            while not ready.exists() and time.monotonic() < end and proc.poll() is None:
                time.sleep(0.05)
        finally:
            proc.terminate()
            err = proc.communicate(timeout=20)[1]
        return {e["event"]: e for e in map(json.loads, filter(lambda x: x.startswith("{"), err.splitlines()))}

    alone = events(FAMILIAR_TAILNET_HOST="atlas.tail.example")
    assert "atlas.tail.example" in alone["loopback_only"]["warning"]
    assert "loopback_only" not in events()                                # no name to reach it by: nothing to say
    from familiar.server import loopback_only
    assert loopback_only(["127.0.0.1"]) and loopback_only(["127.0.0.1", "::1", "localhost"])
    assert not loopback_only(["127.0.0.1", "100.64.12.34"]) and not loopback_only(["0.0.0.0"])


def test_no_manual_start_in_the_docs_serves_tls_without_saying_where():
    """A `familiar serve` over the tailnet TLS written out for a person to follow names its --host addresses."""
    root = Path(__file__).resolve().parent.parent
    for doc in ("docs/guide/index.html", "PROTOCOL.md", "AGENTS.md", "README.md"):
        path = root / doc
        if not path.exists():
            continue
        text = path.read_text()
        for m in re.finditer(r"familiar serve --port(?:[^\n]*\\\n)*[^\n]*", text):   # with its continued lines
            if "--tls-cert" in m.group(0):
                assert "--host 127.0.0.1 --host" in m.group(0), (doc, m.group(0)[:200])


def test_an_empty_host_is_refused_and_nothing_listens(tmp_path):
    """(The verifier of c7504956) The guide's recipe gives --host "" when Tailscale is down, and aiohttp listens on
    every address for an empty host, with no word: `familiar serve` exits 2 and says why, before it binds anything."""
    for hosts in ([""], ["127.0.0.1", ""], ["127.0.0.1", "  "]):
        ready = tmp_path / "ready.json"
        env = {k: v for k, v in os.environ.items() if not k.startswith("FAMILIAR_")}
        argv = [x for h in hosts for x in ("--host", h)]
        done = subprocess.run([sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready),
                               "--stt", "off", "--listener", "off", *argv],
                              env={**env, "FAMILIAR_HOME": str(tmp_path / "home")}, capture_output=True, text=True,
                              timeout=60)
        assert done.returncode == 2 and not ready.exists(), (hosts, done.returncode)
        assert "empty_host" in done.stderr and "Tailscale" in done.stderr, done.stderr[-400:]
