import SwiftUI
import UIKit
import XCTest

/// *(D2, Sat Dec 5)* Longer cards on the phone (the day-2 tickets, D2): a card may now carry up to 300 words.
/// - In the feed a card stops at 8 lines (his own words at 6): one that runs past is exactly as high as one whose words
///   fill 8 lines, with READ ALL · <n> WORDS over the end of its last line, which opens its page; a card of a glance's
///   length is drawn exactly as before (the same text at the same size, the same height).
/// - On a card's page the words scroll (a long card's at 21 pt), the rating keys are pinned under them over the box,
///   and no keyboard comes up by itself; CHAT's empty page still opens with the keyboard up.
/// - A card the agent would have said aloud (`would_say`) says TO SAY in its head and on its page.
/// - With `status.speaker` false the Mixer has no Spoken lines; a server that does not say keeps it.
/// Every text here is made up. Pictures go to `/tmp/familiar-shots/w22-long-*.png` on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22LongCardProbes`.
@MainActor
final class W22LongCardProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-long")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    // MARK: made-up texts

    /// Twenty words.
    static let short = "The harbour office opens at noon, and the ferry to the north pier leaves twenty minutes after the first bell."

    /// Eight short lines, each on its own: exactly eight lines, never past them.
    static let eightLines = (1...8).map { "Line \($0) of the tide table" }.joined(separator: "\n")

    /// `count` words of a made-up answer about a made-up town's lighthouse.
    static func words(_ count: Int) -> String {
        let pool = """
        The lighthouse keeper on Wren Ito's island logs every ship by hand, and the logbook now runs to forty volumes \
        that the town library keeps in a dry room under the stairs. Dana Reyes, who restored the lamp in the spring, \
        says the old clockwork still turns the lens each night, though a small motor now winds it at dusk.
        """.split(separator: " ").map(String.init)
        return (0..<count).map { pool[$0 % pool.count] }.joined(separator: " ")
    }

    // MARK: the feed

    /// A 250-word card in the feed has the same fixed height as an 8-line card and shows READ ALL · 250 WORDS over the
    /// end of its last line; an 8-line card shows all of itself and no key; a 9-line card is clamped too, at the same
    /// height. Nothing moves when the key comes: the card's height after the measure is its height before.
    func testALongCardIsAnEightLineCardsHeightWithReadAll() throws {
        try W18.enableAccessibility()
        let m = model()
        card(m, "c250", Self.words(250))
        card(m, "c8", Self.eightLines)
        card(m, "c9", Self.eightLines + "\nLine 9 of the tide table")

        let long = try feedCard(m, "c250")
        defer { long.window.isHidden = true }
        let eight = try feedCard(m, "c8")
        defer { eight.window.isHidden = true }
        let nine = try feedCard(m, "c9")
        defer { nine.window.isHidden = true }

        XCTAssertEqual(value("card.c250.text", long.window), "clamped", "the 250-word card is not clamped")
        XCTAssertEqual(value("card.c8.text", eight.window), "whole", "the 8-line card was clamped")
        XCTAssertEqual(value("card.c9.text", nine.window), "clamped", "the 9-line card is not clamped")
        XCTAssertNil(W18.element("card.c8.read_all", in: eight.window), "the 8-line card shows READ ALL")

        let key = try XCTUnwrap(W18.element("card.c250.read_all", in: long.window), "no READ ALL on the 250-word card")
        XCTAssertEqual(key.accessibilityLabel, "Read all · 250 words")
        XCTAssertNotNil(W18.element("card.c9.read_all", in: nine.window), "no READ ALL on the 9-line card")

        // One fixed height: the long card is the 8-line card's height, and so is the 9-line one.
        let longText = frame("card.c250.text", long.window), eightText = frame("card.c8.text", eight.window)
        XCTAssertEqual(longText.height, eightText.height, accuracy: 0.5, "the long card's words are not 8 lines high")
        XCTAssertEqual(frame("card.c250", long.window).height, frame("card.c8", eight.window).height, accuracy: 0.5,
                       "the 250-word card is not the 8-line card's height")
        XCTAssertEqual(frame("card.c9", nine.window).height, frame("card.c8", eight.window).height, accuracy: 0.5,
                       "the 9-line card is not the 8-line card's height")
        XCTAssertEqual(long.before, frame("card.c250", long.window).height, accuracy: 0.5,
                       "the long card changed height when READ ALL came")

        // The key in the last line's band, at its right end, inside the words' frame (its element is its touch: 11 pt
        // more each side than the key drawn).
        let band = longText.height / 8
        let k = key.accessibilityFrame.insetBy(dx: 11, dy: 11)
        XCTAssertLessThanOrEqual(k.maxX, longText.maxX + 0.5, "READ ALL runs past the words")
        XCTAssertGreaterThanOrEqual(k.minY, longText.maxY - band - 0.5, "READ ALL is not in the last line")
        XCTAssertLessThanOrEqual(k.maxY, longText.maxY + 0.5, "READ ALL hangs under the words")
        XCTAssertLessThan(k.width, longText.width / 1.5, "READ ALL covers most of the last line")
    }

    /// A 20-word card is drawn exactly as before: its words at 24 pt in the height the old text drew (the same font,
    /// `lineLimit(11)`), whole, and no READ ALL; his own short words at 19 pt likewise.
    func testAShortCardIsDrawnAsBefore() throws {
        try W18.enableAccessibility()
        let m = model()
        card(m, "c20", Self.short)
        XCTAssertEqual(CardText.words(Self.short), 20)
        let short = try feedCard(m, "c20")
        defer { short.window.isHidden = true }
        XCTAssertEqual(value("card.c20.text", short.window), "whole")
        XCTAssertNil(W18.element("card.c20.read_all", in: short.window), "a 20-word card shows READ ALL")
        let drawn = frame("card.c20.text", short.window)

        // Today's text, as 0.9 draws it, at the same width.
        let before = W18.host(
            Text(Self.short)
                .font(Theme.sans(24, .medium))
                .lineLimit(11)
                .truncationMode(.tail)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("before")
                .frame(width: drawn.width)
        )
        defer { before.isHidden = true }
        W18.settle(0.3)
        let old = frame("before", before)
        XCTAssertEqual(drawn.height, old.height, accuracy: 0.5, "a 20-word card's words are not drawn as before")
        XCTAssertEqual(drawn.width, old.width, accuracy: 0.5)
    }

    /// READ ALL opens the card's page, as a tap on the card does; inside the guard after the feed moved, it does
    /// nothing, as the card's tap does.
    func testReadAllOpensTheCardsPage() throws {
        try W18.enableAccessibility()
        let m = model()
        card(m, "c250", Self.words(250))
        let long = try feedCard(m, "c250")
        defer { long.window.isHidden = true }
        let key = try XCTUnwrap(W18.element("card.c250.read_all", in: long.window))

        m.feedMovedAt = Date()
        XCTAssertTrue(key.accessibilityActivate())
        XCTAssertNil(m.page, "READ ALL opened the page inside the feed's guard")
        m.feedMovedAt = nil
        XCTAssertTrue(key.accessibilityActivate())
        XCTAssertEqual(m.page, "c250", "READ ALL did not open the card's page")
    }

    // MARK: the page

    /// A long card's page: its words at 21 pt scroll, past the foot; the rating keys are pinned over the box and stay
    /// where they are when the words are scrolled to their end; no keyboard comes up by itself. A short card's page:
    /// 28 pt as before, its rating keys at the foot too, no keyboard.
    func testALongCardsPageScrollsUnderPinnedRatingKeysAndNoKeyboard() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        card(m, "c250", Self.words(250))
        card(m, "c20", Self.short)

        // The words' size, on the card's body alone (a hostless bundle walks no scroll view's content).
        for (id, size) in [("c250", "21"), ("c20", "28")] {
            let entry = try XCTUnwrap(m.feed.first { $0.card.id == id })
            let body = W18.host(CardBody(card: entry.card, model: m, key: entry.key))
            W18.settle(0.3)
            XCTAssertEqual(value("full.text", body), size, "\(id)'s words are not at \(size) pt on its page")
            body.isHidden = true
        }

        let window = W18.host(CardPage(key: "c250", model: m, close: {}))
        defer { window.isHidden = true }
        W18.settle(0.8)
        XCTAssertFalse(typing(in: window), "the long card's page put the keyboard up by itself")
        let like = frame("feedback.c250.like", window)
        let send = frame("chat.send", window)
        XCTAssertFalse(like.isNull, "no rating keys on the page")
        XCTAssertFalse(send.isNull, "no box on the page")
        XCTAssertNotNil(find("full.rating", in: window), "the rating keys are not in the page's foot")
        XCTAssertLessThanOrEqual(like.maxY, send.minY, "the rating keys are not over the box")
        XCTAssertLessThanOrEqual(send.maxY, window.bounds.height, "the box is off the screen")

        // The words scroll above the foot, and scrolled to their end the rating keys have not moved.
        let scroll = try XCTUnwrap(scrollView(in: window), "no scroll view on the page")
        XCTAssertGreaterThan(scroll.contentSize.height, scroll.bounds.height, "the long card's page does not scroll")
        XCTAssertLessThanOrEqual(scroll.convert(scroll.bounds, to: window).maxY, like.minY + 0.5,
                                 "the words scroll under the rating keys")
        scroll.setContentOffset(CGPoint(x: 0, y: scroll.contentSize.height - scroll.bounds.height), animated: false)
        W18.settle(0.3)
        let after = frame("feedback.c250.like", window)
        XCTAssertEqual(after.minY, like.minY, accuracy: 0.5, "the rating keys moved with the words")
        try Self.render(window, "w22-long-page-end")
        window.isHidden = true

        let shortPage = W18.host(CardPage(key: "c20", model: m, close: {}))
        defer { shortPage.isHidden = true }
        W18.settle(0.8)
        XCTAssertFalse(typing(in: shortPage), "the short card's page put the keyboard up by itself")
        let shortLike = frame("feedback.c20.like", shortPage)
        XCTAssertLessThanOrEqual(shortLike.maxY, frame("chat.send", shortPage).minY, "the rating keys are not at the foot")
        XCTAssertEqual(shortLike.minY, like.minY, accuracy: 0.5, "the rating keys are not in one place on every page")
    }

    /// The control: CHAT's empty page (no card) is opened to type, and still has the keyboard up at once.
    func testCHATsEmptyPageStillRaisesTheKeyboard() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        let window = W18.host(CardPage(key: nil, model: m, close: {}))
        defer { window.isHidden = true }
        XCTAssertTrue(W18.wait(2) { self.typing(in: window) }, "CHAT's empty page opened with the keyboard down")
        XCTAssertNil(find("full.rating", in: window), "CHAT's empty page shows rating keys")
    }

    // MARK: TO SAY

    /// A card with `would_say` says TO SAY in its head and over its words on its page; a card without it says neither.
    func testAWouldSayCardSaysToSay() throws {
        try W18.enableAccessibility()
        let m = model()
        card(m, "s1", "Ask her which harbour she sailed from.", extra: ["would_say": true, "kind": "answer"])
        card(m, "c1", Self.short)
        XCTAssertTrue(try XCTUnwrap(m.cards.first { $0.id == "s1" }).wouldSay, "would_say was not read")

        let said = try feedCard(m, "s1")
        defer { said.window.isHidden = true }
        XCTAssertEqual(find("card.s1.to_say", in: said.window)?.accessibilityLabel, "To say", "no TO SAY in the head")
        let plain = try feedCard(m, "c1")
        defer { plain.window.isHidden = true }
        XCTAssertNil(find("card.c1.to_say", in: plain.window), "TO SAY on a card without would_say")

        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "s1" })
        let page = W18.host(CardBody(card: entry.card, model: m, key: entry.key))
        defer { page.isHidden = true }
        W18.settle(0.3)
        XCTAssertNotNil(find("full.to_say", in: page), "no TO SAY on the page")
        let other = try XCTUnwrap(m.feed.first { $0.card.id == "c1" })
        let otherPage = W18.host(CardBody(card: other.card, model: m, key: other.key))
        defer { otherPage.isHidden = true }
        W18.settle(0.3)
        XCTAssertNil(find("full.to_say", in: otherPage), "TO SAY on the page of a card without would_say")
    }

    // MARK: the Mixer

    /// `status.speaker` false: the Mixer has no Spoken lines. A status that does not say (an older server) keeps it,
    /// and so does the time before any status.
    func testTheMixerHidesSpokenLinesWithNoSpeaker() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        XCTAssertNil(m.speakerOnServer)
        var window = W18.host(MixerView(model: m))
        W18.settle(0.4)
        XCTAssertNotNil(find("mixer.spoken.ask", in: window), "the control failed: no Spoken lines before a status")
        window.isHidden = true

        receive(m, ["type": "status", "mode": "casual", "speaker": false])
        XCTAssertEqual(m.speakerOnServer, false)
        window = W18.host(MixerView(model: m))
        W18.settle(0.4)
        XCTAssertNil(find("mixer.spoken.ask", in: window), "Spoken lines with the server's speaker off")
        XCTAssertNil(find("mixer.spoken.cost", in: window), "Spoken lines' cost with the server's speaker off")
        XCTAssertNotNil(find("mixer.gate.on", in: window), "the rest of the Mixer is gone")
        window.isHidden = true

        receive(m, ["type": "status", "mode": "casual"])
        XCTAssertNil(m.speakerOnServer, "a status that does not say kept the last one's")
        window = W18.host(MixerView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.4)
        XCTAssertNotNil(find("mixer.spoken.ask", in: window), "no Spoken lines from a server that does not say")
    }

    // MARK: pictures

    /// The live screen with a 250-word card in view, then a 20-word one, then the long card's page, for the eye.
    func testPictures() throws {
        let m = W18.started(room)
        card(m, "c20", Self.short)
        card(m, "c250", Self.words(250))
        m.feedMovedAt = nil
        try W18.shoot("w22-long-feed", m)
        m.feedRested("c20")
        try W18.shoot("w22-long-feed-short", m)
        m.openPage("c250")
        try W18.shoot("w22-long-page", m)
        m.closePage()
        card(m, "s1", "Ask her which harbour she sailed from, and whether the north light still turns by clockwork.",
             extra: ["would_say": true, "kind": "answer"])
        m.jumpToLatest()
        m.feedMovedAt = nil
        try W18.shoot("w22-long-to-say", m)
    }

    // MARK: helpers

    private func model() -> AppModel {
        let m = AppModel(config: W18.config(room))
        m.link = .live
        return m
    }

    private func receive(_ m: AppModel, _ msg: [String: Any]) {
        m.received(try! JSONSerialization.data(withJSONObject: msg))
    }

    private func card(_ m: AppModel, _ id: String, _ text: String, extra: [String: Any] = [:]) {
        var msg: [String: Any] = ["type": "card", "id": id, "kind": "comment", "text": text,
                                  "emitted_at": Clock.stamp()]
        msg.merge(extra) { _, new in new }
        receive(m, msg)
        m.feedMovedAt = nil
    }

    /// A card as the feed draws it, in the column's width (12 pt each side), hosted alone (a hostless bundle hands a
    /// scroll view's content to no accessibility walk); `before`: its height at its first layout, before the measure.
    private func feedCard(_ m: AppModel, _ id: String) throws -> (window: UIWindow, before: CGFloat) {
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == id }, "no feed card \(id)")
        let window = W18.host(VStack(spacing: 0) {
            FeedCard(entry: entry, model: m).padding(.horizontal, 12)
            Spacer(minLength: 0)
        })
        let first = frame("card.\(id)", window).height
        W18.settle(0.4)
        return (window, first)
    }

    private func frame(_ id: String, _ root: NSObject) -> CGRect {
        find(id, in: root)?.accessibilityFrame ?? .null
    }

    private func value(_ id: String, _ root: NSObject) -> String? {
        find(id, in: root)?.accessibilityValue
    }

    /// The element with this identifier, as VoiceOver and XCTest reach it (ScheduleProbes' walk): accessibility
    /// elements, a scroll view's automation elements, and subviews.
    private func find(_ id: String, in root: NSObject) -> NSObject? {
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

    /// Something in the window holds the keyboard's focus.
    private func typing(in window: UIWindow) -> Bool {
        func holds(_ view: UIView) -> Bool { view.isFirstResponder || view.subviews.contains(where: holds) }
        return holds(window)
    }

    /// The page's scroll view: the tallest one in the window (the box's field may be one too).
    private func scrollView(in root: UIView) -> UIScrollView? {
        var found: [UIScrollView] = []
        func walk(_ view: UIView) {
            if let scroll = view as? UIScrollView { found.append(scroll) }
            view.subviews.forEach(walk)
        }
        walk(root)
        return found.max { $0.bounds.height < $1.bounds.height }
    }

    /// The window as drawn, at 3x, to `/tmp/familiar-shots/<name>.png`.
    private static func render(_ window: UIWindow, _ name: String) throws {
        window.rootViewController?.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            window.rootViewController?.view.layer.render(in: context.cgContext)
        }
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
    }
}
