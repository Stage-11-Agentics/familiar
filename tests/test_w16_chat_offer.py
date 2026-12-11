"""(w16) The fake listener offers a line that opens "Say out loud:" (FAMILIAR_FAKE_ANSWER). (S0, Atin, Dec 5) Nothing is
spoken: the offer is an `answer` card he reads, never a `proposal` or a `speak`. The proposal TTL flags remain."""
import argparse
import asyncio

import pytest
from test_w5_server import barrier, next_of
from test_w8_answers import open_session, run

from familiar import cli, engines, server


def test_cli_takes_a_typed_proposal_ttl_of_two_minutes_by_default():
    assert cli.build_parser().parse_args(["serve"]).typed_proposal_ttl == 120.0
    assert cli.build_parser().parse_args(["serve", "--typed-proposal-ttl", "1"]).typed_proposal_ttl == 1.0
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["serve", "--typed-proposal-ttl", "0"])


@pytest.mark.parametrize("ttl", [0, float("nan"), 3601.0])
def test_hub_and_serve_refuse_a_bad_typed_proposal_ttl(ttl, tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    with pytest.raises(ValueError):
        server.Hub(None, None, typed_proposal_ttl=ttl)
    args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=20.0, typed_proposal_ttl=ttl,
                              tls_cert=None, tls_key=None, host="127.0.0.1", port=0, ready_file=tmp_path / "ready.json")
    assert asyncio.run(asyncio.wait_for(server.serve(args), 5)) == 2


@pytest.mark.parametrize("mode", ["casual", "talk"])
def test_a_typed_line_to_say_out_loud_is_an_answer_card_and_nothing_is_spoken(mode, tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_FAKE_ANSWER", "1")
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, _ = await open_session(client, mode=mode, keep_wait=20)
        seen: list[dict] = []
        await phone.send_json({"type": "say", "text": "Say out loud: the tide table is wrong", "ref": "q1"})
        got["card"] = await next_of(phone, "card", seen, ref="q1")
        await phone.send_json({"type": "react", "id": got["card"]["id"], "verdict": "keep", "via": "phone"})
        await next_of(phone, "event", seen, kind="react")
        await asyncio.sleep(0.3)
        await barrier(phone, seen)
        got["sent"] = [m for m in seen if m.get("type") in ("proposal", "speak")]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert (got["card"]["kind"], got["card"]["text"], got["card"]["would_say"]) == (
        "answer", "the tide table is wrong", True)
    assert got["sent"] == []


def test_the_fake_answers_a_line_to_say_out_loud_with_a_proposal_and_anything_else_with_an_answer(monkeypatch):
    monkeypatch.setenv("FAMILIAR_FAKE_ANSWER", "1")
    fake = engines.FakeListener()
    (aloud,) = asyncio.run(fake.said("say OUT loud:  Ask   her about the tide", 0.0))
    assert (aloud.card, aloud.proposal, aloud.typed) == (None, {"text": "Ask her about the tide"},
                                                         ("say OUT loud:  Ask   her about the tide",))
    (empty,) = asyncio.run(fake.said("Say out loud:", 0.0))
    assert empty.proposal is None and empty.card == {"kind": "answer", "text": "fake answer: Say out loud:"}
