import XCTest

/// A4, "The phone shows what it hears and what the listener does".
final class A4PhoneTech: FamiliarCheck {
    typealias Shot = (seen: Seen, start: Date, end: Date)

    static let verdicts: [String] = ["like", "dislike", "excellent", "right_time", "new_to_me", "right_level", "useful",
                                     "not_great", "wrong_time", "too_basic", "too_technical", "miss"]

    /// The first `tech.event` label starting with `listener`, and the start of the look that saw it.
    var listenerEvent: String = ""
    var listenerEventAt: String = ""

    /// A personal session (autostart) whose server emits a scripted transcript and whose relay (a4_phone_tech.py)
    /// injects `listener` messages, from CHECK_LISTENER_LEAD s after the first typed `say` (CHECK_SAY_TEXT), and a
    /// card carrying `would_say` after the second (CHECK_LINE_TEXT). In order: the hearing band before and after the
    /// first lines; the technical view opened from the Menu (w13) and read; the first line typed on a page of his own
    /// (CHAT on the listening page, which closes Tech), the page closed and Tech opened again; the injected requests
    /// watched, the view closed (CLOSE, `drawer.close`); the hearing band once the last scripted line (CHECK_LAST_TEXT)
    /// is in; the second line typed on the page of the card in view (his own); the page closed, the card
    /// (CHECK_CARD_ID) brought into view, its feedback given and then tried again; off the record and back; the end.
    /// Reports `live`, `hint`, `hearing`, `tech_opened`, `typed`, `r1_thinking`, `r1_done`, `r2_done`, `r3_done`,
    /// `requests`, `tech_closed`, `hearing_after`, `line_typed`, `line_seen`, `feedback_line`, `feedback_locked`,
    /// `off`, `off_state`, `on`, `on_state`, `end`, and `keyboard` after each send.
    func testHearingAndTechView() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        // (w13) The relay's script starts this long after the first `say`: the line is typed on a page, which must be
        // closed and Tech opened again from the Menu before r1 is watched.
        let lead = number("LISTENER_LEAD", 6)

        // 1. Before any transcript line: the hint.
        var shot: Shot = timedLook()
        // (w13) The thinking mark, read here with no sheet over the top line and no listener message yet.
        report("hint", ["hint": present("hearing.hint", shot.seen), "lines": band(shot.seen).values.count,
                        "thinking": value("listener.thinking", in: shot.seen) ?? "<none>"],
               at: shot.start)

        // 2. Two lines in, and a moment later: the band, and no hint.
        let two: Bool = waitUntil(number("LINES_TIMEOUT", 40)) { () -> Bool in
            shot = self.timedLook()
            return self.band(shot.seen).values.count >= 2
        }
        if two {
            pause(1)
            shot = timedLook()
        }
        reportBand("hearing", shot, ["enough": two])

        // 3. The technical view, before any listener message: (w13) from the Menu, in its sheet over the whole screen,
        // which covers the Menu key (`tech.open` is the Menu's row and is gone with the Menu).
        openTech()
        let opened: Bool = waitUntil(10) { () -> Bool in
            shot = self.timedLook()
            return self.present("tech.view", shot.seen) && self.present("tech.connection", shot.seen)
        }
        report("tech_opened", ["ready": opened,
                               "view": present("tech.view", shot.seen),
                               "open": value("menu.open", in: shot.seen) ?? "<none>",
                               "none": present("tech.none", shot.seen),
                               "connection": value("tech.connection", in: shot.seen) ?? "<none>",
                               "thinking": value("listener.thinking", in: shot.seen) ?? "<none>"], at: shot.start)

        // 4. The sync point: the relay starts its listener script on this `say`. (w13) Typed on a card's page: Tech's
        // sheet covers CHAT, so it is closed first; CHAT on the listening page opens a page of his own; SEND makes it a
        // card of his own. Then the page
        // closes and Tech opens again.
        let marker = param("SAY_TEXT", "A4 listener marker 7316")
        let said: Date = typeOnPage(marker, key: "typed") ?? Date()
        report("keyboard", ["after": "typed", "up": app.keyboards.firstMatch.exists])
        closePage()
        openTech()

