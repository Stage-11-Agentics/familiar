import XCTest

/// A1, "The phone never loses audio": the app records a time-marked file input while the harness's proxy severs its
/// link three times, the last outage long. Mid-stream the test presses home, then locks the phone for
/// CHECK_UNLOCK_AT - CHECK_LOCK_AT seconds, then brings the app back. In the last outage, after the clip has played,
/// it kills the app (audio unacked), relaunches it without FAMILIAR_AUTOSTART or FAMILIAR_RESET, and taps
/// `session.end` while still offline. *(w12)* The relaunch shows the killed session left open, nothing recording, and
/// `session.end` is its END: the End is kept at what the phone holds, and the app finishes the end in the background
/// once it reconnects (the same session; the input never opens again).
/// All moments are seconds after `live`. Reports `live`, `home`, `locked`, `unlocking`, `activated`, `killed`,
/// `relaunched`, `resumed`, `menu_open`, `end` (with the connection value at the tap), `done`.
final class A1PhoneAudio: FamiliarCheck {
    func testRecordingSurvivesDropoutsAndLock() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        let live = Date()
        report("live", at: live)
        report("input", ["value": value("input.live") ?? "<none>"])

        pause(until: live.addingTimeInterval(number("HOME_AT", 10)))
        XCUIDevice.shared.press(.home)
        report("home")

        pause(until: live.addingTimeInterval(number("LOCK_AT", 12)))
        lockDevice()
        report("locked")

        pause(until: live.addingTimeInterval(number("UNLOCK_AT", 31)))
        report("unlocking")
        app.activate()
        XCTAssertTrue(waitUntil(20) { self.app.state == .runningForeground }, "the app did not come back to the front")
        report("activated", ["state": app.state.rawValue])

        // Offline (the last outage), the clip over: kill the app with audio the server has not acked.
        pause(until: live.addingTimeInterval(number("KILL_AT", 49)))
        report("before_kill", ["connection": value("status.connection") ?? "<none>"])
        kill()

        pause(until: live.addingTimeInterval(number("RELAUNCH_AT", 50)))
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        report("relaunched")
        // (w12) The next launch shows the session left open; its END (`session.end`) ends it without recording.
        XCTAssertTrue(element("session.end").waitForExistence(timeout: 10),
                      "after a kill the next launch must show the session left open (no `session.end` showing)")
        report("resumed", ["connection": value("status.connection") ?? "<none>"])

        // End while still offline: the app keeps the session and finishes the end when it reconnects. (w12, w13) The
        // session left open has its own END, so 0.8's Menu is not needed here.
        pause(until: live.addingTimeInterval(number("END_AT", 54)))
        tap("session.end", key: "end", fields: ["connection": value("status.connection") ?? "<none>"])
        pause(until: live.addingTimeInterval(number("DONE_AT", 74)))
        report("done", ["connection": value("status.connection") ?? "<none>"])
    }
}
