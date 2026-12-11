import SwiftUI
import UIKit
import XCTest

/// (d3, F5) Atin after day two: "whenever I scroll all the cards down, it'd be nice if that kind of backdrop pattern
/// that says listening appears a little bit quicker". The mark and its lines behind the feed followed the card in
/// view, which changes only once the scroll comes to rest; they now follow the scroll: they show as the newest card's
/// top passes under them (they show whole, rule 1), and go as it comes back over them, with no rest in between.
@MainActor
final class D3BackdropProbes: XCTestCase {
    private let stage = CGSize(width: 402, height: 559)

    func testTheBackdropShowsAsTheCardsLeaveItWithoutARest() throws {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = Date()
        m.sessionBegan = m.startedAt
        try DayLoad.load(m, count: 12, talks: Date().addingTimeInterval(4 * 3600))
        let newest = try XCTUnwrap(m.newest)
        XCTAssertEqual(m.surfaced, newest)

        let backdrop = Backdrop(shows: false)
        // The mark and its lines as the live screen lays them out (any height: the edge moves with it).
        backdrop.height = 252
        let frames = FeedFrames()
        let feed = FeedView(model: m, frames: frames, backdrop: backdrop).coordinateSpace(.named(FeedFrames.space))
        let controller = UIHostingController(rootView: AnyView(feed.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: stage))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        defer { window.isHidden = true }
        settle(1)
        let scroll = try XCTUnwrap(scrolls(window).max { $0.contentSize.height < $1.contentSize.height })
        XCTAssertEqual(try XCTUnwrap(frames.cards[newest]).minY, 8, accuracy: 0.5, "the control failed: not at rest")
        XCTAssertFalse(backdrop.shows, "the backdrop shows under a card at rest")

        // Up toward the listening page by hand, 6 pt a frame, never resting: it shows once the newest card's top is
        // under the mark and its lines, centred on the stage.
        let edge = (stage.height + backdrop.height) / 2
        var cameAt: CGFloat?
        for _ in 0..<200 where cameAt == nil {
            step(scroll, by: -6)
            if backdrop.shows { cameAt = frames.cards[newest]?.minY }
        }
        let came = try XCTUnwrap(cameAt, "the backdrop never showed on the way to the listening page")
        XCTAssertEqual(came, edge, accuracy: 6.5, "it showed with the newest card's top at \(came), not under the lines")
        XCTAssertEqual(m.surfaced, newest, "the control failed: a rest named the listening page")

        // On to the start, then back down: it goes as the card's top comes back over the lines.
        for _ in 0..<200 { step(scroll, by: -6) }
        XCTAssertTrue(backdrop.shows)
        var wentAt: CGFloat?
        for _ in 0..<200 where wentAt == nil {
            step(scroll, by: 6)
            if !backdrop.shows { wentAt = frames.cards[newest]?.minY }
        }
        let went = try XCTUnwrap(wentAt, "the backdrop stayed with the card coming back over it")
        XCTAssertEqual(went, edge, accuracy: 6.5, "it went with the newest card's top at \(went)")
    }

    private func scrolls(_ view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrolls)
    }

    private func step(_ scroll: UIScrollView, by delta: CGFloat) {
        let top = -scroll.adjustedContentInset.top
        let bottom = scroll.contentSize.height - scroll.bounds.height + scroll.adjustedContentInset.bottom
        scroll.contentOffset.y = min(max(scroll.contentOffset.y + delta, top), bottom)
        scroll.layoutIfNeeded()
        settle(1.0 / 60)
    }

    private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }
}
