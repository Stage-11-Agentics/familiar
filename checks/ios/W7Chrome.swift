import XCTest

/// W7 Chrome, "the day's recording time" (PROTOCOL.md w7, seat W7 Chrome). One test, two sessions and a relaunch:
/// record, pause, back on, End; a new Start, record, kill the app and relaunch it (the second session resumes at
/// *(w12)* RESUME); record,
/// pause. At each step one look reports `record.time` (its value, *(w16, F65)* this session's whole recorded seconds;
/// its label; its frame) with `record.state` (`look`, by `when`): `rec1` after recording, `off1` just after the pause
/// and `off2` six seconds into it, `rec2` after recording again, `start2` once the new session is live, `rec3`,
/// `relaunch` once the resumed session shows, `rec4`, `final` paused at the end. *(w16, F65)* The day's total, named
/// in the Menu under END SESSION (`record.today`), is looked at twice (`today`, by `when`): `today1` in the Menu
/// opened for the first End, `today2` in the Menu opened for the last. Reports `live`, `look`, `today`, `tap`,
/// `killed`, `relaunched`, and (w13) `menu_open` before End (End is in the Menu).
final class W7Chrome: FamiliarCheck {
    func testTheDaysRecordingTime() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let record = number("RECORD_S", 6)

        pause(record + 2)
        timeLook("rec1")
        toggle(to: "off")
        pause(1)
        timeLook("off1")
        pause(number("PAUSE_S", 6))
        timeLook("off2")
        toggle(to: "on")
        pause(record)
        timeLook("rec2")

        // (w13) End is in the Menu: `menu.open`, then END SESSION.
        openMenu()
        todayLook("today1")
        tap("session.end", key: "tap", fields: ["what": "end"])
        XCTAssertTrue(element("session.start").waitForExistence(timeout: number("END_TIMEOUT", 30)),
                      "after End the start screen never showed `session.start`")
        // (w12) Start is held for a second after End: tap once it is armed again.
        XCTAssertTrue(waitUntil(5, every: 0.1) { (self.value("session.start") ?? "").lowercased().hasPrefix("armed") },
                      "Start never armed again after End")
        tap("session.start", key: "tap", fields: ["what": "start"])
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "the second session never read `live`")
        timeLook("start2")
        pause(record)
        timeLook("rec3")

        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        report("relaunched")
        // (w12) A launch never turns the mic on: the session left open goes on at RESUME.
        XCTAssertNotNil(tap("session.resume", key: "tap", timeout: 15, fields: ["what": "resume"]),
                        "after a kill the next launch must show the session left open (`session.resume`)")
        XCTAssertTrue(element("record.time").waitForExistence(timeout: 15),
                      "after RESUME the session must go on and show `record.time`")
        pause(1)
        timeLook("relaunch")
        pause(record)
        timeLook("rec4")
        toggle(to: "off")
        pause(1.5)
        timeLook("final")
        openMenu()
        todayLook("today2")
        endSession()
    }

    /// *(w16, F65)* `record.today`'s value and label, once the Menu is at rest.
    func todayLook(_ when: String) {
        pause(0.6)
        let seen = look()
        guard let today = seen.first(where: { $0.id == "record.today" }) else {
            report("today", ["when": when, "value": "<none>"])
            return
        }
        report("today", ["when": when, "value": today.value, "label": today.label])
    }

    /// Taps the record key and waits for its value to follow.
    func toggle(to value: String) {
        tap("record.toggle", key: "tap", fields: ["what": value])
        waitUntil(5, every: 0.1) { () -> Bool in self.value("record.toggle") == value }
    }

    /// `record.time`'s value and label from one snapshot (they change together each second), its frame, and
    /// `record.state`.
    func timeLook(_ when: String) {
        let seen = look()
        guard let time = seen.first(where: { $0.id == "record.time" }) else {
            report("look", ["when": when, "value": "<none>"])
            return
        }
        let f = element("record.time").frame
        report("look", ["when": when, "value": time.value, "label": time.label,
                        "frame": [f.minX, f.minY, f.width, f.height].map { (v: CGFloat) -> Double in
                            (Double(v) * 10).rounded() / 10 },
                        "state": value("record.state", in: seen) ?? "<none>"])
    }
}
