import SwiftUI
import UIKit
import XCTest

/// (w13) The Menu as a sheet over the whole screen (Atin, Dec 3, 8:35 AM: "The menu should be full screen ... it
/// should slide down quickly and elegantly"; spec 731fcb0, "The Menu"), on the app's model alone: under the sheet the
/// live screen is as under a card's page.
@MainActor
final class W13MenuProbes: XCTestCase {
    private func model() -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.link = .live
        return model
    }

    private func card(_ model: AppModel, _ id: String) throws {
        model.received(try JSONSerialization.data(withJSONObject: [
            "type": "card", "id": id, "kind": "fact", "text": "The first cut is at noon.", "emitted_at": Clock.stamp()]))
    }

    /// A card that arrives while the Menu, the Transcript or Tech is open does not move the feed: it is counted by
    /// LATEST, and once the sheet closes the card he left is still in view.
    func testACardThatArrivesUnderTheSheetDoesNotMoveTheFeed() throws {
        let m = model()
        try card(m, "c1")
        XCTAssertEqual(m.surfaced, "c1", "the control failed: at the newest end a card comes into view")
        m.feedMovedAt = nil
        for drawer in [AppModel.Drawer.menu, .transcript, .tech] {
            m.drawer = drawer
            let before = m.missed
            try card(m, "c-\(drawer)")
            XCTAssertEqual(m.surfaced, "c1", "a card under the \(drawer) moved the feed")
            XCTAssertEqual(m.missed, before + 1, "a card under the \(drawer) was not counted by LATEST")
            XCTAssertNil(m.feedMovedAt, "a card under the \(drawer) set the feed's guard")
        }
        m.drawer = nil
        XCTAssertEqual(m.surfaced, "c1")
        XCTAssertEqual(m.missed, 3)
        m.jumpToLatest()
        XCTAssertEqual(m.surfaced, "c-tech")
    }

    /// On the listening page there is no place for LATEST: a card that came under the sheet comes into view when it
    /// closes, and nothing moves while it is open.
    func testClosedOnTheListeningPageTheNewestComesIntoView() throws {
        let m = model()
        m.drawer = .menu
        try card(m, "c1")
        XCTAssertNil(m.surfaced, "a card under the Menu moved the feed off the listening page")
        XCTAssertEqual(m.missed, 1)
        m.drawer = .transcript
        XCTAssertNil(m.surfaced, "the Transcript in the Menu's place moved the feed")
        m.closeMenu()
        XCTAssertNil(m.drawer)
        XCTAssertEqual(m.surfaced, "c1", "closed on the listening page, the card that came is not in view")
        XCTAssertEqual(m.missed, 0)
        // Closed on a card, the card he left stays in view and LATEST counts what came.
        try card(m, "c2")
        m.feedRested("c1")
        m.drawer = .menu
        try card(m, "c3")
        m.closeMenu()
        XCTAssertEqual(m.surfaced, "c1")
        XCTAssertEqual(m.missed, 1)
    }

    /// The sheet's motion (spec 731fcb0): a spring of 0.25 s down, 0.2 s up, a 0.15 s fade under Reduce Motion, at once
    /// under FAMILIAR_STILL; let go, a drag up closes it past 80 pt or with a flick, and settles back otherwise.
    func testTheSheetMovesAsTheSpecSays() {
        XCTAssertEqual(SheetMotion.kind(still: false, reduceMotion: false), .slide)
        XCTAssertEqual(SheetMotion.kind(still: false, reduceMotion: true), .fade)
        XCTAssertEqual(SheetMotion.kind(still: true, reduceMotion: false), .atOnce)
        XCTAssertEqual(SheetMotion.kind(still: true, reduceMotion: true), .atOnce)
        XCTAssertEqual(SheetMotion.opening, 0.25)
        XCTAssertEqual(SheetMotion.closing, 0.2)
        XCTAssertEqual(SheetMotion.fading, 0.15)
        XCTAssertEqual(SheetMotion.closeGuard, 0.3)
        XCTAssertTrue(SheetMotion.closes(drag: -81, predicted: -81), "past 80 pt, let go slowly")
        XCTAssertFalse(SheetMotion.closes(drag: -79, predicted: -85), "short of 80 pt, let go slowly")
        XCTAssertTrue(SheetMotion.closes(drag: -30, predicted: -300), "a flick up")
        XCTAssertFalse(SheetMotion.closes(drag: -70, predicted: -20), "moving back down at the release")
        XCTAssertFalse(SheetMotion.closes(drag: 40, predicted: 300), "a drag down")
        XCTAssertFalse(SheetMotion.closes(drag: 0, predicted: 0), "a touch that never moved")
    }

    // MARK: End on the phone's own paths

    /// END SESSION takes taps only once the sheet is at rest, and on the phone the sheet comes to rest through its
    /// animation's completion: the slide's spring, or the fade under Reduce Motion. Every check and the other probes
    /// run still, where it is at rest at once; here the live screen is hosted as the phone draws it, not still. The sheet
    /// opens by the slide (by the fade under Reduce Motion: `SheetMotion.lastOpening`) and comes to rest (CHAT out of
    /// the tree) through that animation's completion and nothing earlier (`SheetMotion.lastRest`, which the completion
    /// leaves alone when the sheet is already at rest); one activation of END SESSION then ends the session (Merge
    /// Captain's review, Dec 3, B2; `lastOpening` and `lastRest` in place of a timed look since its reviews for 0.8 (5)).
    func testEndWorksFromTheMenuAfterTheSlideAndAfterTheFade() throws {
        try Self.enableAccessibility()
        for reduceMotion in [false, true] {
            let path = reduceMotion ? "the fade (Reduce Motion)" : "the slide"
            let m = liveModel()
            let window = Self.host(m, reduceMotion: reduceMotion)
            settle(0.3)
            XCTAssertNotNil(Self.element("chat.open", in: window), "the control failed: no CHAT on the live screen")
            SheetMotion.lastOpening = nil
            SheetMotion.lastRest = nil
            m.drawer = .menu
            // It opened by this path (not at once, as under FAMILIAR_STILL), and came to rest through the animation's
            // completion, not before it.
            let kind: SheetMotion = reduceMotion ? .fade : .slide
            XCTAssertTrue(wait(1) { SheetMotion.lastOpening != nil }, "\(path): the sheet never opened")
            XCTAssertEqual(SheetMotion.lastOpening, kind, "\(path): the sheet opened by another motion")
            XCTAssertTrue(wait(1) { Self.element("chat.open", in: window) == nil },
                          "\(path): the sheet never came to rest at the end of its \(kind)")
            XCTAssertTrue(wait(1) { SheetMotion.lastRest != nil },
                          "\(path): the sheet was at rest before its \(kind) ended (no completion noted it)")
            XCTAssertEqual(SheetMotion.lastRest, .completion, "\(path): the sheet came to rest with no motion")
            let end = try XCTUnwrap(Self.element("session.end", in: window), "\(path): no END SESSION")
            XCTAssertTrue(end.accessibilityActivate(), "\(path): END SESSION did not activate")
            XCTAssertTrue(wait(2) { m.screen == .start },
                          "\(path): END SESSION 0.6 s after the Menu opened ended nothing")
            window.isHidden = true
        }
    }

    /// The menu key takes ✕ CLOSE's place as the sheet goes, so the second tap of a double tap on ✕ CLOSE lands on it:
    /// it takes no tap for 0.3 s after ✕ CLOSE, and opens the Menu after that (the control: the key is reached and
    /// works). On the phone the second tap comes 0.1 to 0.25 s after the first, once the sheet is gone from under it;
    /// XCUITest's double tap sends both before the screen is drawn again, so W13 Feed cannot show this (triage S1).
    /// ✕ CLOSE itself is pressed: the sheet notes the close, for the start screen's sheet too (the Merge Captain's
    /// review of 0.8 (5), finding 2).
    func testTheMenuKeyTakesNoTapJustAfterAClose() throws {
        try Self.enableAccessibility()
        let m = liveModel()
        let window = Self.host(m, reduceMotion: false)
        m.drawer = .menu
        settle(0.6)
        XCTAssertNil(Self.element("menu.open", in: window), "the control failed: the menu key shows under the Menu")
        let close = try XCTUnwrap(Self.element("drawer.close", in: window), "no ✕ CLOSE on the Menu")
        XCTAssertTrue(close.accessibilityActivate(), "✕ CLOSE did not activate")
        XCTAssertTrue(wait(0.1) { m.drawer == nil }, "the control failed: ✕ CLOSE 0.6 s after the opening did nothing")
        XCTAssertTrue(wait(0.2) { Self.element("menu.open", in: window) != nil }, "no menu key 0.2 s after the close")
        let early = try XCTUnwrap(Self.element("menu.open", in: window))
        XCTAssertLessThan(Date().timeIntervalSince(m.menuClosedAt), SheetMotion.closeGuard,
                          "the control failed: the key came after the guard had run out")
        XCTAssertTrue(early.accessibilityActivate(), "the menu key did not activate")
        settle(0.1)
        XCTAssertNil(m.drawer, "a tap on the menu key inside the close's guard opened the Menu again")
        settle(SheetMotion.closeGuard)
        let late = try XCTUnwrap(Self.element("menu.open", in: window), "no menu key after the guard")
        XCTAssertTrue(late.accessibilityActivate(), "the menu key did not activate after the guard")
        XCTAssertTrue(wait(1) { m.drawer == .menu }, "after the guard the menu key did not open the Menu")
        window.isHidden = true
    }

    /// The start screen's menu key opens its own sheet through `action`, and takes the same guard: its sheet is the live
    /// screen's `MenuSheet`, whose ✕ CLOSE notes `menuClosedAt` (driven in the probe above) and stands where the key is
    /// (the Merge Captain's follow-up 1 for 0.8 (5)). The key alone, as the start screen draws it: no probe reaches
    /// into the start screen's scroll view.
    func testTheStartScreensMenuKeyTakesNoTapJustAfterAClose() throws {
        try Self.enableAccessibility()
        let m = model()
        var opened = 0
        let controller = UIHostingController(rootView: MenuKey(model: m, open: false) { opened += 1 })
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.3)
        m.menuClosedAt = Date()                          // as the start screen's ✕ CLOSE does
        let key = try XCTUnwrap(Self.element("menu.open", in: window), "no menu key")
        XCTAssertTrue(key.accessibilityActivate(), "the menu key did not activate inside the guard")
        settle(0.05)
        XCTAssertEqual(opened, 0, "a tap on the start screen's menu key inside the close's guard opened its Menu again")
        settle(SheetMotion.closeGuard)
        let late = try XCTUnwrap(Self.element("menu.open", in: window), "no menu key after the guard")
        XCTAssertTrue(late.accessibilityActivate(), "the menu key did not activate after the guard")
        XCTAssertTrue(wait(1) { opened == 1 }, "after the guard the start screen's menu key did not open its Menu")
        window.isHidden = true
    }

    /// A live session's model drawn as the phone draws it, not still (no FAMILIAR_STILL).
    private func liveModel() -> AppModel {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.link = .live
        m.screen = .live
        m.capturing = true
        m.startedAt = Date().addingTimeInterval(-600)
        m.sessionBegan = m.startedAt
        return m
    }

    /// The app's root as FamiliarApp.swift draws it, on an iPhone 17 Pro's 402 x 874, not still.
    private static func host(_ model: AppModel, reduceMotion: Bool) -> UIWindow {
        let root = ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\._accessibilityReduceMotion, reduceMotion)
        let controller = UIHostingController(rootView: root)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        return window
    }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    private static func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }

    private static func element(_ id: String, in root: NSObject) -> NSObject? {
        if root.responds(to: Selector(("accessibilityIdentifier"))),
           root.value(forKey: "accessibilityIdentifier") as? String == id { return root }
        var kids = (root.accessibilityElements as? [NSObject]) ?? []
        if let view = root as? UIView { kids += view.subviews }
        for kid in kids { if let found = element(id, in: kid) { return found } }
        return nil
    }

    private func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }
}
