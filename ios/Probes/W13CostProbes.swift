import SwiftUI
import UIKit
import XCTest

/// (w13) The review's item 7 (F5): the feed's cost as the day grows. The live screen with the day's cards in a window,
/// drawn as the phone draws it and NOT still (no FAMILIAR_STILL, no Reduce Motion: every check sets FAMILIAR_STILL, so
/// none of them sees this), timed on the main thread's own CPU clock (`CLOCK_THREAD_CPUTIME_ID`: the screen and the
/// probe share the main thread, and the probe only waits). A third of the cards are people whose talk counts down.
///
/// - At rest: the main thread's milliseconds per second of the clock with nothing arriving, at 0, 30 and 300 cards
///   (1000 is a main thread with no time left); at 300 also with a side waiting for its reason (its line counts down
///   each second) and with a listener request in flight (the thinking mark steps).
/// - Per arrival, at 30 and 300 cards: the main thread's milliseconds from a card's message until the feed is at rest
///   with it in view (`settleAfter`, less the rest's own share over that time); of that the message's own handling
///   (`received`, synchronous) and the first layout of the screen with it (`layoutIfNeeded`). At 300 cards both with no
///   session id, so nothing is kept, and with one, so the model's keep encodes the session's feed on every change: the
///   difference is the keep's share.
/// - One change at 300 cards with nothing new in the feed: a photo settling, a conversation's message.
/// - The minute's flip at 300 cards: every person's countdown changes at the same moment (talks start on the minute,
///   as a conference's do), the main thread's milliseconds over that second, less the rest.
///
/// What it found at 0.8's first build: 300 cards at rest took the main thread whole. Any update of the screen costs
/// about 15 to 30 ms against 300 cards (the feed is one column, not lazy, so every card is in every update), and while
/// any timeline was up (the state band was one 1 s timeline, each card's feedback line another) every frame of any
/// SwiftUI animation was such an update; the recording key's flash never stops. Now nothing on the screen at rest is
/// a timeline or a SwiftUI animation (the flash is Core Animation's), so at rest it costs nothing per card.
///
/// The numbers go to the test's output and to `/tmp/familiar-feed-cost/<epoch>.txt` on the machine running the
/// simulator (`ios/probe.py W13CostProbes` on Atlas). Asserts only that the feed at rest costs nothing per card (under
/// `restPerCardBudget` a card). A window with no scene runs no scroll visibility, so the feed's `seen` (and the read
/// marks and `rendered` it sends) is not in these numbers.
@MainActor
final class W13CostProbes: XCTestCase {
    private let size = CGSize(width: 402, height: 778)
    /// How long after a card's message the feed is surely moving: the 0.2 s move, then it is waited on until quiet.
    private let settleAfter = 0.3
    /// The main thread at rest, in ms per second: what is left of a change once it is drawn.
    private let quietBelow = 20.0
    /// What 300 cards at rest may add to the main thread's time, per card, in ms per second (6 ms a second in all; at
    /// 0.8's first build they added about 970).
    private let restPerCardBudget = 0.02
    private static let run = Int(Date().timeIntervalSince1970)
    private static let out = URL(fileURLWithPath: "/tmp/familiar-feed-cost")

    override func setUpWithError() throws {
        try super.setUpWithError()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        super.tearDown()
    }

    func testTheFeedAtRestAndAsCardsArrive() throws {
        let model = live()
        let window = host(model)
        defer { window.isHidden = true }
        // A source on the main loop for as long as this runs, so a wait waits rather than spinning.
        let source = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in }
        defer { source.invalidate() }
        // Talks three hours and more away: their countdowns change on the hour, never while this runs (the minute's
        // flip is measured on its own).
        let talks = Date().addingTimeInterval(3 * 3600 + 600)
        settle(1.5)
        let rest0 = rest(2)

        try load(model, to: 30, talks: talks)
        let load30 = quiet()
        let rest30 = rest(2)
        let at30 = try arrivals(model, window, 4, talks: talks, rest: rest30)

        try load(model, to: 300, talks: talks)
        let load300 = quiet()
        let rest300 = rest(2)
        let at300 = try arrivals(model, window, 6, talks: talks, rest: rest300)

