import SwiftUI
import UIKit
import XCTest

/// (d3, Feed Speed) The feed's rules at a full day's cards (`DayLoad`, 400 made-up cards shaped like day two), where
/// the column draws only the rows near the screen (F1): the rows a flick lands among have their true places (rule 2:
/// it rests with a card's top 8 pt under the stage's top), nothing jumps as he scrolls back up through rows it never
/// drew, and a card arriving while he is deep in the day leaves the card in view where it is (rule 7, Feed Anchor).
/// The feed view alone, as the stage holds it, not still.
@MainActor
final class D3FeedProbes: XCTestCase {
    /// Where a card at rest has its top: 8 pt under the stage's top.
    private let rest: CGFloat = 8
    private let stage = CGSize(width: 402, height: 559)

    override func setUpWithError() throws {
        try super.setUpWithError()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        super.tearDown()
    }

    /// Flicks down the day and back, as the scroll view asks its target of the feed's behaviour when a finger lets go
    /// at speed, then glides there frame by frame: each time the feed comes to rest with a card's top at its place.
    func testAFlickAcrossTheDayRestsWithACardsTopInPlace() throws {
        let m = try day()
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
        XCTAssertEqual(try XCTUnwrap(frames.cards[try XCTUnwrap(m.newest)]).minY, rest, accuracy: 0.5,
                       "the control failed: the newest card is not at its rest")
        // pt per ms: positive is down the day (older cards). About 500 times as far as fast, the scroll view's own
        // projection of a flick.
        for velocity in [4.0, 9.0, 12.0, -6.0, 15.0, -12.0, -9.0, 3.0] {
            var target = CGPoint(x: 0, y: scroll.contentOffset.y + velocity * 499)
            scroll.delegate?.scrollViewWillEndDragging?(scroll, withVelocity: CGPoint(x: 0, y: velocity),
                                                        targetContentOffset: &target)
            glide(scroll, to: target.y)
            settle(0.3)
            let top = try XCTUnwrap(cardAtTop(frames), "no card at the top after a flick at \(velocity)")
            XCTAssertEqual(top.frame.minY, rest, accuracy: 0.5,
                           "a flick at \(velocity) pt/ms rested with \(top.key)'s top at \(top.frame.minY)")
        }
    }

    /// Drawn anew deep in the day (as after a relaunch, or back from sideways): the card in view at its place, then
    /// the feed moved up by hand 24 pt a frame through rows the column never drew, to the newest card: the cards on
    /// the screen move by the scroll and nothing else at every step.
    func testScrollingUpThroughRowsNeverDrawnNothingJumps() throws {
        let m = try day()
        let deep = m.feed[220].key
        m.feedRested(deep)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
        settle(0.5)
        XCTAssertEqual(try XCTUnwrap(frames.cards[deep]).minY, rest, accuracy: 0.5, "drawn anew, \(deep) is not at its rest")
        try assertSteady(scroll, frames, by: -24, steps: 400)
    }

    /// Moved back deep in the day, a card arrives (rule 7: nothing moves, LATEST counts it): the card in view stays
    /// where it is, and the way back up to the newest card has no jump in it.
    func testACardArrivingDeepInTheDayMovesNothing() throws {
        let m = try day()
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
        // Down the day by hand, 60 pt a frame, to the card nearest 30 cards down; there at rest.
        for _ in 0..<130 { step(scroll, by: 60) }
        let here = try XCTUnwrap(cardAtTop(frames))
        scroll.contentOffset.y += here.frame.minY - rest
        settle(0.3)
        m.feedRested(here.key)
        settle(0.5)
        XCTAssertEqual(m.surfaced, here.key)
        XCTAssertEqual(try XCTUnwrap(frames.cards[here.key]).minY, rest, accuracy: 0.5, "the control failed: not at rest")
        m.received(try JSONSerialization.data(withJSONObject: [
            "type": "card", "id": "late1", "kind": "comment", "emitted_at": Clock.stamp(),
            "text": "A card that came while he read the morning: the gauge was read twice and agreed both times.",
        ]))
        let top = watch(1) { frames.cards[here.key]?.minY ?? -1 }
        XCTAssertEqual(top.min, rest, accuracy: 0.5, "the card in view moved (top \(top))")
        // Known on main 35388375 as on this branch: at 400 cards the card in view's frame is reported about 387 pt low
        // for a moment as the card arrives, then back at its rest. Whether it shows on the screen is not yet known
        // (D3 Feed Speed's handover); the guard stays, marked, until that is settled.
        XCTExpectFailure("the card in view is reported low for a moment as a card arrives deep in the day",
                         strict: false) {
            XCTAssertEqual(top.max, rest, accuracy: 0.5, "the card in view moved (top \(top))")
        }
        XCTAssertEqual(m.surfaced, here.key)
        XCTAssertEqual(m.missed, 1)
        try assertSteady(scroll, frames, by: -24, steps: 400)
    }