        // 5. The injected requests: r1 in flight, r1 done (card), r2 held, r3 error, r4 in flight.
        let r1Seen: Bool = waitUntil(left(said, lead + 8)) { () -> Bool in
            shot = self.timedLook()
            self.scanEvents(shot)
            return self.present("tech.request.r1", shot.seen)
        }
        report("r1_thinking", ["seen": r1Seen,
                               "value": value("tech.request.r1", in: shot.seen) ?? "<none>",
                               "label": label("tech.request.r1", in: shot.seen) ?? "",
                               "thinking": value("listener.thinking", in: shot.seen) ?? "<none>"], at: shot.start)
        let r1Done: Bool = waitUntil(left(said, lead + 20)) { () -> Bool in
            shot = self.timedLook()
            self.scanEvents(shot)
            return (self.value("tech.request.r1", in: shot.seen) ?? "") == "card"
        }
        report("r1_done", ["seen": r1Done,
                           "value": value("tech.request.r1", in: shot.seen) ?? "<none>",
                           "label": label("tech.request.r1", in: shot.seen) ?? "",
                           "spend": value("tech.spend", in: shot.seen) ?? "<none>"], at: shot.start)
        let later: [(key: String, id: String, outcome: String, by: Double)] = [("r2_done", "r2", "held", 22),
                                                                                ("r3_done", "r3", "error", 24)]
        for (key, id, outcome, by) in later {
            let seen: Bool = waitUntil(left(said, lead + by)) { () -> Bool in
                shot = self.timedLook()
                self.scanEvents(shot)
                return (self.value("tech.request.\(id)", in: shot.seen) ?? "") == outcome
            }
            report(key, ["seen": seen,
                         "value": value("tech.request.\(id)", in: shot.seen) ?? "<none>",
                         "label": label("tech.request.\(id)", in: shot.seen) ?? ""], at: shot.start)
        }
        let r4Seen: Bool = waitUntil(left(said, lead + 26)) { () -> Bool in
            shot = self.timedLook()
            self.scanEvents(shot)
            return self.present("tech.request.r4", shot.seen)
        }
        var events: [String] = []
        for item in shot.seen where item.id == "tech.event" { events.append(item.label) }
        report("requests", ["seen": r4Seen,
                            "ids": ids("tech.request", in: shot.seen),
                            "r4": value("tech.request.r4", in: shot.seen) ?? "<none>",
                            "none": present("tech.none", shot.seen),
                            "thinking": value("listener.thinking", in: shot.seen) ?? "<none>",
                            "spend": value("tech.spend", in: shot.seen) ?? "<none>",
                            "events": events,
                            "listener_event": listenerEvent,
                            "listener_event_at": listenerEventAt], at: shot.start)

        // 6. Close the technical view: (w13) `← MENU`, then the Menu's ✕ CLOSE (`closeDrawer`); the Menu key reads
        // `closed`.
        closeDrawer(key: "tech_close")
        let closed: Bool = waitUntil(10) { () -> Bool in
            shot = self.timedLook()
            return !self.present("tech.view", shot.seen)
        }
        report("tech_closed", ["closed": closed,
                               "view": present("tech.view", shot.seen),
                               "open": value("menu.open", in: shot.seen) ?? "<none>"], at: shot.start)

        // The band once the last scripted line is in: at most three, the newest last.
        let lastText = norm(param("LAST_TEXT", ""))
        let lastIn: Bool = waitUntil(number("LAST_LINE_TIMEOUT", 30)) { () -> Bool in
            shot = self.timedLook()
            guard let newest = self.band(shot.seen).labels.last else { return false }
            return self.norm(newest) == lastText
        }
        if lastIn {
            pause(0.5)
            shot = timedLook()
        }
        reportBand("hearing_after", shot, ["last_in": lastIn])

        // A line the agent would have said: a card like any other, with feedback given once. (Atin, Dec 5: nothing is
        // spoken, so the accept, the spoken line and its STOP are no longer driven here.)
        let line = param("LINE_TEXT", "A4 line marker 5520")
        let cid = param("CARD_ID", "c-a4-say")
        let card = "card.\(cid)"
        // (w13) Typed on the page of the card in view (his own first line's card); the page stays open after SEND, so
        // it is closed to see the feed.
        typeOnPage(line, key: "line_typed")
        report("keyboard", ["after": "line_typed", "up": app.keyboards.firstMatch.exists])
        closePage()
        let shown: Bool = waitUntil(15) { () -> Bool in
            self.toLatest()
            shot = self.timedLook()
            return self.present(card + ".text", shot.seen)
        }
        if shown {
            bringIntoView(card, key: cid)
            pause(0.5)
            shot = timedLook()
        }
        report("line_seen", ["card": present(card + ".text", shot.seen),
                             "label": label(card + ".text", in: shot.seen) ?? "",
                             "proposals": ids("proposal", in: shot.seen),
                             "say": present(card + ".say", shot.seen),
                             "stop_key": value("speech.stop", in: shot.seen) ?? "<none>"], at: shot.start)
        // w6: a side, then its reason. (w13 rule 8) Not within the guard after it arrived.
        pause(Self.guardWait)
        tap("feedback.\(cid).like", key: "feedback_like")
        waitUntil(5) { () -> Bool in
            (self.value("feedback.\(cid).like") ?? "") == "on"
        }
        tap("feedback.\(cid).excellent", key: "feedback_excellent")
        waitUntil(5) { () -> Bool in
            shot = self.timedLook()
            return (self.value("feedback.\(cid).state", in: shot.seen) ?? "") == "sent"
        }
        report("feedback_line", ["values": feedback(cid, shot.seen), "state": state(cid, shot.seen)], at: shot.start)
        // The other side, then another reason: its feedback is sent, so the keys are locked.
        pause(Self.guardWait)
        tap("feedback.\(cid).dislike", key: "feedback_dislike")
        pause(0.5)
        tap("feedback.\(cid).useful", key: "feedback_useful")
        pause(1)
        shot = timedLook()
        report("feedback_locked", ["values": feedback(cid, shot.seen), "state": state(cid, shot.seen)], at: shot.start)

