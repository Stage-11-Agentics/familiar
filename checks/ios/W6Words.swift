import XCTest

/// W6, "Words as he speaks": the phone's own words show in what it hears while they are said, before Atlas's line for
/// the same speech, which then takes their place; off the record they leave at once; without a recognizer the screen
/// shows Atlas's lines as before and only the technical view says why.
final class W6Words: FamiliarCheck {
    typealias Shot = (seen: Seen, start: Date, end: Date)

    func timedLook() -> Shot {
        let start = Date()
        let seen = look()
        return (seen, start, Date())
    }

    /// One look at what it hears: `hearing.live` (label and value, or null), every `hearing.line` (value its id, label
    /// its text), and `record.state`, with the look's start and end.
    func reportLook(_ key: String, _ shot: Shot, _ extra: [String: Any] = [:]) {
        var row = extra
        let live = shot.seen.first { $0.id == "hearing.live" }
        row["live"] = live.map { $0.label } ?? NSNull()
        row["live_value"] = live.map { $0.value } ?? NSNull()
        row["lines"] = shot.seen.filter { $0.id == "hearing.line" }.map { ["id": $0.value, "text": $0.label] }
        row["record"] = value("record.state", in: shot.seen) ?? "<none>"
        row["start"] = Self.stamp(shot.start)
        row["end"] = Self.stamp(shot.end)
        report(key, row, at: shot.start)
    }

    func frame(_ id: String) -> [String: Double]? {
        let target = element(id)
        guard target.exists else { return nil }
        let f = target.frame
        return ["x": f.minX, "y": f.minY, "w": f.width, "h": f.height]
    }

    /// Opens the technical view, reports `tech.words` (value and label) as `key`, and closes it. (w13) Tech is in the
    /// Menu (`menu.open`, then `tech.open`) and closes it (`closeDrawer`: `← MENU`, then the Menu's ✕ CLOSE).
    func reportTech(_ key: String) {
        openTech(key: key + "_open")
        var shot: Shot = timedLook()
        _ = waitUntil(5) { () -> Bool in
            shot = self.timedLook()
            return self.value("tech.words", in: shot.seen) != nil
        }
        report(key, ["value": value("tech.words", in: shot.seen) ?? "<none>",
                     "label": label("tech.words", in: shot.seen) ?? ""], at: shot.start)
        closeDrawer(key: key + "_close")
    }

    /// A personal session (autostart) whose input is spoken sentences (CHECK_WATCH_S of watching from `live`) and
    /// whose words come from the words relay (FAMILIAR_WORDS). Looks at what it hears as often as it can (`look`).
    /// When `hearing.live` first holds CHECK_OFF_MARKER it goes off the record (`off`), looks at once (`after_off`),
    /// reads the technical view (`tech_off`), and goes back on CHECK_OFF_S after the off tap (`on`). The frames of
    /// `hearing.live` (the first time it shows) and of the newest `hearing.line` while no words show are
    /// `live_frame` and `line_frame`. Then `tech` and the end.
    func testWordsBeforeLines() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let marker = param("OFF_MARKER", "bicycle").lowercased()
        let offFor = number("OFF_S", 8)
        let until = Date().addingTimeInterval(number("WATCH_S", 50))
        var offAt: Date?
        var onDone = false
        var liveFrame = false
        while Date() < until {
            let shot = timedLook()
            reportLook("look", shot)
            let live = shot.seen.first { $0.id == "hearing.live" }
            if !liveFrame, live != nil, let f = frame("hearing.live") {
                liveFrame = true
                report("live_frame", f)
            }
            if offAt == nil, (live?.label ?? "").lowercased().contains(marker) {
                offAt = tap("record.toggle", key: "off")
                reportLook("after_off", timedLook())
                reportTech("tech_off")
            } else if let offAt, !onDone, Date() >= offAt.addingTimeInterval(offFor) {
                tap("record.toggle", key: "on")
                onDone = true
            }
            pause(0.1)
        }
        let last = timedLook()
        reportLook("final", last)
        if last.seen.first(where: { $0.id == "hearing.live" }) == nil {
            let lines = app.descendants(matching: .any).matching(identifier: "hearing.line")
            if lines.count > 0 {
                let f = lines.element(boundBy: lines.count - 1).frame
                report("line_frame", ["x": f.minX, "y": f.minY, "w": f.width, "h": f.height])
            }
        }
        reportTech("tech")
        endSession()
    }

    /// A personal session on this simulator's own recognizer (none: SpeechTranscriber is unavailable here). Looks at
    /// what it hears for CHECK_WATCH_S (`look`), counts texts on the live screen that speak of a speech model or a
    /// recognizer (`in_face`), then reads the technical view (`tech`) and ends.
    func testFallbackShowsAtlasLines() {
        launch(dropping: ["FAMILIAR_WORDS"])
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let until = Date().addingTimeInterval(number("WATCH_S", 20))
        while Date() < until {
            reportLook("look", timedLook())
            pause(0.25)
        }
        let words = NSPredicate(format: "label CONTAINS[c] %@ OR label CONTAINS[c] %@ OR label CONTAINS[c] %@",
                                "speech model", "recogni", "SpeechTranscriber")
        report("in_face", ["count": app.staticTexts.matching(words).count])
        reportTech("tech")
        endSession()
    }
}