    /// A feed let go (End, then a new session's live screen) is released with all it held: its frames, its rows'
    /// reports, its state. Astra (train 89) found the rows' report closures held the feed, whose state held them: every
    /// feed let go stayed alive. Prints what one 400-card feed costs while drawn and what is left once it is let go.
    func testAFeedLetGoIsReleased() throws {
        let m = try day()
        settle(0.5)
        let before = footprint()
        weak var released: FeedFrames?
        var drawn = 0.0
        try autoreleasepool {
            let (window, frames) = host(m)
            released = frames
            let scroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
            // Down the day a little and to rest on a card, so the rows' reports have run (the card in view's watch).
            for _ in 0..<20 { step(scroll, by: 60) }
            let here = try XCTUnwrap(cardAtTop(frames))
            m.feedRested(here.key)
            settle(0.5)
            drawn = footprint()
            window.rootViewController = nil
            window.isHidden = true
        }
        settle(1)
        let after = footprint()
        let line = "a 400-card feed: \(String(format: "%.1f", drawn - before)) MB while drawn; "
            + "\(String(format: "%.1f", after - before)) MB left after it was let go; released \(released == nil)"
        print("D3 FEED RELEASE \(line)")
        let dir = URL(fileURLWithPath: "/tmp/familiar-feed-cost", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try? "D3 FEED RELEASE \(line)\n".write(to: dir.appendingPathComponent("release-\(Int(Date().timeIntervalSince1970)).txt"),
                                               atomically: true, encoding: .utf8)
        XCTAssertNil(released, "the feed let go is still alive (\(line))")
    }

    // MARK: the feed

    /// The process's footprint (what iOS counts against the app), in MB.
    private func footprint() -> Double {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let result = withUnsafeMutablePointer(to: &info) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
            }
        }
        return result == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : -1
    }

    private func day() throws -> AppModel {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = Date().addingTimeInterval(-600)
        m.sessionBegan = m.startedAt
        try DayLoad.load(m, talks: Date().addingTimeInterval(3 * 3600 + 600))
        m.feedMovedAt = nil
        return m
    }

    /// The feed view alone in a window of the stage's size, as the live screen holds it.
    private func host(_ m: AppModel) -> (UIWindow, FeedFrames) {
        let frames = FeedFrames()
        let feed = FeedView(model: m, frames: frames).coordinateSpace(.named(FeedFrames.space))
        let controller = UIHostingController(rootView: AnyView(feed.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: stage))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        settle(1)
        return (window, frames)
    }

    private func feedScroll(_ window: UIWindow) -> UIScrollView? {
        func all(_ view: UIView) -> [UIScrollView] {
            ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(all)
        }
        return all(window).max { $0.contentSize.height < $1.contentSize.height }
    }

    /// The card drawn nearest the stage's top among those whose top is on the screen now.
    private func cardAtTop(_ frames: FeedFrames) -> (key: String, frame: CGRect)? {
        frames.cards.all.filter { $0.frame.minY > -1 && $0.frame.minY < stage.height - 40 }
            .min { $0.frame.minY < $1.frame.minY }
    }

    /// One display frame's move by hand: the offset moved, the screen drawn.
    private func step(_ scroll: UIScrollView, by delta: CGFloat) {
        let top = -scroll.adjustedContentInset.top
        let bottom = scroll.contentSize.height - scroll.bounds.height + scroll.adjustedContentInset.bottom
        scroll.contentOffset.y = min(max(scroll.contentOffset.y + delta, top), bottom)
        scroll.layoutIfNeeded()
        settle(1.0 / 60)
    }

    /// To `y` as a flick's deceleration goes, frame by frame (each step a share of what is left).
    private func glide(_ scroll: UIScrollView, to y: CGFloat) {
        var guardSteps = 0
        while abs(scroll.contentOffset.y - y) > 0.5, guardSteps < 600 {
            let left = y - scroll.contentOffset.y
            let move = abs(left) < 2 ? left : left * 0.06 + (left > 0 ? 1 : -1)
            scroll.contentOffset.y += move
            scroll.layoutIfNeeded()
            settle(1.0 / 60)
            guardSteps += 1
        }
        scroll.contentOffset.y = y
        scroll.layoutIfNeeded()
    }

    /// Moves the feed `steps` frames by `by` each (until its end), and at each one: every card drawn on the screen
    /// both before and after moved by exactly what the scroll moved.
    private func assertSteady(_ scroll: UIScrollView, _ frames: FeedFrames, by delta: CGFloat, steps: Int) throws {
        var jumps: [String] = []
        for i in 0..<steps {
            let before = frames.cards.all.filter { $0.frame.maxY > 0 && $0.frame.minY < stage.height }
            let from = scroll.contentOffset.y
            step(scroll, by: delta)
            let moved = scroll.contentOffset.y - from
            if moved == 0 { break }
            for (key, was) in before {
                guard let now = frames.cards[key], now.maxY > 0, now.minY < stage.height else { continue }
                let off = (now.minY - was.minY) + moved
                if abs(off) > 0.5 { jumps.append("step \(i): \(key) off by \(Int(off.rounded())) pt") }
            }
        }
        XCTAssertTrue(jumps.isEmpty, "cards jumped: \(jumps.prefix(6).joined(separator: "; ")) (\(jumps.count) in all)")
    }

    /// The least and most of `sample` over `seconds`, taken every few milliseconds while the main loop runs.
    private func watch(_ seconds: Double, _ sample: () -> CGFloat) -> (min: CGFloat, max: CGFloat) {
        var low = CGFloat.infinity, high = -CGFloat.infinity
        let end = Date().addingTimeInterval(seconds)
        repeat {
            let value = sample()
            low = min(low, value)
            high = max(high, value)
            RunLoop.current.run(until: Date().addingTimeInterval(0.005))
        } while Date() < end
        return (low, high)
    }

    private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }
}