        // 7. Off the record and back: `record.state` follows `record.toggle`.
        tap("record.toggle", key: "off")
        let wentOff: Bool = waitUntil(5) { () -> Bool in
            shot = self.timedLook()
            return self.recordIs("off", shot.seen)
        }
        report("off_state", recordRow(shot.seen, wentOff), at: shot.start)
        tap("record.toggle", key: "on")
        let wentOn: Bool = waitUntil(5) { () -> Bool in
            shot = self.timedLook()
            return self.recordIs("on", shot.seen)
        }
        report("on_state", recordRow(shot.seen, wentOn), at: shot.start)

        // 8. The end.
        endSession()
    }

    // MARK: helpers

    /// Where the feedback on `id` stands (w7): `feedback.<id>.state`'s value and label.
    func state(_ id: String, _ seen: Seen) -> [String] {
        [value("feedback.\(id).state", in: seen) ?? "<none>", label("feedback.\(id).state", in: seen) ?? ""]
    }

    /// One snapshot of the app's tree with the moments just before and after it.
    func timedLook() -> Shot {
        let start = Date()
        let seen = look()
        return (seen, start, Date())
    }

    func present(_ id: String, _ seen: Seen) -> Bool {
        for item in seen where item.id == id { return true }
        return false
    }

    /// The `hearing.line` elements in tree order: their labels (texts) and values (transcript ids).
    func band(_ seen: Seen) -> (labels: [String], values: [String]) {
        var labels: [String] = []
        var values: [String] = []
        for item in seen where item.id == "hearing.line" {
            labels.append(item.label)
            values.append(item.value)
        }
        return (labels, values)
    }

    func reportBand(_ key: String, _ shot: Shot, _ extra: [String: Any] = [:]) {
        let lines = band(shot.seen)
        var row = extra
        row["labels"] = lines.labels
        row["values"] = lines.values
        row["hint"] = present("hearing.hint", shot.seen)
        row["start"] = Self.stamp(shot.start)
        row["end"] = Self.stamp(shot.end)
        report(key, row, at: shot.start)
    }

    /// The value of every `feedback.<id>.<verdict>`, by verdict (`<none>` when absent).
    func feedback(_ id: String, _ seen: Seen) -> [String: String] {
        var out: [String: String] = [:]
        for verdict in Self.verdicts {
            out[verdict] = value("feedback.\(id).\(verdict)", in: seen) ?? "<none>"
        }
        return out
    }

    func recordIs(_ want: String, _ seen: Seen) -> Bool {
        let state: String = value("record.state", in: seen) ?? ""
        let toggle: String = value("record.toggle", in: seen) ?? ""
        return state == want && toggle == want
    }

    func recordRow(_ seen: Seen, _ flipped: Bool) -> [String: Any] {
        ["flipped": flipped,
         "state": value("record.state", in: seen) ?? "<none>",
         "label": label("record.state", in: seen) ?? "",
         "toggle": value("record.toggle", in: seen) ?? "<none>",
         "thinking": value("listener.thinking", in: seen) ?? "<none>"]
    }

    /// Notes the first `tech.event` row whose label starts with `listener`.
    func scanEvents(_ shot: Shot) {
        guard listenerEvent.isEmpty else { return }
        for item in shot.seen where item.id == "tech.event" && item.label.hasPrefix("listener") {
            listenerEvent = item.label
            listenerEventAt = Self.stamp(shot.start)
            return
        }
    }

    /// Seconds from now until `seconds` after `from`, at least one.
    func left(_ from: Date, _ seconds: Double) -> Double {
        max(1, from.addingTimeInterval(seconds).timeIntervalSinceNow)
    }

    func norm(_ text: String) -> String {
        text.split(whereSeparator: { (c: Character) -> Bool in c.isWhitespace }).joined(separator: " ")
    }
}
