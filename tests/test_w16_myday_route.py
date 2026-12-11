"""Wave 16, W16 Schedule: his day over HTTP for the phone, `GET /myday` and `POST /myday` behind FAMILIAR_MYDAY_PHONE
(PROTOCOL.md, "The programme"): the `myday` message's body and rules, by one function the WebSocket shares. Every
person and session here is invented."""
import argparse
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import next_of

from familiar import engines, myday, server

CLOCK = "2031-03-07T15:30:00-08:00"


def session(id_, start, end, kind, title, stage="Stage 1", slugs=()):
    return {"id": id_, "date": "2031-03-07", "start": start, "end": end, "kind": kind, "title": title, "stage": stage,
            "slugs": list(slugs), "hosts": [], "url": f"https://tickets.example/schedule/{id_}"}


SCHEDULE = {"sessions": [
    session(1, "14:00", "15:00", "checkin", "Check-in", "Main hall"),
    session(3, "16:00", "16:30", "talk", "Tidal Clocks", slugs=["bram-solheim"]),
    session(4, "16:00", "16:30", "talk", "Paper Batteries", "Stage 2", slugs=["osric-adeyemi"]),
    session(5, "16:30", "17:00", "talk", "Lichen Maps", slugs=["marguerite-lindqvist"]),
]}
PEOPLE = {"people": [{"name": "Bram Solheim", "slug": "bram-solheim"},
                     {"name": "Osric Adeyemi", "slug": "osric-adeyemi"},
                     {"name": "Marguerite Lindqvist", "slug": "marguerite-lindqvist"}]}
