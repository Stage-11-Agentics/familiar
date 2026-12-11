import XCTest

/// W6 Controls, "Like, then why; and one key for the record" (PROTOCOL.md w6, seat W6 Controls).
final class W6Controls: FamiliarCheck {
    static let verdicts: [String] = ["like", "dislike", "excellent", "right_time", "new_to_me", "right_level", "useful",
                                     "not_great", "wrong_time", "too_basic", "too_technical", "miss"]

    /// A personal talk session whose server makes one card (the harness's viewer says until it does), and a second
    /// once this test has tapped `like` on the first (w7: FAMILIAR_SEND_PAUSE holds the side alone back meanwhile). On
    /// the first card, once it has been in view `guardWait` (w13 rule 8), in order: like; then, once the second card
    /// is in the feed, whether the first is still the card in view (`arrived`: w13 rule 7, while a side waits for its
    /// reason on the card in view nothing in the feed moves and `↑ 1 NEW`, `feed.latest`, counts the newcomer); then
    /// excellent, which sends it once, and
    /// like, dislike, useful, which change nothing (w7: its keys are locked). After the card
    /// shows, after the second arrives and after each tap, one look reports every feedback key's value and the frames
    /// of the card and its keys (`step`, the first `none`, the one after the arrival `arrived`). Then the record key:
    /// its frame, label and value on the record, after a tap (off), and after another (on), with `record.state`
    /// (`record`). Reports `live`, `card`, `tap`, `step`, `arrived`, `record`, `end`.
    func testLikeThenWhyAndTheRecordKey() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")

        var card = ""
        let shown: Bool = waitUntil(number("CARD_TIMEOUT", 40)) { () -> Bool in
            let seen = self.look()
            guard let id = self.ids("card", in: seen).first,
                  seen.contains(where: { $0.id == "feedback.\(id).like" }) else { return false }
            card = id
            return true
        }
        XCTAssertTrue(shown, "no card with `feedback.<id>.like` showed")
        report("card", ["id": card])
        // (w13 rule 8) The card came into view by itself: taps on it do nothing for 0.8 s.
        pause(Self.guardWait)
        step("none", card)
        tap("feedback.\(card).like", key: "tap", fields: ["card": card, "verdict": "like"])
        pause(0.6)
        step("like", card)
        var second = ""
        // (w13) The feed holds every card (only the card in view is sure to be on screen): the second is in the tree
        // once it came, in view or not.
        let arrived: Bool = waitUntil(number("SECOND_TIMEOUT", 20)) { () -> Bool in
            let seen = self.look()
            second = self.ids("card", in: seen).first(where: { $0 != card }) ?? ""
            return !second.isEmpty
        }
        pause(0.8)
        let seen = look()
        report("arrived", ["arrived": arrived, "second": second, "first_present": ids("card", in: seen).contains(card),
                           "in_view": value("feed", in: seen) ?? "<none>",
                           "latest": value("feed.latest", in: seen) ?? "<none>",
                           "cards": ids("card", in: seen)])
        step("arrived", card)
        for verdict in ["excellent", "like", "dislike", "useful"] {
            tap("feedback.\(card).\(verdict)", key: "tap", fields: ["card": card, "verdict": verdict])
            pause(0.6)
            step(verdict, card)
        }

        recordLook("on_before")
        tap("record.toggle", key: "record_tap", fields: ["to": "off"])
        waitUntil(5, every: 0.1) { () -> Bool in self.value("record.toggle") == "off" }
        pause(0.4)
        recordLook("off")
        tap("record.toggle", key: "record_tap", fields: ["to": "on"])
        waitUntil(5, every: 0.1) { () -> Bool in self.value("record.toggle") == "on" }
        pause(0.4)
        recordLook("on_after")
        endSession()
    }

    /// The values of every feedback key of `card` (`<none>` when absent) and the frames of the card, its two side
    /// keys and every reason key present.
    func step(_ verdict: String, _ card: String) {
        let seen = look()
        var values: [String: String] = [:]
        for v in Self.verdicts { values[v] = value("feedback.\(card).\(v)", in: seen) ?? "<none>" }
        var frames: [String: [Double]] = ["card": box("card.\(card)")]
        for v in Self.verdicts where values[v] != "<none>" { frames[v] = box("feedback.\(card).\(v)") }
        report("step", ["verdict": verdict, "values": values, "frames": frames,
                        "state": value("feedback.\(card).state", in: seen) ?? "<none>",
                        "line": label("feedback.\(card).state", in: seen) ?? ""])
    }

    func recordLook(_ when: String) {
        let key = element("record.toggle")
        report("record", ["when": when, "value": key.value.map { "\($0)" } ?? "<none>", "label": key.label,
                          "frame": box("record.toggle"), "state": value("record.state") ?? "<none>"])
    }

    /// An element's frame in points, [x, y, width, height], rounded to a tenth; empty when it is not there.
    func box(_ id: String) -> [Double] {
        let e = element(id)
        guard e.exists else { return [] }
        let f = e.frame
        return [f.minX, f.minY, f.width, f.height].map { (v: CGFloat) -> Double in (Double(v) * 10).rounded() / 10 }
    }
}