        // The session's keep: the model writes the session's feed (encoded whole) on every change.
        model.sessionID = "w13-cost"
        try FileManager.default.createDirectory(at: LocalSession.sessionsRoot.appendingPathComponent("w13-cost"),
                                                withIntermediateDirectories: true)
        let kept300 = try arrivals(model, window, 6, talks: talks, rest: rest300)
        LocalSession.flushFeeds()

        // One change, nothing new in the feed: a photo settling (every person card reads its own in `photos`), and a
        // conversation's message (every card reads its own in `threads`). An observed dictionary changes whole.
        let person = try XCTUnwrap(model.cards.first { $0.person != nil }?.id)
        let settled = model.photos[person]
        let photo = change(rest: rest300) { model.photos[person] = settled }
        let thread = change(rest: rest300) { model.threads["w13-cost"] = ChatThread() }

        // A side waiting for its reason on the card in view: its line counts down each second.
        model.feedMovedAt = nil
        let newest = try XCTUnwrap(model.newest)
        model.give(.like, on: newest)
        XCTAssertEqual(model.sends[newest]?.state, .choosing)
        settle(0.5)
        let choosing300 = rest(2)

        // A listener request in flight: the thinking mark steps every 0.35 s.
        model.requests = [ListenerRequest(id: "w13-cost", startedAt: Date())]
        settle(0.5)
        let thinking300 = rest(2)
        model.requests = []