BRAM = {"id": "3", "label": "Bram Solheim", "starts_at": "2031-03-07T16:00:00-08:00"}
OSRIC = {"id": "4", "label": "Osric Adeyemi", "starts_at": "2031-03-07T16:00:00-08:00"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.delenv("FAMILIAR_THRESHOLD", raising=False)
    monkeypatch.setenv("FAMILIAR_CLOCK", CLOCK)
    monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", "on")
    return tmp_path / "home"


def call(*requests, said: str | None = "application/json") -> list[tuple[int, str | None, object]]:
    """Each `(method, body)` in turn against one server, as the phone sends it: `(status, Cache-Control, answer)`. A
    body of bytes goes as it is, said to be `said` (None: no Content-Type at all); anything else as JSON."""
    async def go():
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            out = []
            for method, body in requests:
                kw = {} if body is None else {"json": body}
                if isinstance(body, bytes):
                    kw = {"data": body, "headers": {"Content-Type": said} if said else {},
                          "skip_auto_headers": ("Content-Type",)}
                r = await client.request(method, "/myday", **kw)
                answer = await r.json() if r.content_type == "application/json" else await r.text()
                out.append((r.status, r.headers.get("Cache-Control"), answer))
            return out
    return asyncio.run(go())


def ids(state: dict) -> list[str]:
    return [p["id"] for p in state["picks"]]


def test_get_with_no_picks_is_his_empty_day_without_the_programme(home):
    [(status, cache, state)] = call(("GET", None))
    assert (status, cache) == (200, "no-store")
    assert state.pop("at").startswith("2031-03-07T15:")                 # the server's clock, moving on from CLOCK
    assert state == {"threshold": True, "picks": [], "added": [], "removed": []}
    assert not myday.path().exists()                                      # a read writes nothing


def test_a_pick_is_kept_and_read_back(home):
    (status, cache, done), (_, _, again) = call(("POST", {"pick": ["3"]}), ("GET", None))
    assert (status, cache) == (200, "no-store")
    assert done["added"] == [BRAM] and done["removed"] == [] and ids(done) == ["3"] and "programme" not in done
    pick = done["picks"][0]
    assert (pick["title"], pick["stage"], pick["kind"], pick["label"]) == ("Tidal Clocks", "Stage 1", "talk",
                                                                           "Bram Solheim")
    assert (pick["starts_at"], pick["ends_at"]) == ("2031-03-07T16:00:00-08:00", "2031-03-07T16:30:00-08:00")
    assert pick["picked"] is True and pick["via"] == "phone"
    assert ids(again) == ["3"] and again["added"] == again["removed"] == []
    last = myday.load().changes[-1]
    # `schedule`: the Schedule's check box, over HTTP; the Menu's `myday` message writes `menu`
    assert (last["via"], last["words"], last["session_id"]) == ("phone", "schedule", None)


def test_a_pick_drops_the_pick_it_overlaps_and_says_so(home):
    _, (status, _, done) = call(("POST", {"pick": ["3"]}), ("POST", {"pick": ["4"]}))
    assert status == 200 and done["added"] == [OSRIC] and done["removed"] == [BRAM] and ids(done) == ["4"]


def test_a_drop(home):
    first, (status, _, done) = call(("POST", {"pick": ["3", "5"]}), ("POST", {"drop": ["3"]}))
    assert ids(first[2]) == ["3", "5"]                                   # one ends as the other starts: both kept
    assert status == 200 and done["added"] == [] and done["removed"] == [BRAM] and ids(done) == ["5"]


def test_the_threshold_switched_off_and_on(home):
    (_, _, off), (_, _, read), (_, _, on) = call(("POST", {"threshold": False}), ("GET", None),
                                                 ("POST", {"threshold": True}))
    assert (off["threshold"], read["threshold"], on["threshold"]) == (False, False, True)
    assert off["added"] == off["removed"] == [] and ids(on) == []
    assert myday.load().threshold is True


def test_an_id_not_in_the_programme_is_refused_and_changes_nothing(home):
    _, (status, cache, refused), (_, _, after) = call(
        ("POST", {"pick": ["3"]}), ("POST", {"pick": ["nope"], "drop": ["3"], "threshold": False}), ("GET", None))
    assert (status, cache, refused) == (400, "no-store", {"error": "not in the programme: nope"})
    assert ids(after) == ["3"] and after["threshold"] is True and len(myday.load().changes) == 1


@pytest.mark.parametrize("body", [b"not json", b"", b'{"pick": ["3"]', b"null", ["3"], "3",
                                  {"pick": [str(n) for n in range(51)]}, {"drop": ["3"] * 51}, {"pick": "3"},
                                  {"pick": [3]}, {"drop": {}}, {"threshold": 1}, {"threshold": "false"}])
def test_a_body_not_json_or_not_its_shape_is_refused(home, body):
    [(status, cache, refused)] = call(("POST", body))
    assert (status, cache) == (400, "no-store") and set(refused) == {"error"} and refused["error"]
    assert not myday.path().exists()


def test_a_drop_of_an_id_it_does_not_hold_changes_nothing(home):
    """Only `pick` is checked against the programme: a drop names a pick held (one the programme has since lost
    too), and one that names none is not an error, as the `myday` message always took it."""
    _, (status, _, done), (_, _, after) = call(("POST", {"pick": ["3"]}), ("POST", {"drop": ["nope", "4"]}),
                                               ("GET", None))
    assert status == 200 and done["removed"] == [] and ids(done) == ids(after) == ["3"]


@pytest.mark.parametrize("said", ["text/plain", "text/plain;charset=UTF-8", "application/x-www-form-urlencoded",
                                  "multipart/form-data; boundary=x", "application/octet-stream", None,
                                  # a type that does not read (the verifier, Dec 3: the parser raised, a 500)
                                  "multipart/form-data;json*", "application/json;json*", "text/plain;a*0*=x", ";",
                                  "application/json/x", "json"])
def test_a_post_not_said_to_be_json_is_refused_whatever_it_holds(home, said):
    """A page in a browser on the tailnet can send these three types to another origin with no question asked of the
    server; `application/json` it cannot. So a pick is taken only from a client that says its body is JSON."""
    [(status, cache, refused)] = call(("POST", b'{"pick": ["3"]}'), said=said)
    assert (status, cache) == (415, "no-store") and "application/json" in refused["error"]
    assert not myday.path().exists()


@pytest.mark.parametrize("said", ["application/json", "application/json; charset=utf-8", "Application/JSON"])
def test_a_post_said_to_be_json_is_taken(home, said):
    [(status, _, state)] = call(("POST", b'{"pick": ["3"]}'), said=said)
    assert status == 200 and ids(state) == ["3"]


def test_an_empty_body_of_json_only_reads(home):
    [(status, _, state)] = call(("POST", {}))
    assert status == 200 and state["picks"] == [] and not myday.path().exists()


@pytest.mark.parametrize("value", [None, "off", "0", "sometimes"])          # a bad value counts as off at a request
def test_switched_off_or_unset_both_methods_are_404(home, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("FAMILIAR_MYDAY_PHONE")
    else:
        monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", value)
    answers = call(("GET", None), ("POST", {"pick": ["3"]}))
    assert [a[0] for a in answers] == [404, 404] and not myday.path().exists()


def test_a_bad_switch_value_refuses_to_start(home, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", "sometimes")
    with pytest.raises(ValueError, match="FAMILIAR_MYDAY_PHONE must be on or off"):
        myday.check()
    args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=20.0, tls_cert=None, tls_key=None,
                              host="127.0.0.1", port=0, ready_file=tmp_path / "ready.json")
    assert asyncio.run(asyncio.wait_for(server.serve(args), 5)) == 2
    assert "FAMILIAR_MYDAY_PHONE must be on or off: 'sometimes'" in capsys.readouterr().err
    assert not (tmp_path / "ready.json").exists()
    for value in ("on", "off", "yes", "0"):
        monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", value)
        myday.check()


def test_the_websocket_message_and_the_route_are_one_day(home, monkeypatch):
    """The message keeps its answer (the programme in it) and its `bad_message`; the route reads what it wrote."""
    monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", "off")                    # the message works either way

    async def go():
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            menu = await client.ws_connect("/ws")
            await menu.send_json({"type": "myday", "pick": ["3"]})
            state = await next_of(menu, "myday")
            await menu.send_json({"type": "myday", "pick": ["3"] * 51})
            refused = await next_of(menu, "error")
            monkeypatch.setenv("FAMILIAR_MYDAY_PHONE", "on")
            r = await client.get("/myday")
            return state, refused, await r.json()
    state, refused, read = asyncio.run(go())
    assert state["type"] == "myday" and state["added"] == [BRAM] and ids(state) == ["3"]
    assert [i["id"] for i in state["programme"]] == ["1", "3", "4", "5"] and state["programme"][1]["picked"]
    assert refused["code"] == "bad_message"
    assert refused["message"] == ("`myday` takes `pick` and `drop` (lists of ids) and `threshold` (true or false), "
                                  "each optional")
    assert (read["threshold"], read["picks"]) == (state["threshold"], state["picks"]) and "programme" not in read
