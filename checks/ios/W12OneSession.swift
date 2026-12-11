import XCTest

/// W12 One session (checks/w12_one_session.py): Dec 3, with no server reachable, an End of session A and a Start under
/// the same thumb began session B, and no End ever reached it. With no server reachable (the check's proxy refuses),
/// the test starts A, taps End and at once touches End's place again (where Start now is, within a second), starts B
/// once Start is armed, and records B offline. It reports
/// `offline_pair`; the check then brings a server up behind the proxy. Once B is live it reads what End will end,
/// ends B, and stays on the start screen a while so the check can see that nothing more arrives.
///
/// *(w12)* A second touch that began a session a second or more after End's tap began (by the app's own clock, the
/// session's `session.since` value) may have landed after the guard and proves nothing: that session is ended the same
/// way and the touch tried again, at most CHECK_TOUCHES times (Fable F3). The check fails on one that began sooner.
///
/// The launch (the Captain's ruling, Dec 3: "I hear nothing until he presses Start"): with the server up, the test
/// starts C, records, kills the app and relaunches it. The session left open shows (`session.resume`, `session.end`,
/// `leftopen.since`) and nothing is heard for HOLD_SECONDS; RESUME goes on with C. It records, kills and relaunches
/// again, holds, and taps END; the start screen shows and C finishes.
///
/// *(w12)* The server's End (review of 025c6ec, repair 1): D records; the check holds back what the phone sends and
/// asks End from the server; the test waits for the start screen (it comes while D's audio is still held) and for D to
/// finish once the proxy passes again. E records, the app is killed, the check asks End while the phone is away, and
/// on the relaunch RESUME ends E at once.
@MainActor
final class W12OneSession: FamiliarCheck {
    func testEndStopsEveryRecorder() {
        launch()
        let shown = element("session.start").waitForExistence(timeout: 20)
        report("start_screen", ["shown": shown, "start": value("session.start") ?? "<none>"])
        XCTAssertTrue(shown, "`session.start` never appeared")
        // (w13) In 0.8 End is in the Menu, nowhere near Start: the second touch goes where Start will be, at once.
        let startFrame = element("session.start").frame

        // A, offline.
        guard tap("session.start", key: "start_a") != nil else { return }
        // (w13) 0.8's live screen is known by its recording key; END SESSION is in the Menu.
        XCTAssertTrue(element("record.toggle").waitForExistence(timeout: 10), "A's live screen never showed")
        let seenA = look()
        report("live_a", ["connection": value("status.connection", in: seenA) ?? "<none>",
                          "since": label("session.since", in: seenA) ?? "<none>",
                          "since_at": value("session.since", in: seenA) ?? "<none>"])
        pause(number("A_SECONDS", 4))

        // End as Atin's thumb did it: End, then at once a second touch where Start now is (in 0.7, End's own place).
        var seen: Seen = []
        var startValue = ""
        var startedB = false
        let touches = max(1, Int(number("TOUCHES", 3)))
        for attempt in 1...touches {
            openMenu()
            let spot = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
                .withOffset(CGVector(dx: startFrame.midX, dy: startFrame.midY))
            guard let ended = tap("session.end", key: "end_a") else { return }
            let second = Date()
            spot.tap()
            report("second_touch", ["start": Self.stamp(second), "end": Self.stamp(Date())])
            let startShown = element("session.start").waitForExistence(timeout: 5)
            seen = look()
            startValue = (value("session.start", in: seen) ?? "<none>").lowercased()
            startedB = seen.contains { $0.id == "record.toggle" }
            let began = value("session.since", in: seen) ?? "<none>"
            report("after_second", ["start_shown": startShown, "start": startValue, "live": startedB,
                                    "since_at": began, "attempt": attempt])
            XCTAssertTrue(startShown || startedB, "neither the start screen nor a session showed after End")
            // (w12) By the app's clock: a session that began a guard's length after End's tap began may come from a
            // touch after the guard, which proves nothing; one that began sooner is the check's to fail.
            guard startedB, attempt < touches, let at = Self.date(began),
                  at.timeIntervalSince(ended) >= Self.startGuard else { break }
            report("second_late", ["attempt": attempt, "after_end_s": at.timeIntervalSince(ended)])
            pause(1)
        }
        if !startedB, !startValue.contains("1 ignored"), startValue.hasPrefix("waiting") {
            // The second touch landed before the start screen did: one quick tap of Start, perhaps still held. If it
            // came after the guard it starts B, which the check then cannot count as proof.
            let quick = Date()
            element("session.start").tap()
            seen = look()
            startedB = seen.contains { $0.id == "record.toggle" }
            startValue = (value("session.start", in: seen) ?? "<none>").lowercased()
            report("quick_start", ["start": Self.stamp(quick), "end": Self.stamp(Date()), "value": startValue,
                                   "live": startedB])
        }

        if !startedB {
            // Start arms within about a second; B, offline.
            let armed = waitUntil(5, every: 0.1) {
                (self.value("session.start") ?? "").lowercased().hasPrefix("armed")
            }
            report("armed", ["armed": armed, "start": value("session.start") ?? "<none>"])
            XCTAssertTrue(armed, "Start never armed again after End")
            guard tap("session.start", key: "start_b") != nil else { return }
        }
        XCTAssertTrue(element("record.toggle").waitForExistence(timeout: 10), "B's live screen never showed")
        pause(number("B_SECONDS", 6))
        let seenB = look()
        report("offline_pair", ["connection": value("status.connection", in: seenB) ?? "<none>",
                                "since": label("session.since", in: seenB) ?? "<none>",
                                "since_at": value("session.since", in: seenB) ?? "<none>",
                                "recorders": recorders()])

        // The check brings the server up now: both sessions are named in turn, and B streams live.
        let live = waitLive(number("LIVE_TIMEOUT", 60))
        XCTAssertTrue(live, "B never went live once the server came up")
        pause(number("LIVE_SECONDS", 6))
        let seenLive = look()
        report("live_b", ["connection": value("status.connection", in: seenLive) ?? "<none>",
                          "since": label("session.since", in: seenLive) ?? "<none>",
                          "since_at": value("session.since", in: seenLive) ?? "<none>",
                          "recorders": recorders()])

        endSession()
        let seenAfter = look()
        report("after_end", ["unseen": value("session.unseen", in: seenAfter) ?? "<none>",
                             "finishing": value("session.finishing", in: seenAfter) ?? "<none>"])
        pause(number("AFTER_SECONDS", 6))
        report("quiet", ["unseen": value("session.unseen") ?? "<none>"])
    }

