import XCTest

/// Device-only UI checks (scripts/device-drive, on Hoplite 17 or on a simulator on Atlas through ios/device/sim.py).
/// They live here, beside the probe build's other files, never under checks/ (the swarm lead's): the drive copies
/// this file into its build's FamiliarChecks sources. Like the lead's checks they find elements only by PROTOCOL.md's
/// identifiers, act as he does, and report `CHECK <key> <json>` lines; unlike them they also assert what each step
/// must show, since no Python side judges them but the drive's own verdicts.

/// The Schedule (PROTOCOL.md, "The iPhone app", W16 The Schedule).
final class DeviceSchedule: FamiliarCheck {
    /// A live session (FAMILIAR_AUTOSTART) whose server serves its programme (FAMILIAR_SCHEDULE_PHONE on). Once live,
    /// the Menu: its Schedule row (`schedule.open`) waited for until it reads anything but NOT ON THIS PHONE, up to
    /// CHECK_SCHEDULE_TIMEOUT (the programme fetched on the link; `schedule_row`). Opened (`schedule_open`): the sheet
    /// read once (`schedule`: the day shown, the bar's label, the days' band and cells, the zones and their counts,
    /// the rows on screen, the last line, and no empty state). Another day's cell (`day_tap`): the sheet shows that day
    /// (`day`). A name on a row, when one opens a page (`person_open`): the person's page over the Schedule
    /// (`person_page`), CLOSE back to the Schedule (`person_back`). Then `← MENU` and the Menu's CLOSE (`closed`), and
    /// the session ended.
    func testTheScheduleOpensFromTheMenu() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")

        openMenu()
        var row = "<none>"
        let fetched = waitUntil(number("SCHEDULE_TIMEOUT", 20)) {
            row = self.value("schedule.open") ?? "<none>"
            return row != "<none>" && row != "NOT ON THIS PHONE"
        }
        report("schedule_row", ["value": row, "fetched": fetched])
        guard fetched else {
            return XCTFail("the Menu's `schedule.open` reads \(row): no programme reached the phone")
        }
        tap("schedule.open", key: "schedule_open")
        guard element("schedule.view").waitForExistence(timeout: 5) else {
            report("missing", ["id": "schedule.view"])
            return XCTFail("`schedule.open` did not show the Schedule (`schedule.view`)")
        }
        pause(0.8)
        let seen = look()
        let days = seen.filter { $0.id.hasPrefix("schedule.day.") }
        let zones = seen.filter { $0.id.hasPrefix("schedule.zone.") }
        let rows = ids("schedule.row", in: seen)
        let shown = value("schedule.view", in: seen) ?? ""
        report("schedule", ["shown": shown, "label": label("schedule.label", in: seen) ?? "<none>",
                            "today": value("schedule.days", in: seen) ?? "<none>",
                            "days": days.map { "\($0.label)=\($0.value)" },
                            "zones": zones.map { "\($0.label)=\($0.value)" }, "rows": rows.count,
                            "first_rows": rows.prefix(4).map { label("schedule.row.\($0)", in: seen) ?? $0 },
                            "asof": label("schedule.asof", in: seen) ?? "<none>",
                            "empty": seen.contains { $0.id == "schedule.empty" }])
        XCTAssertFalse(seen.contains { $0.id == "schedule.empty" }, "the Schedule shows its empty state")
        XCTAssertFalse(days.isEmpty, "the Schedule shows no day (`schedule.day.<date>`)")
        XCTAssertFalse(rows.isEmpty, "the Schedule shows no session (`schedule.row.<id>`)")

        if let other = days.first(where: { $0.value != "on" }) {
            let date = String(other.id.dropFirst("schedule.day.".count))
            tap(other.id, key: "day_tap", fields: ["day": date])
            let moved = waitUntil(5) { self.value("schedule.view") == date }
            pause(0.5)
            let now = look()
            report("day", ["moved": moved, "from": shown, "shown": value("schedule.view", in: now) ?? "",
                           "label": label("schedule.label", in: now) ?? "",
                           "zones": now.filter { $0.id.hasPrefix("schedule.zone.") }.map { "\($0.label)=\($0.value)" },
                           "rows": ids("schedule.row", in: now).count])
            XCTAssertTrue(moved, "a tap on \(other.id) did not show that day")
        }

