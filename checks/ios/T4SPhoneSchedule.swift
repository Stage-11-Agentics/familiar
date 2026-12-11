import XCTest

/// T4S, "When and where a person speaks, on the phone" (PROTOCOL.md, "The iPhone app", w6).
final class T4SPhoneSchedule: FamiliarCheck {
    /// What one read of the screen shows of one person: the frame of their `person.<slug>` card (the first, or nil),
    /// (w13) whether it lies whole inside the feed's frame (on screen: the feed holds every card of the day, and only
    /// the card in view is sure to be on screen), how many person cards the feed holds, their
    /// `person.<slug>.speaking` line (label, value and frame, or nil) and
    /// (w12) its `person.<slug>.countdown` (label and frame),
    /// the labels of `person.<slug>.one_line` and `person.<slug>.opener.<n>`, and every label inside their card.
    struct Look: Equatable {
        var card: CGRect?
        var whole = false
        var people = 0
        var line: String?
        var state: String?
        var lineFrame: CGRect?
        var countdown: String?
        var countdownFrame: CGRect?
        var oneLine: String?
        var openers: [String] = []
        var texts: [String] = []

        var fields: [String: Any] {
            ["card": card.map(box) ?? NSNull(), "whole": whole, "people": people, "line": line ?? NSNull(),
             "state": state ?? NSNull(),
             "line_frame": lineFrame.map(box) ?? NSNull(), "countdown": countdown ?? NSNull(),
             "countdown_frame": countdownFrame.map(box) ?? NSNull(), "one_line": oneLine ?? NSNull(),
             "openers": openers, "texts": texts]
        }
    }

    /// A personal session (FAMILIAR_AUTOSTART) whose scripted transcript introduces the people of CHECK_SLUGS
    /// (comma-separated), the app run in the time zone CHECK_APP_TZ when given (its `TZ`). Once live, reads the
    /// screen every CHECK_POLL s until CHECK_WATCH_UNTIL (unix seconds) and reports `person_look` {slug, card, whole,
    /// people, line, state, line_frame, countdown, countdown_frame, one_line, openers, texts} whenever what it shows of
    /// a person changes (frames as [x, y, w, h]). Taps nothing but the Menu and `session.end` (w13: REST is gone, and
    /// each card comes into view at the top of the feed as it arrives). Reports `live`, `person_look`, `watched`,
    /// `end`.
    func testSpeakingLine() {
        let zone = param("APP_TZ", "")
        launch(zone.isEmpty ? [:] : ["TZ": zone])
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let slugs = param("SLUGS", "").split(separator: ",").map { String($0) }
        let poll = number("POLL", 0.3)
        let until = Date(timeIntervalSince1970: number("WATCH_UNTIL", Date().timeIntervalSince1970 + 60))
        var last: [String: Look] = [:]
        while Date() < until {
            guard let looks = read(slugs) else { return }
            let at = Date()
            for slug in slugs {
                let now = looks[slug] ?? Look()
                guard now != (last[slug] ?? Look()) else { continue }
                last[slug] = now
                var row = now.fields
                row["slug"] = slug
                report("person_look", row, at: at)
            }
            pause(poll)
        }
        report("watched")
        endSession()
    }

    /// One read of the screen (one snapshot, three tries as `look()` makes): each slug's look. nil (and a failure)
    /// when the snapshot fails three times running.
    func read(_ slugs: [String]) -> [String: Look]? {
        var root: (any XCUIElementSnapshot)?
        var problem = ""
        for attempt in 0..<3 {
            do {
                root = try app.snapshot()
                break
            } catch {
                problem = "\(error)"
                if attempt < 2 { pause(0.2) }
            }
        }
        guard let root else {
            report("snapshot_failed", ["error": problem])
            XCTFail("could not read the app's screen (snapshot failed 3 times: \(problem))")
            return nil
        }
        let wanted = Set(slugs)
        var looks: [String: Look] = [:]
        var people = 0
        var feed: CGRect?
        func walk(_ node: any XCUIElementSnapshot, card: String?) {
            var card = card
            if node.identifier == "feed", feed == nil { feed = node.frame }
            if node.identifier.hasPrefix("person.") {
                let rest = String(node.identifier.dropFirst("person.".count))
                let parts = rest.split(separator: ".", maxSplits: 1).map { String($0) }
                let slug = parts[0]
                if parts.count == 1 {
                    people += 1
                    if wanted.contains(slug), looks[slug]?.card == nil {
                        looks[slug, default: Look()].card = node.frame
                        card = slug
                    }
                } else if wanted.contains(slug), card == slug {
                    switch parts[1] {
                    case "speaking":
                        looks[slug, default: Look()].line = node.label
                        looks[slug, default: Look()].state = node.value.map { "\($0)" } ?? ""
                        looks[slug, default: Look()].lineFrame = node.frame
                    case "countdown":
                        looks[slug, default: Look()].countdown = node.label
                        looks[slug, default: Look()].countdownFrame = node.frame
                    case "one_line":
                        looks[slug, default: Look()].oneLine = node.label
                    case let part where part.hasPrefix("opener."):
                        looks[slug, default: Look()].openers.append(node.label)
                    default:
                        break
                    }
                }
            }
            if let card, !node.label.isEmpty { looks[card, default: Look()].texts.append(node.label) }
            for child in node.children { walk(child, card: card) }
        }
        walk(root, card: nil)
        for slug in looks.keys {
            looks[slug]?.people = people
            if let frame = looks[slug]?.card, let feed { looks[slug]?.whole = feed.insetBy(dx: -1, dy: -1).contains(frame) }
        }
        return looks
    }
}

/// A rectangle as [x, y, width, height] in whole points.
private func box(_ r: CGRect) -> [Double] {
    [r.minX, r.minY, r.width, r.height].map { Double($0.rounded()) }
}
