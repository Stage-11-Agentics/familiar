import XCTest

/// W13 Scroll: the vertical feed moved by hand, with a long feed (the server's fake listener makes a card on every
/// third `say` of a viewer the Python side runs). Flicks to the oldest card and back to the newest, a slow pull past
/// each end held still, slow drags and medium flicks. Each move is reported (`move`: its name, the finger's travel and
/// speed) and then the feed at rest (`rest`: the card in view, its frame and the stage's). The Python side
/// (`checks/w13_scroll.py`) reads each move's travel from the app's feed log and makes the verdict.
final class W13Scroll: FamiliarCheck {
    private var stage = CGRect.zero

    private func frame(_ id: String) -> [Double] {
        let e = element(id)
        guard e.exists else { return [] }
        let f = e.frame
        return [f.minX, f.minY, f.width, f.height].map { Double($0) }
    }

    private func cards(_ seen: Seen) -> [String] {
        ids("card", in: seen)
    }

    /// The feed at rest, SETTLE s after the move: the card in view, its frame, its place in the feed and the stage.
    private func rest(_ name: String) {
        pause(number("SETTLE", 1.5))
        let seen = look()
        let inView = value("feed", in: seen) ?? ""
        let all = cards(seen)
        report("rest", ["name": name, "feed": inView, "index": all.firstIndex(of: inView) ?? -1, "count": all.count,
                        "card": inView == "listening" ? [] : frame("card.\(inView)"),
                        "stage": [stage.minX, stage.minY, stage.width, stage.height].map { Double($0) }])
    }

    /// One move by hand along the stage, at a fifth of its width right of the middle (clear of ✕ and the keys' words):
    /// from `y` (a fraction of the stage's height) by `dy` points at `velocity` points a second, the finger held `hold`
    /// s before it lifts; then the feed at rest.
    private func move(_ name: String, from y: CGFloat, by dy: CGFloat, velocity: CGFloat, hold: Double = 0) {
        report("move", ["name": name, "dy": Double(dy), "velocity": Double(velocity), "hold": hold])
        let x = stage.midX + stage.width * 0.2
        let from = app.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: x, dy: stage.minY + stage.height * y))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: dy)),
                   withVelocity: XCUIGestureVelocity(rawValue: velocity), thenHoldForDuration: hold)
        rest(name)
    }

    func testTheFeedMovesLikeAPage() {
        launch(["FAMILIAR_CARDS": "vertical"])
        guard waitLive(60) else { return XCTFail("the link never came up") }
        let want = Int(number("CARDS", 12))
        report("want_cards", ["n": want])
        let made = waitUntil(90, every: 0.5) { self.cards(self.look()).count >= want }
        stage = element("feed").frame
        report("cards_ready", ["made": made, "count": cards(look()).count])
        guard made else { return XCTFail("the feed never held \(want) cards") }
        pause(2)
        rest("start")
        let h = stage.height
        let fast = CGFloat(number("FAST", 2500))

        // 1. Flicks toward the oldest card, each from the stage's foot to near its top; then a slow pull past that end.
        for i in 0..<5 { move("flick_old_\(i)", from: 0.85, by: -h * 0.6, velocity: fast) }
        move("pull_old", from: 0.8, by: -h * 0.45, velocity: 400, hold: 3)
        // 2. Flicks back toward the newest; then a slow pull past the start (the listening page's top).
        for i in 0..<5 { move("flick_new_\(i)", from: 0.15, by: h * 0.6, velocity: fast) }
        move("pull_new", from: 0.2, by: h * 0.45, velocity: 400, hold: 3)
        // 3. Slow drags of about a card each way, and a medium flick each way.
        for i in 0..<3 { move("step_old_\(i)", from: 0.8, by: -h * 0.35, velocity: 300) }
        for i in 0..<2 { move("step_new_\(i)", from: 0.2, by: h * 0.35, velocity: 300) }
        move("medium_old", from: 0.75, by: -h * 0.4, velocity: 900)
        move("medium_new", from: 0.25, by: h * 0.4, velocity: 900)
    }
}
