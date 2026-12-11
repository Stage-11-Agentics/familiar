"""W16 The hello's `link` (Dec 3: 30.7 s from the phone's Start to `started` on cellular, under a second on Wi-Fi):
the server logs what the phone says about reaching it, and how long after the Start the `start` came, and refuses
nothing over it."""
import datetime as dt

from familiar import server


def test_the_link_report_keeps_what_it_knows_and_drops_the_rest():
    began = (dt.datetime.now().astimezone() - dt.timedelta(seconds=30)).isoformat(timespec="milliseconds")
    msg = {"type": "start", "began_at": began,
           "link": {"since_start_ms": 30_400, "attempt_ms": 120, "extra": "x",
                    "tries": [{"why": "not open in 5 s", "ms": 5_001, "dns_ms": 12, "stuck_in": "tcp", "tcp_ms": True},
                              "not a try",
                              *({"why": "NSURLErrorDomain -1001" * 9, "ms": n} for n in range(10))]}}
    report = server.link_report(msg)
    assert report["since_start_ms"] == 30_400 and report["attempt_ms"] == 120 and "extra" not in report
    assert report["tries"][0] == {"why": "not open in 5 s", "ms": 5_001, "dns_ms": 12, "stuck_in": "tcp"}
    assert len(report["tries"]) == 8 and all(len(t["why"]) <= 80 for t in report["tries"])
    assert 29 < report["start_after_s"] < 40


def test_a_hello_without_a_link_is_reported_by_its_start_time_alone():
    assert server.link_report({"type": "resume", "session_id": "s"}) == {}
    assert server.link_report({"type": "start", "link": "fast", "began_at": "yesterday"}) == {}
    # (review C4) `tries` that is not a list is left out, never a refused hello.
    for tries in (3, 2.5, True, "x", {"why": "a"}):
        assert server.link_report({"type": "resume", "link": {"tries": tries, "attempt_ms": 4}}) == {"attempt_ms": 4}
    began = dt.datetime.now().astimezone().isoformat()
    assert set(server.link_report({"type": "start", "began_at": began})) == {"start_after_s"}