    func testLaunchHearsNothingUntilResume() {
        launch()
        guard tap("session.start", key: "start_c") != nil else { return }
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 30)), "C never went live")
        pause(number("C_SECONDS", 3))
        kill()

        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        report("relaunched")
        leftOpen("left_open")
        pause(number("HOLD_SECONDS", 4))
        guard tap("session.resume", key: "resume") != nil else { return }
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 30)), "RESUME never brought C back live")
        pause(number("C_SECONDS", 3))
        report("before_kill")
        kill()

        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        report("relaunched_2")
        leftOpen("left_open_2")
        pause(number("HOLD_SECONDS", 4))
        guard tap("session.end", key: "end_left") != nil else { return }
        let started = element("session.start").waitForExistence(timeout: 5)
        let finished = started && waitUntil(number("END_TIMEOUT", 20), every: 0.2) {
            self.value("session.finishing") == "0"
        }
        report("ended_left", ["start_shown": started, "finished": finished])
        XCTAssertTrue(started, "END on the session left open never showed the start screen")
        XCTAssertTrue(finished, "the session ended with END never finished")
        pause(number("AFTER_SECONDS", 4))
        report("quiet_2")
    }

    /// The server's End: D held back and ended from the server, E ended from the server while away, then RESUME.
    func testTheServerEndsASession() {
        launch()
        guard tap("session.start", key: "start_d") != nil else { return }
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 30)), "D never went live")
        pause(number("D_SECONDS", 3))
        report("recording_d", ["recorders": recorders()])
        // The check holds D's audio back now and asks End from the server.
        let endedD = waitUntil(number("ASK_TIMEOUT", 40), every: 0.1) { self.element("session.start").exists }
        report("ended_d", ["start_shown": endedD, "unseen": value("session.unseen") ?? "<none>"])
        XCTAssertTrue(endedD, "the server's End never brought the start screen")
        let finishedD = endedD && waitUntil(number("END_TIMEOUT", 30), every: 0.2) {
            self.value("session.finishing") == "0"
        }
        report("finished_d", ["finished": finishedD])
        XCTAssertTrue(finishedD, "D never finished after the server's End")

        XCTAssertTrue(waitUntil(5, every: 0.1) { (self.value("session.start") ?? "").lowercased().hasPrefix("armed") },
                      "Start never armed again after the server's End")
        guard tap("session.start", key: "start_e") != nil else { return }
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 30)), "E never went live")
        pause(number("E_SECONDS", 3))
        kill()
        // The check asks End from the server while the phone is away.
        pause(number("AWAY_SECONDS", 4))
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        report("relaunched_e")
        let shown = element("session.resume").waitForExistence(timeout: 15)
        report("left_open_e", ["shown": shown])
        XCTAssertTrue(shown, "the relaunch did not show E left open (`session.resume`)")
        guard tap("session.resume", key: "resume_e") != nil else { return }
        let endedE = waitUntil(10, every: 0.1) { self.element("session.start").exists }
        report("ended_e", ["start_shown": endedE])
        XCTAssertTrue(endedE, "RESUME on a session the server ended did not end at once")
        let finishedE = endedE && waitUntil(number("END_TIMEOUT", 30), every: 0.2) {
            self.value("session.finishing") == "0"
        }
        report("finished_e", ["finished": finishedE])
        XCTAssertTrue(finishedE, "E never finished after RESUME")
        pause(number("AFTER_SECONDS", 4))
        report("quiet_e")
    }

    /// The app's guard on Start (AppModel.startGuard).
    private static let startGuard: TimeInterval = 1

    /// An ISO 8601 time as the app writes it (fractional seconds), or nil.
    private static func date(_ text: String) -> Date? {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.date(from: text)
    }

    /// *(w13)* What END SESSION would end, read in 0.8's Menu, which is then closed again.
    private func recorders() -> String {
        openMenu()
        let count = value("session.end") ?? "<none>"
        closeDrawer(key: "menu_close")
        return count
    }

    /// Waits for the screen of a session left open and reports what it says.
    private func leftOpen(_ key: String) {
        let shown = element("session.resume").waitForExistence(timeout: 15)
        let seen = look()
        report(key, ["shown": shown, "end": seen.contains { $0.id == "session.end" },
                     "live": seen.contains { $0.id == "status.connection" },
                     "since": label("leftopen.since", in: seen) ?? "<none>",
                     "since_at": value("leftopen.since", in: seen) ?? "<none>",
                     "recorded": value("leftopen.recorded", in: seen) ?? "<none>",
                     "unsent": value("leftopen.unsent", in: seen) ?? "<none>"])
        XCTAssertTrue(shown, "the relaunch did not show the session left open (`session.resume`)")
    }
}
