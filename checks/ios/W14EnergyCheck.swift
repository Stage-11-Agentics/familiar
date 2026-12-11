import XCTest

/// W14 Energy, the phone's side (w14_energy_phone.py): the room's energy in Tech, his more or less, and the switch.
final class W14EnergyCheck: FamiliarCheck {
    /// A personal session (autostart) on the check's scripted server, which sends `status` with `energy` `on`, a
    /// reading (CHECK_READING_LABEL as the line shows it) and an older one after it. In order: Tech opened, the reading
    /// and its keys; MORE; the keys after it, then CHECK_RESEND_WAIT s so a feedback sent again would reach the server;
    /// OFF in the switch and the line with no reading; ON again and the server's second reading (CHECK_SECOND_LABEL)
    /// with its keys open; the end. Reports `live`, `tech_open`, `reading`, `more`, `answered`, `off`, `switched_off`,
    /// `on`, `second`, `end`, `done`; each look carries the line, its keys, the switch and `tech.energy`.
    func testEnergyInTech() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")

        // (w13) In 0.8 Tech opens from the Menu, in its place.
        XCTAssertTrue(openTech(), "Tech never opened from the Menu")
        let first = param("READING_LABEL", "ENERGY 7 · LIVELY")
        var row: [String: Any] = [:]
        let shown: Bool = waitUntil(number("READING_TIMEOUT", 20)) { () -> Bool in
            row = self.energyLook()
            return (row["reading"] as? String) == first && (row["more_enabled"] as? Bool) == true
        }
        row["shown"] = shown
        report("reading", row)
        XCTAssertTrue(shown, "`energy.reading` never read \(first) with MORE enabled (last: \(row))")

        // His answer: MORE is filled and both keys are inert until the next reading.
        tap("energy.more", key: "more")
        let latched: Bool = waitUntil(5) { () -> Bool in
            row = self.energyLook()
            return (row["more"] as? String) == "on" && (row["more_enabled"] as? Bool) == false
                && (row["less_enabled"] as? Bool) == false
        }
        row["latched"] = latched
        report("answered", row)
        // Longer than the app's answerWait (5 s): an answered feedback must not go again.
        pause(number("RESEND_WAIT", 7))

        // The switch off: the line has no reading to show and its keys are off.
        tap("setting.energy.off", key: "off")
        let none = param("OFF_LABEL", "ENERGY · —")
        let off: Bool = waitUntil(10) { () -> Bool in
            row = self.energyLook()
            return (row["setting_off"] as? String) == "on" && (row["reading"] as? String) == none
                && (row["state"] as? String) == "off"
        }
        row["switched"] = off
        report("switched_off", row)

        // On again: the server's next reading opens the keys afresh.
        tap("setting.energy.on", key: "on")
        let second = param("SECOND_LABEL", "ENERGY 3 · CALM")
        let reset: Bool = waitUntil(number("READING_TIMEOUT", 20)) { () -> Bool in
            row = self.energyLook()
            return (row["reading"] as? String) == second && (row["more_enabled"] as? Bool) == true
                && (row["less_enabled"] as? Bool) == true
        }
        row["reset"] = reset
        report("second", row)

        endSession()
    }

    /// The energy line, its keys, the switch and `tech.energy`, from one snapshot (labels and values) and the keys'
    /// own elements (enabled).
    func energyLook() -> [String: Any] {
        let seen = look()
        var row: [String: Any] = ["start": Self.stamp()]
        row["reading"] = label("energy.reading", in: seen) ?? "<none>"
        row["level"] = value("energy.reading", in: seen) ?? "<none>"
        row["less"] = value("energy.less", in: seen) ?? "<none>"
        row["more"] = value("energy.more", in: seen) ?? "<none>"
        row["setting_on"] = value("setting.energy.on", in: seen) ?? "<none>"
        row["setting_off"] = value("setting.energy.off", in: seen) ?? "<none>"
        row["detail"] = label("tech.energy", in: seen) ?? "<none>"
        row["state"] = value("tech.energy", in: seen) ?? "<none>"
        for key in ["less", "more"] {
            let target = element("energy.\(key)")
            row["\(key)_enabled"] = target.exists ? target.isEnabled : false
        }
        return row
    }
}