        let lines = [
            "at rest, main thread ms per second: 0 cards \(f(rest0)), 30 cards \(f(rest30)), 300 cards \(f(rest300)) "
                + "(1000: no time left)",
            "30 cards at once: \(load30.words); 270 more at once (as a new session draws the day): \(load300.words)",
            "per arrival at 30 cards (nothing kept): \(at30.words)",
            "per arrival at 300 cards (nothing kept): \(at300.words)",
            "per arrival at 300 cards (kept): \(kept300.words)",
            "the keep's share per arrival at 300 cards: received \(f(kept300.sync - at300.sync)) ms, to rest "
                + "\(f(kept300.total - at300.total)) ms",
            "one change at 300 cards, nothing new in the feed: a photo \(f(photo)) ms, a conversation \(f(thread)) ms",
            "at rest at 300 cards with one side waiting for its reason: \(f(choosing300)) ms per second",
            "at rest at 300 cards with that side and a request in flight: \(f(thinking300)) ms per second",
        ]
        say(lines)
        XCTAssertLessThan(rest300 - rest0, restPerCardBudget * 300,
                          "300 cards at rest cost \(f(rest300 - rest0)) ms a second on the main thread")
    }

    func testTheMinutesFlipAt300Cards() throws {
        let model = live()
        let window = host(model)
        defer { window.isHidden = true }
        let source = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in }
        defer { source.invalidate() }
        // Every person's talk starts an hour or an hour and a half after `flip` (12 s on), so every countdown changes
        // then (`in 1 h 1 min` to `in 1 h`, `in 1 h 31 min` to `in 1 h 30 min`) and at no other moment of this probe.
        let flip = Date().addingTimeInterval(12)
        try load(model, to: 300, talks: flip.addingTimeInterval(3600))
        _ = quiet(limit: 8)
        let before = rest(1.5)
        settle(max(0, flip.timeIntervalSinceNow - 1))
        XCTAssertGreaterThan(flip.timeIntervalSinceNow, 0.5, "the flip came before it was watched")
        let began = Date()
        let around = rest(2.5)
        let changed = (around - before) * Date().timeIntervalSince(began)
        say(["the minute's flip at 300 cards (100 countdowns): \(f(changed)) ms on the main thread over its second "
             + "(at rest \(f(before)) ms per second)"])
    }

    // MARK: (d3, Feed Speed) a full day: 400 cards

    /// (d3, Feed Speed) Atin after day two (Sat Dec 5, 10 h 45 min, 400 cards): "the UI on the vertical scroll was
    /// definitely laggy", and "polish the smoothness of the tapping into and exiting the card animation". The day's 400
    /// cards (`DayLoad`, made up, shaped like day two), the live screen not still, and:
    ///
    /// - **The fling:** the feed's scroll view moved one display frame at a time at a fling's speed (5,000 pt a second)
    ///   from the newest card down through the day, and back, as a long flick moves it. Each frame: the main thread's
    ///   milliseconds (its CPU clock from one display frame to the next), the frames over the display's budget (a hitch:
    ///   the next frame came more than 1.5 frames late), and the feed's and the cards' body evaluations and the cards'
    ///   frame reports per frame (`FeedCount`).
    /// - **A card's page:** a tap on the card in view until the page has grown (`FeedCount.settled`) and the main
    ///   thread is quiet; then CLOSE, until it has run back into the card. For each: the tap's own handling with the
    ///   first layout (what stands between the tap and the first frame of the zoom), the hitches while it moves, the
    ///   worst frame, and the time to settled.
    ///
    /// The simulator is not his phone: no ProMotion (its display runs at 60 Hz here), a Mac's cores and GPU, a scroll
    /// set by the probe rather than a finger's physics. The numbers compare one build with another on the same load.
    func testTheDaysFeedAt400Cards() throws {
        let model = live()
        let window = host(model)
        defer { window.isHidden = true }
        let source = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in }
        defer { source.invalidate() }
        let talks = Date().addingTimeInterval(3 * 3600 + 600)
        settle(1)
        let began = Date()
        try DayLoad.load(model, talks: talks)
        let load = quiet(limit: 30)
        let loadSeconds = Date().timeIntervalSince(began)
        let counts = (FeedCount.liveBodies, FeedCount.feedBodies, FeedCount.cardBodies, FeedCount.backdropFlips)
        let rest400 = rest(2)
        let restScroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
        say(["at rest: scroll offset \(f(Double(restScroll.contentOffset.y))) of "
             + "\(f(Double(restScroll.contentSize.height))), insets \(f(Double(restScroll.adjustedContentInset.top))), "
             + "height \(f(Double(restScroll.bounds.height))); surfaced is newest \(model.surfaced == model.newest)"])
        say(["at rest over 2 s: live screen bodies \(FeedCount.liveBodies - counts.0), feed bodies "
             + "\(FeedCount.feedBodies - counts.1), card bodies \(FeedCount.cardBodies - counts.2), backdrop changes "
             + "\(FeedCount.backdropFlips - counts.3) (\(FeedCount.backdropFlips) in all, showing "
             + "\(FeedCount.backdropShows))"])
        XCTAssertGreaterThan(model.feed.count, 390, "the day did not draw")
        XCTAssertEqual(model.surfaced, model.newest, "the day did not end on its newest card")
        let scroll = try XCTUnwrap(feedScroll(window), "no feed scroll view")
        let home = scroll.contentOffset.y

        // The fling: down through the day and back, twice.
        var fling = Frames()
        for _ in 0..<2 {
            fling += move(scroll, by: 40_000, speed: 5_000)
            fling += move(scroll, by: -40_000, speed: 5_000)
        }
        scroll.contentOffset.y = home
        _ = quiet(limit: 10)
        say([
            "400 cards (\(model.feed.count) in the feed): drawn in \(f(loadSeconds)) s, \(load.words); at rest "
                + "\(f(rest400)) ms per second",
            "fling at 5000 pt/s through the day and back, twice: \(fling.words)",
        ])

        // A card's page: open and close, three times as on his phone (no accessibility tree: CLOSE is called as its
        // key calls it), then twice with automation accessibility on, CLOSE reached as VoiceOver reaches it (the tree
        // costs time of its own).
        model.feedMovedAt = nil
        let key = try XCTUnwrap(model.surfaced)
        var open = Transition(), close = Transition()
        for _ in 0..<3 {
            open += transition(window) { model.tapCard(key) }
            XCTAssertEqual(model.page, key, "the page did not open")
            let closePage = try XCTUnwrap(FeedCount.closePage, "no CLOSE on the page")
            close += transition(window) { closePage() }
            XCTAssertNil(model.page, "the page did not close")
        }
        say(["open a card's page (x3): \(open.words)", "close it (x3): \(close.words)"])
        // *(d3, F2)* The page's steps leave the feed alone: at most one feed body to an open (the card read) and to a
        // close (was four and three, each with 400 rows).
        XCTAssertLessThanOrEqual(open.feed.max() ?? 0, 1, "opening a page drew the feed again: \(open.feed)")
        XCTAssertLessThanOrEqual(close.feed.max() ?? 0, 1, "closing a page drew the feed again: \(close.feed)")

        // *(d3, F2)* As on his phone, each card opened is opened for the first time (and read by it): three others.
        var fresh = Transition(), freshClose = Transition()
        for other in model.feed.dropFirst().prefix(3).map(\.key) {
            fresh += transition(window) { model.tapCard(other) }
            XCTAssertEqual(model.page, other, "the page did not open")
            let closePage = try XCTUnwrap(FeedCount.closePage, "no CLOSE on the page")
            freshClose += transition(window) { closePage() }
            XCTAssertNil(model.page, "the page did not close")
        }
        say(["open three other cards, each its first time: \(fresh.words)", "close each: \(freshClose.words)"])
        XCTAssertLessThanOrEqual(fresh.feed.max() ?? 0, 1, "opening a card drew the feed again: \(fresh.feed)")

        try Self.automation(true)
        defer { try? Self.automation(false) }
        settle(1)
        _ = quiet(limit: 10)
        var openTree = Transition(), closeTree = Transition()
        for _ in 0..<2 {
            openTree += transition(window) { model.tapCard(key) }
            XCTAssertEqual(model.page, key, "the page did not open")
            let closeKey = try XCTUnwrap(Self.element("full.close", in: window), "no CLOSE on the page")
            closeTree += transition(window) { _ = closeKey.accessibilityActivate() }
            XCTAssertNil(model.page, "the page did not close")
        }
        say(["with the accessibility tree: open (x2): \(openTree.words)", "close (x2): \(closeTree.words)"])
    }

    /// Automation accessibility on or off (W13MenuProbes' switch).
    private static func automation(_ on: Bool) throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(on ? 1 : 0)
    }

    /// The feed's vertical scroll view: the tallest in the window.
    private func feedScroll(_ window: UIWindow) -> UIScrollView? {
        func all(_ view: UIView) -> [UIScrollView] {
            ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(all)
        }
        return all(window).max { $0.contentSize.height < $1.contentSize.height }
    }

    /// The element with this identifier, as VoiceOver and XCTest reach it (W22LongCardProbes' walk).
    private static func element(_ id: String, in root: NSObject) -> NSObject? {
        var visited = Set<ObjectIdentifier>()
        func walk(_ node: NSObject) -> NSObject? {
            guard visited.insert(ObjectIdentifier(node)).inserted else { return nil }
            if node.responds(to: Selector(("accessibilityIdentifier"))),
               node.value(forKey: "accessibilityIdentifier") as? String == id { return node }
            var kids = (node.accessibilityElements as? [NSObject]) ?? []
            if kids.isEmpty {
                let count = node.accessibilityElementCount()
                if count > 0, count != NSNotFound {
                    kids = (0..<count).compactMap { node.accessibilityElement(at: $0) as? NSObject }
                }
            }
            if node.responds(to: Selector(("automationElements"))),
               let more = node.value(forKey: "automationElements") as? [NSObject] { kids += more }
            if let view = node as? UIView { kids += view.subviews }
            for kid in kids { if let found = walk(kid) { return found } }
            return nil
        }
        return walk(root)
    }

    /// Display frames as they came: when (Core Animation's clock), the frame's budget, the main thread's CPU ms then,
    /// and the counters.
    private struct Frames {
        struct Tick {
            var at: CFTimeInterval
            var budget: CFTimeInterval
            var cpu: Double
            var feed: Int
            var cards: Int
            var reports: Int
        }

        var runs: [[Tick]] = []

        static func += (lhs: inout Frames, rhs: Frames) { lhs.runs += rhs.runs }

        /// Each frame's interval and the main thread's ms over it, and the counters' growth.
        var intervals: [(wall: Double, cpu: Double, budget: Double, feed: Int, cards: Int, reports: Int)] {
            runs.flatMap { ticks in
                zip(ticks, ticks.dropFirst()).map { a, b in
                    ((b.at - a.at) * 1000, b.cpu - a.cpu, a.budget * 1000, b.feed - a.feed, b.cards - a.cards,
                     b.reports - a.reports)
                }
            }
        }

        var words: String {
            let all = intervals
            guard !all.isEmpty else { return "no frames" }
            let n = Double(all.count)
            let cpu = all.map(\.cpu).sorted()
            let hitches = all.filter { $0.wall > $0.budget * 1.5 }
            let late = hitches.map { $0.wall - $0.budget }.reduce(0, +)
            return "\(all.count) frames at \(f(all[0].budget)) ms; main thread per frame mean \(f(cpu.reduce(0, +) / n)) "
                + "p50 \(f(pct(cpu, 0.5))) p95 \(f(pct(cpu, 0.95))) max \(f(cpu.last ?? 0)) ms; over budget "
                + "\(cpu.filter { $0 > all[0].budget }.count); hitches \(hitches.count) (\(f(late)) ms late in all, "
                + "worst frame \(f(all.map(\.wall).max() ?? 0)) ms); per frame: feed bodies "
                + "\(f(Double(all.map(\.feed).reduce(0, +)) / n)), card bodies \(f(Double(all.map(\.cards).reduce(0, +)) / n)), "
                + "card frame reports \(f(Double(all.map(\.reports).reduce(0, +)) / n))"
        }
    }

    /// Drives display frames: each calls `step` (false ends the run) and notes the frame.
    @MainActor
    private final class Driver: NSObject {
        var step: @MainActor (CADisplayLink) -> Bool = { _ in true }
        var ticks: [Frames.Tick] = []
        var done = false
        private var link: CADisplayLink?

        func start() {
            let link = CADisplayLink(target: self, selector: #selector(tick))
            link.preferredFrameRateRange = CAFrameRateRange(minimum: 60, maximum: 120, preferred: 120)
            link.add(to: .main, forMode: .common)
            self.link = link
        }

        func stop() {
            link?.invalidate()
            link = nil
            done = true
        }

        @objc private func tick(_ link: CADisplayLink) {
            ticks.append(Frames.Tick(at: link.timestamp, budget: link.targetTimestamp - link.timestamp,
                                     cpu: Double(clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID)) / 1_000_000,
                                     feed: FeedCount.feedBodies, cards: FeedCount.cardBodies,
                                     reports: FeedCount.cardFrames))
            if !step(link) { stop() }
        }
    }

    /// Moves `scroll` by `distance` at `speed` pt a second, one display frame at a time.
    private func move(_ scroll: UIScrollView, by distance: CGFloat, speed: CGFloat) -> Frames {
        let driver = Driver()
        let from = scroll.contentOffset.y
        let top = -scroll.adjustedContentInset.top
        let bottom = scroll.contentSize.height - scroll.bounds.height + scroll.adjustedContentInset.bottom
        let to = min(max(from + distance, top), bottom)
        let duration = Double(abs(to - from) / speed)
        var began: CFTimeInterval?
        driver.step = { link in
            let start = began ?? link.timestamp
            began = start
            let done = duration <= 0 ? 1 : min(1, (link.timestamp - start) / duration)
            scroll.contentOffset.y = from + (to - from) * done
            return done < 1
        }
        driver.start()
        while !driver.done { settle(0.05) }
        settle(0.1)
        return Frames(runs: [driver.ticks])
    }

    private struct Transition {
        /// The tap's handling with the first layout, the time to settled (s), and the frames from the tap until quiet.
        var sync: [Double] = []
        /// Of `sync`, the tap's own handling (the model) and the first layout after it (the views).
        var tap: [Double] = []
        var layout: [Double] = []
        var settled: [Double] = []
        var frames = Frames()
        /// *(d3, F2)* The feed's bodies from the tap until quiet.
        var feed: [Int] = []

        static func += (lhs: inout Transition, rhs: Transition) {
            lhs.sync += rhs.sync
            lhs.tap += rhs.tap
            lhs.layout += rhs.layout
            lhs.settled += rhs.settled
            lhs.frames += rhs.frames
            lhs.feed += rhs.feed
        }

        /// *(d3, F2)* Each transition's late frames (over 1.5 frames), their wall ms in order: the first is the tap's.
        var late: String {
            frames.runs.map { ticks in
                let slow = zip(ticks, ticks.dropFirst())
                    .map { a, b in ((b.at - a.at) * 1000, a.budget * 1000) }
                    .filter { $0.0 > $0.1 * 1.5 }
                    .map { String(Int($0.0.rounded())) }
                return "[" + slow.joined(separator: " ") + "]"
            }.joined(separator: " ")
        }

        var words: String {
            "tap to first layout \(sync.map(f).joined(separator: ", ")) ms (the tap \(tap.map(f).joined(separator: ", ")), "
                + "the layout \(layout.map(f).joined(separator: ", "))); to settled "
                + "\(settled.map { f($0 * 1000) }.joined(separator: ", ")) ms; late frames \(late); feed bodies "
                + "\(feed.map(String.init).joined(separator: ", ")); \(frames.words)"
        }
    }

    /// `body` (a tap) and what follows: until the page settled and the main thread is quiet.
    private func transition(_ window: UIWindow, _ body: () -> Void) -> Transition {
        let driver = Driver()
        driver.start()
        settle(0.1)
        let before = FeedCount.settled
        let feed = FeedCount.feedBodies
        let tapped = CACurrentMediaTime()
        let start = cpu()
        body()
        let tap = cpu() - start
        window.rootViewController?.view.layoutIfNeeded()
        let sync = cpu() - start
        let end = Date().addingTimeInterval(3)
        while FeedCount.settled == before, Date() < end { settle(0.02) }
        let settled = FeedCount.settled == before ? -1 : FeedCount.settled - tapped
        _ = quiet(limit: 5)
        driver.stop()
        return Transition(sync: [sync], tap: [tap], layout: [sync - tap], settled: [settled],
                          frames: Frames(runs: [driver.ticks]), feed: [FeedCount.feedBodies - feed])
    }

    // MARK: the screen

    private func live() -> AppModel {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        config.sendPause = 60     // a side alone waits for its reason for as long as this runs
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = Date().addingTimeInterval(-600)
        model.sessionBegan = model.startedAt
        return model
    }

    /// The app's root as FamiliarApp.swift draws it (that file is not in the probes), not still.
    private func host(_ model: AppModel) -> UIWindow {
        let root = ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .preferredColorScheme(.dark)
        let controller = UIHostingController(rootView: root)
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        return window
    }

    // MARK: cards

    private func receive(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    /// Card `n`: every third a person whose talk starts at `talks` (or half an hour later), the others words.
    private func message(_ n: Int, talks: Date) -> [String: Any] {
        var msg: [String: Any] = ["type": "card", "id": "c\(n)", "emitted_at": Clock.stamp()]
        guard n % 3 == 0 else {
            msg["kind"] = n % 2 == 0 ? "fact" : "comment"
            msg["text"] = "Card \(n): the tide tables were wrong all summer, and nobody checked them against the gauge "
                + "until Marta found the error in August."
            return msg
        }
        let start = talks.addingTimeInterval(Double(n % 2) * 1800)
        msg["kind"] = "person"
        msg["text"] = "Person \(n)"
        msg["heard"] = "introduced"
        msg["person"] = ["slug": "p\(n)", "name": "Person Number \(n)",
                         "one_line": "Runs the tide gauge at the harbour and writes about sea level for the board.",
                         "openers": ["What did the gauge show in August?", "Who reads the tables before they print?"],
                         "talks": [["starts_at": Clock.stamp(start), "ends_at": Clock.stamp(start.addingTimeInterval(1800)),
                                    "stage": "Stage 2", "title": "Tides, tables and the gauge \(n)"]]]
        return msg
    }

    private func load(_ model: AppModel, to count: Int, talks: Date) throws {
        while model.cards.count < count {
            try receive(model, message(model.cards.count + 1, talks: talks))
        }
    }

    private struct Arrivals {
        /// Means, in ms of the main thread: the message's handling; that and the first layout with the card; and all of
        /// it until the feed is at rest, less the rest's share. The worst of the last.
        var sync = 0.0
        var pass = 0.0
        var total = 0.0
        var worst = 0.0

        var words: String {
            "\(f(total)) ms to rest (worst \(f(worst))); of it received \(f(sync)) ms, with the first layout \(f(pass)) ms"
        }
    }

    /// `count` cards arriving one at a time at the newest end, each timed until the main thread is quiet again (the
    /// feed at rest with it in view); `rest` is the main thread's ms per second meanwhile without them.
    private func arrivals(_ model: AppModel, _ window: UIWindow, _ count: Int, talks: Date,
                          rest: Double) throws -> Arrivals {
        var out = Arrivals()
        for _ in 0..<count {
            let data = try JSONSerialization.data(withJSONObject: message(model.cards.count + 1, talks: talks))
            let start = cpu(), began = Date()
            model.received(data)
            let sync = cpu() - start
            window.rootViewController?.view.layoutIfNeeded()
            let pass = cpu() - start
            settle(settleAfter)
            _ = quiet(limit: 10)
            let total = cpu() - start - rest * Date().timeIntervalSince(began)
            out.sync += sync / Double(count)
            out.pass += pass / Double(count)
            out.total += total / Double(count)
            out.worst = max(out.worst, total)
        }
        return out
    }

    // MARK: time

    /// The main thread's own CPU time, in ms.
    private func cpu() -> Double {
        Double(clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID)) / 1_000_000
    }

    /// The main thread's ms for `body`'s change to the model and the screen's answer to it, less the rest's share.
    private func change(rest: Double, _ body: () -> Void) -> Double {
        let start = cpu(), began = Date()
        body()
        settle(0.3)
        _ = quiet(limit: 10)
        return cpu() - start - rest * Date().timeIntervalSince(began)
    }

    private struct Quiet {
        var ms: Double
        var seconds: Double

        var words: String { "\(f(ms)) ms of the main thread, quiet after \(f(seconds)) s" }
    }

    /// Waits until the main thread is quiet (under `quietBelow` ms a second over 0.4 s), at most `limit` s: the main
    /// thread's ms spent meanwhile, and the seconds it took.
    private func quiet(limit: Double = 30) -> Quiet {
        let start = cpu(), began = Date()
        while Date().timeIntervalSince(began) < limit, rest(0.4) >= quietBelow {}
        return Quiet(ms: cpu() - start, seconds: Date().timeIntervalSince(began))
    }

    /// The main thread's ms per second of the clock over `seconds` with nothing arriving (a main thread with no time
    /// left keeps the wait from ending on time, so the clock is read, not assumed).
    private func rest(_ seconds: Double) -> Double {
        let start = cpu(), began = Date()
        settle(seconds)
        return (cpu() - start) / Date().timeIntervalSince(began)
    }

    private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }

    private func say(_ lines: [String]) {
        let text = lines.map { "W13 COST \(name): \($0)" }.joined(separator: "\n") + "\n"
        print(text, terminator: "")
        try? FileManager.default.createDirectory(at: Self.out, withIntermediateDirectories: true)
        let file = Self.out.appendingPathComponent("\(Self.run).txt")
        if let handle = try? FileHandle(forWritingTo: file) {
            _ = try? handle.seekToEnd()
            try? handle.write(contentsOf: Data(text.utf8))
            try? handle.close()
        } else {
            try? Data(text.utf8).write(to: file)
        }
    }
}

private func f(_ value: Double) -> String { String(format: "%.2f", value) }

/// The `p` quantile of sorted values (0 for none).
private func pct(_ sorted: [Double], _ p: Double) -> Double {
    sorted.isEmpty ? 0 : sorted[min(sorted.count - 1, Int(Double(sorted.count - 1) * p))]
}