        let after = look()
        if let name = after.first(where: { $0.id.hasPrefix("schedule.row.") && $0.id.contains(".person.") }) {
            tap(name.id, key: "person_open", fields: ["label": name.label])
            let page = element("full.close").waitForExistence(timeout: 5)
            pause(0.5)
            let open = look()
            report("person_page", ["shown": page, "schedule_hidden": !open.contains { $0.id == "schedule.view" },
                                   "texts": open.filter { $0.id.hasPrefix("full.") }.prefix(6).map(\.id)])
            XCTAssertTrue(page, "a name on a row (\(name.id)) opened no page")
            if page {
                closePage(key: "person_close")
                let back = element("schedule.view").waitForExistence(timeout: 5)
                report("person_back", ["back": back, "shown": value("schedule.view") ?? ""])
                XCTAssertTrue(back, "CLOSE on the person's page did not come back to the Schedule")
            }
        } else {
            report("person_page", ["shown": false, "no_name": true])
        }

        let closed = closeDrawer(key: "schedule_close")
        report("closed", ["closed": closed, "schedule": element("schedule.view").exists])
        endSession()
    }
}

/// SAY OUT LOUD on a card that is not a proposal (F61, PROTOCOL.md `card.<id>.say`).
final class DeviceSayAloud: FamiliarCheck {
    /// A live session (FAMILIAR_AUTOSTART) whose server has FAMILIAR_SAY_CARDS on. Waits up to CHECK_CARD_TIMEOUT for a
    /// card in the feed with SAY OUT LOUD (`card.<id>.say`: a card's own key, never a proposal's), then rule 8's guard
    /// (`card`). Pressed (`say`): STOP in its place (`card.<id>.stop`, `stop_shown`), the voice under way (`speech.stop`
    /// reads `speaking`, `speaking`). STOP tapped past its 0.3 s guard (`stop`): SAY OUT LOUD back, STOP gone and the
    /// voice idle (`after`); no proposal shows at any point. Ends the session.
    func testACardIsSaidAloudAndStopped() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")

        var card = ""
        let found = waitUntil(number("CARD_TIMEOUT", 45)) {
            guard let key = self.look().first(where: { $0.id.hasPrefix("card.") && $0.id.hasSuffix(".say") })
            else { return false }
            card = String(key.id.dropFirst("card.".count).dropLast(".say".count))
            return !card.contains(".")
        }
        guard found else {
            report("missing", ["id": "card.<id>.say"])
            return XCTFail("no card in the feed has SAY OUT LOUD (`card.<id>.say`): is FAMILIAR_SAY_CARDS on?")
        }
        pause(Self.guardWait)
        toLatest()
        let key = "card.\(card).say", stop = "card.\(card).stop"
        var seen = look()
        report("card", ["id": card, "key": label(key, in: seen) ?? "<none>", "text": label("card.\(card).text", in: seen)
                        ?? label("card.\(card)", in: seen) ?? "", "in_view": value("feed", in: seen) ?? "",
                        "proposals": ids("proposal", in: seen)])
        guard let pressed = tap(key, key: "say", fields: ["card": card]) else { return }
        let stopShown = element(stop).waitForExistence(timeout: 3)
        report("stop_shown", ["shown": stopShown, "label": stopShown ? element(stop).label : "",
                              "key": element(key).exists])
        guard stopShown else { return XCTFail("after SAY OUT LOUD, STOP (`\(stop)`) never took the key's place") }
        let speaking = waitUntil(3, every: 0.1) { self.value("speech.stop") == "speaking" }
        report("speaking", ["speaking": speaking, "state": value("speech.stop") ?? "<none>",
                            "after_s": (Date().timeIntervalSince(pressed) * 1000).rounded() / 1000])
        XCTAssertTrue(speaking, "the voice never got under way (`speech.stop` never read `speaking`)")
        pause(until: pressed.addingTimeInterval(0.4))          // STOP takes no tap for 0.3 s after the press (SA1)
        guard element(stop).exists else {
            report("stop", ["missed": true, "state": value("speech.stop") ?? "<none>"])
            return XCTFail("the line ended before STOP could be tapped")
        }
        tap(stop, key: "stop", fields: ["card": card])
        let back = waitUntil(5) { self.element(key).exists && !self.element(stop).exists }
        seen = look()
        report("after", ["back": back, "state": value("speech.stop", in: seen) ?? "<none>",
                         "proposals": ids("proposal", in: seen)])
        XCTAssertTrue(back, "after STOP, SAY OUT LOUD (`\(key)`) did not come back")
        XCTAssertEqual(value("speech.stop", in: seen) ?? "idle", "idle", "the voice did not stop")
        XCTAssertTrue(ids("proposal", in: seen).isEmpty, "a proposal showed: the line was said as a proposal")
        endSession()
    }
}
