import SwiftUI
import UIKit
import XCTest

/// *(w20)* The Mixer (PROTOCOL.md, "The iPhone app", the Mixer; Atin, Fri Dec 4, 1:01 PM: "Mixer, definitely mixer"):
/// it opens from the Menu at the live mode's set; a preset or a lever goes to the server at once as one `prefs` and a
/// `decide`; each mode keeps its own set, START TALK and END (and a mode the server reports) put that mode's set live,
/// and editing the other mode's sends nothing; Spoken lines no longer switches the mode; the foot says the server's
/// spend; nothing moves when a value changes. Pictures go to `/tmp/familiar-shots/w20-mixer-*.png` on the machine
/// running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W20MixerProbes`.
@MainActor
final class W20MixerProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w20-mixer")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// The Menu's MIXER row, under NEW CARDS, says the live set's cost an hour; it opens the Mixer at the live
    /// mode's set, every lever as today's server has it, and at 402 x 874 every lever is in view above the foot.
    func testTheMixerOpensFromTheMenuAtTheLiveSet() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let row = try XCTUnwrap(W18.element("mixer.open", in: window), "no MIXER row in the Menu")
        XCTAssertEqual(row.accessibilityValue, "$2.95/H")   // (Dec 6) the cost alone
        let cards = try XCTUnwrap(W18.element("newcards.open", in: window)).accessibilityFrame
        XCTAssertEqual(row.accessibilityFrame.minY, cards.maxY, accuracy: 1.5, "MIXER is not under NEW CARDS")

        XCTAssertTrue(row.accessibilityActivate())
        XCTAssertEqual(m.drawer, .mixer)
        W18.settle(0.5)
        XCTAssertNotNil(W18.element("mixer.view", in: window), "the Mixer did not open")
        XCTAssertEqual(value("mixer.mode.casual", window), "on", "the Mixer did not open at the live mode")
        XCTAssertEqual(value("mixer.mode.talk", window), "off")
        XCTAssertTrue(label("mixer.mode.casual", window).contains("live"), "the live cell is not marked live")
        XCTAssertFalse(label("mixer.mode.talk", window).contains("live"))
        XCTAssertTrue(label("mixer.editing", window).contains("LIVE NOW"), label("mixer.editing", window))
        XCTAssertEqual(MixerLevel.allCases.map { value("mixer.level.\($0.rawValue)", window) },
                       ["off", "off", "on", "off"], "the presets do not say NORMAL")
        for id in ["mixer.cards.normal", "mixer.deep.normal", "mixer.spacing.90", "mixer.gate.on", "mixer.writer.opus",
                   "mixer.spoken.ask"] {
            XCTAssertEqual(value(id, window), "on", "\(id) is not on by default")
        }
        XCTAssertEqual(value("mixer.angle", window), "today", "the angle is set by default")
        XCTAssertEqual(value("mixer.cost", window), "2.95")
        XCTAssertEqual(label("mixer.delta", window), "= NORMAL")
        XCTAssertEqual(label("drawer.title", window), "MIXER · $2.95/H")

        // Every lever in view at once, above the foot, on Hoplite 17's screen.
        let foot = frame("mixer.cost", window)
        for id in ["mixer.mode.talk", "mixer.level.more", "mixer.cards.more", "mixer.deep.more", "mixer.angle",
                   "mixer.spacing.40", "mixer.gate.off", "mixer.writer.haiku", "mixer.spoken.never"] {
            let f = frame(id, window)
            XCTAssertFalse(f.isNull, "\(id) is not drawn")
            XCTAssertLessThan(f.maxY, foot.minY, "\(id) is under the foot or out of view: \(f), foot \(foot)")
            XCTAssertGreaterThanOrEqual(f.minX, 0)
            XCTAssertLessThanOrEqual(f.maxX, 402, "\(id) runs off the screen: \(f)")
        }
    }

    /// A preset and a lever, tapped in the live mode's set: one `prefs` with the whole set and the gate's `decide`
    /// right after it, at once; the first went once the link's status came, with no writer and no `decide` (none set
    /// yet). The same value again sends nothing.
    func testAPresetAndALeverGoAsOnePrefsAndADecide() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w20-mixer-live")
        XCTAssertEqual(sent(server, id), [Self.normal], "the first prefs is not the conversation's set as today")
        XCTAssertEqual(server.heard(id).first?.type, "prefs", "prefs did not go first")
        W18.settle(0.5)
        XCTAssertEqual(decides(server, id), [], "a gate never set went as a `decide`")

        m.openMixer()
        let window = W18.host(LiveView(model: m, drawer: .mixer))
        defer { window.isHidden = true }
        W18.settle(0.5)
        try tap("mixer.level.hush", window)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 2 }, "HUSH sent nothing")
        XCTAssertEqual(sent(server, id).last, ["cards": "fewer", "deep": "off", "spacing": "240", "writer": "-",
                                               "spoken": "ask", "angle": "-"])
        XCTAssertTrue(W18.wait(5) { self.decides(server, id).last == "model" }, "HUSH's gate off did not go as model")
        XCTAssertEqual(value("mixer.level.hush", window), "on")

        try tap("mixer.writer.haiku", window)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).last?["writer"] == "haiku" }, "the writer did not go")
        XCTAssertEqual(value("mixer.level.hush", window), "on", "the writer is not part of a preset")

        try tap("mixer.spacing.90", window)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).last?["spacing"] == "90" }, "Card spacing did not go")
        XCTAssertEqual(MixerLevel.allCases.map { value("mixer.level.\($0.rawValue)", window) },
                       ["off", "off", "off", "off"], "a lever moved off its preset still shows one (CUSTOM)")
        XCTAssertTrue(label("mixer.cost", window).hasSuffix("/H"))

        // Quick cards: Card spacing follows it again.
        try tap("mixer.cards.more", window)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).last?["cards"] == "more" }, "Quick cards did not go")
        XCTAssertEqual(sent(server, id).last?["spacing"], "40", "Card spacing did not follow Quick cards")
        let count = sent(server, id).count
        try tap("mixer.cards.more", window)
        W18.settle(0.8)
        XCTAssertEqual(sent(server, id).count, count, "the same value went again")
        // Each prefs from HUSH on had its decide behind it.
        let kinds = server.heard(id).map(\.type).filter { $0 == "prefs" || $0 == "decide" }
        XCTAssertEqual(kinds, ["prefs"] + Array(repeating: ["prefs", "decide"], count: count - 1).flatMap { $0 })
        // NEW CARDS reads the same set: one truth.
        XCTAssertEqual(NewCardsView.summary(m), "Vibrate · more · deep off")
        m.endSession()
    }

    /// Each mode keeps its own set. Tapping TALK edits the talk set ahead of time and sends nothing; START TALK puts it
    /// live (one `prefs`, its angle and Spoken lines NEVER with it); END puts the conversation's back. A mode the
    /// server reports does the same. Both sets are kept across a launch.
    func testEachModeKeepsItsOwnLeversAndStartTalkAndEndPutThemLive() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w20-mixer-modes")
        XCTAssertEqual(sent(server, id), [Self.normal])

        // A mode the server reports (a viewer's switch, no tap of his waiting) puts that mode's set live too.
        // (w21, Merge's follow-up on train 56) The preset is the first gate he sets: the live set (the conversation's,
        // unchanged) goes again at once with its gate's `decide`; the talk set does not.
        m.editLevers(.talk) { $0 = MixerLevel.more.applied(to: $0) }
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 2 }, "the first gate set did not send the live set")
        XCTAssertEqual(sent(server, id).last, Self.normal, "the talk set went while conversation is live")
        XCTAssertTrue(W18.wait(5) { self.decides(server, id).count == 1 }, "the live set's gate did not go")
        server.send(["type": "status", "ai_out": false, "mode": "talk"], to: id)
        XCTAssertTrue(W18.wait(5) { m.mode == .talk }, "the control failed: the reported talk mode was not taken")
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 3 }, "a reported talk mode sent no levers")
        XCTAssertEqual(sent(server, id).last?["cards"], "more")
        server.send(["type": "status", "ai_out": false, "mode": "casual"], to: id)
        XCTAssertTrue(W18.wait(5) { m.mode == .casual }, "the control failed: the reported casual mode was not taken")
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 4 }, "a reported casual mode sent no levers")
        XCTAssertEqual(sent(server, id).last, Self.normal)
        XCTAssertTrue(W18.modes(server, id).isEmpty, "a reported mode sent a mode tap")

        m.openMixer()
        let window = W18.host(LiveView(model: m, drawer: .mixer))
        defer { window.isHidden = true }
        W18.settle(0.5)
        try tap("mixer.mode.talk", window)
        XCTAssertEqual(m.mixerMode, .talk)
        XCTAssertEqual(value("mixer.mode.talk", window), "on")
        XCTAssertTrue(label("mixer.editing", window).contains("NOT LIVE"), label("mixer.editing", window))
        XCTAssertEqual(value("mixer.level.more", window), "on", "the talk cell does not show the talk set")
        try tap("mixer.level.hush", window)
        // The dividers, dragged along the bar as drawn through the bar's own drag handler (a touch drag needs
        // XCUITest, which this hostless bundle has not): Disagree's to 84 percent, Facts' to 12, Disagree's back to 68.
        let bar = frame("mixer.angle", window)
        XCTAssertGreaterThan(bar.width, 200, "the angle bar is not drawn: \(bar)")
        var angle = Levers.Angle.shown
        for (divider, at) in [(2, 0.84), (1, 0.12), (2, 0.68)] {
            angle = AngleBar.dragged(angle, divider: divider, to: bar.width * at, width: bar.width)
        }
        XCTAssertEqual(angle, Levers.Angle(facts: 10, insight: 60, disagree: 30), "the drags missed the steps of 10")
        XCTAssertEqual(AngleBar.dragged(angle, divider: 1, to: bar.width + 30, width: bar.width),
                       Levers.Angle(facts: 70, insight: 0, disagree: 30), "Facts' divider went past Disagree's")
        XCTAssertEqual(AngleBar.dragged(angle, divider: 2, to: -30, width: bar.width),
                       Levers.Angle(facts: 10, insight: 0, disagree: 90), "Disagree's divider went past Facts'")
        m.editLevers(.talk) { $0.angle = angle }
        W18.settle(0.3)
        XCTAssertEqual(value("mixer.angle", window), "10 60 30", "the bar does not show the dragged angle")
        XCTAssertEqual(value("mixer.spoken.never", window), "on", "talk's Spoken lines is not NEVER")
        try tap("mixer.spoken.ask", window)
        W18.settle(0.8)
        XCTAssertEqual(m.settings.levers(.talk).spoken, .never, "talk's Spoken lines took ASK FIRST")
        XCTAssertEqual(sent(server, id).count, 4, "editing the talk set ahead of time sent it")
        XCTAssertEqual(m.settings.levers(.talk).cards, .fewer)
        XCTAssertEqual(m.settings.levers(.casual).cards, .normal, "the talk set's preset changed the conversation's")

        m.tapTalk()
        XCTAssertEqual(m.mode, .talk)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 5 }, "START TALK did not put the talk set live")
        XCTAssertEqual(sent(server, id).last, ["cards": "fewer", "deep": "off", "spacing": "240", "writer": "-",
                                               "spoken": "never", "angle": "10/60/30"])
        XCTAssertTrue(W18.wait(5) { self.decides(server, id).last == "model" }, "HUSH's gate did not go at START TALK")
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 1 }, "START TALK did not go as a mode tap")
        W18.settle(0.3)
        XCTAssertEqual(m.mixerMode, .talk)
        XCTAssertTrue(label("mixer.mode.talk", window).contains("live"), "TALK is not marked live")
        XCTAssertTrue(label("mixer.editing", window).contains("LIVE NOW"))

        m.tapTalk(now: Date().addingTimeInterval(1.5))
        XCTAssertEqual(m.mode, .casual)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 6 }, "END did not put the conversation's set back")
        XCTAssertEqual(sent(server, id).last, Self.normal)
        XCTAssertTrue(W18.wait(5) { self.decides(server, id).last == "both" }, "the conversation's gate did not go")

        let kept = Settings(config: W18.config(room))
        XCTAssertEqual(MixerLevel.of(kept.levers(.talk)), .hush, "the talk set was not kept")
        XCTAssertEqual(kept.levers(.talk).angle, Levers.Angle(facts: 10, insight: 60, disagree: 30))
        XCTAssertEqual(MixerLevel.of(kept.levers(.casual)), .normal)
        m.endSession()
    }

    /// Spoken lines no longer switches the mode: a Start opens in conversation whatever it says, and NEVER or ASK
    /// FIRST goes as `prefs` `spoken` with no `mode`. In talk mode the Menu's row says the talk speaks no lines and a
    /// tap sets the conversation's, which goes at END.
    func testSpokenLinesNoLongerSwitchesTheMode() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.setSpoken(.never)
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        XCTAssertEqual(server.greetings.first?["mode"] as? String, "casual", "NEVER started the session in talk mode")
        XCTAssertEqual(m.mode, .casual)
        server.name(id, as: "w20-mixer-spoken")
        server.status(id)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 1 }, "no prefs once the link's status came")
        XCTAssertEqual(sent(server, id).last?["spoken"], "never")

        m.setSpoken(.ask)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 2 }, "ASK FIRST sent no prefs")
        XCTAssertEqual(sent(server, id).last?["spoken"], "ask")
        m.setSpoken(.never)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 3 }, "NEVER sent no prefs")
        W18.settle(0.5)
        XCTAssertEqual(m.mode, .casual, "NEVER switched the mode")
        XCTAssertTrue(W18.modes(server, id).isEmpty, "Spoken lines sent a mode: \(W18.modes(server, id))")

        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu))
        defer { window.isHidden = true }
        W18.settle(0.6)
        XCTAssertEqual(value("setting.spoken.never", window), "on")
        XCTAssertEqual(label("setting.spoken.help", window), "It never asks to speak")
        m.openMixer()
        W18.settle(0.4)
        XCTAssertEqual(value("mixer.spoken.never", window), "on", "the Mixer and the Menu disagree")

        m.tapTalk()
        XCTAssertEqual(m.mode, .talk)
        m.drawer = .menu
        W18.settle(0.4)
        XCTAssertEqual(label("setting.spoken.help", window), "In a talk: never, until END")
        let before = sent(server, id).count
        try tap("setting.spoken.ask", window)
        W18.settle(0.6)
        XCTAssertEqual(m.mode, .talk, "ASK FIRST in a talk ended it")
        XCTAssertEqual(sent(server, id).count, before, "the conversation's Spoken lines went while talk is live")
        XCTAssertEqual(m.settings.levers(.casual).spoken, .ask)
        m.tapTalk(now: Date().addingTimeInterval(1.5))
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).last?["spoken"] == "ask" }, "END did not bring ASK FIRST")
        m.endSession()
    }

    /// (Merge's verifier on 219c5177, item 2) A phone with no set kept keeps both at its launch, so a change to the
    /// conversation's (which writes the keys from before w20) never reseeds the talk set at the next: Deeper cards OFF
    /// in NEW CARDS during a conversation leaves the untouched talk set as it was across a relaunch. On a fresh phone
    /// and on one from before w20 (How many MORE kept).
    func testNewCardsLeavesTheUntouchedTalkSetAcrossARelaunch() throws {
        try W18.enableAccessibility()
        for before in [nil, "more"] as [String?] {
            for key in W18.keys { UserDefaults.standard.removeObject(forKey: key) }
            if let before {
                UserDefaults.standard.set(before, forKey: Settings.keys.volume)
                UserDefaults.standard.set("normal", forKey: Settings.keys.deep)
            }
            let cards: Settings.Volume = before == nil ? .normal : .more
            let m = W18.started(room)
            XCTAssertNotNil(UserDefaults.standard.string(forKey: Settings.keys.talk),
                            "\(before ?? "fresh"): the talk set was not kept at launch")
            m.drawer = .newCards
            let window = W18.host(LiveView(model: m, drawer: .newCards))
            W18.settle(0.5)
            try tap("setting.deep.off", window)
            W18.settle(0.3)
            XCTAssertEqual(m.liveLevers.deep, .off, "\(before ?? "fresh"): the control failed: OFF did not take")
            XCTAssertEqual(UserDefaults.standard.string(forKey: Settings.keys.deep), "off",
                           "\(before ?? "fresh"): the control failed: the key from before w20 was not written")
            m.endSession()
            window.isHidden = true
            W18.settle(0.3)

            let again = AppModel(config: W18.config(room))
            XCTAssertEqual(again.settings.levers(.casual).deep, .off, "\(before ?? "fresh"): the conversation lost OFF")
            XCTAssertEqual(again.settings.levers(.talk).deep, .normal,
                           "\(before ?? "fresh"): the untouched talk set's Deeper cards changed across the relaunch")
            XCTAssertEqual(again.settings.levers(.talk).cards, cards, "\(before ?? "fresh"): talk lost How many")
        }
    }

    /// (Merge's verifier on 219c5177, item 3) An untouched Mixer leaves the server's writer and gate in force: no
    /// `writer` and no `decide` go until he sets one, in either set. A writer set in the talk set goes at START TALK,
    /// and at END the conversation's (never set) goes as OPUS, so END puts it back; a gate goes from its first tap on.
    func testAnUntouchedMixerLeavesTheServersWriterAndGate() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w20-mixer-untouched")
        m.setVolume(.more)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 2 }, "How many sent no prefs")
        m.setDeep(.fewer)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 3 }, "Deeper cards sent no prefs")
        W18.settle(0.5)
        XCTAssertEqual(sent(server, id).map { $0["writer"] }, ["-", "-", "-"], "a writer never set went")
        XCTAssertEqual(decides(server, id), [], "a gate never set went as a `decide`")

        // (w21, Merge's follow-up on train 56) The first writer he sets, even in the other mode's set, makes every set
        // send its own: the live set goes at once with its writer (the shown OPUS); a later change to the other set
        // that leaves the live one as it was sends nothing.
        m.editLevers(.talk) { $0.writer = .haiku }
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 4 }, "the first writer set did not send the live set")
        XCTAssertEqual(sent(server, id).last?["writer"], "opus", "the live set went without its writer")
        m.editLevers(.talk) { $0.cards = .fewer }
        W18.settle(0.4)
        XCTAssertEqual(sent(server, id).count, 4, "the talk set went while conversation is live")
        m.tapTalk()
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 5 }, "START TALK did not put the talk set live")
        XCTAssertEqual(sent(server, id).last?["writer"], "haiku", "the talk set's writer did not go")
        m.tapTalk(now: Date().addingTimeInterval(1.5))
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 6 }, "END did not put the conversation's set back")
        XCTAssertEqual(sent(server, id).last?["writer"], "opus", "END left the talk set's writer in force")
        W18.settle(0.4)
        XCTAssertEqual(decides(server, id), [], "a gate never set went as a `decide`")

        m.editLevers(.casual) { $0.gate = .off }
        XCTAssertTrue(W18.wait(5) { self.decides(server, id) == ["model"] }, "the gate's first tap did not go")
        m.endSession()
    }

    /// The foot: the session's spend and its rate from `status` `spend` (*(w20)*; before it, `spend_usd` and `—`); a
    /// server without FAMILIAR_MIXER is named on the levers it does not take. No preset or lever moves anything on
    /// the screen, at 402 and at 375 wide. On a short screen (375 by 667) the levers scroll between the presets and
    /// the foot, which stay in view.
    func testTheFootSaysTheServersSpendAndNothingMoves() throws {
        try W18.enableAccessibility()
        do {
            let m = W18.started(room)
            m.openMixer()
            let window = W18.host(LiveView(model: m, drawer: .mixer), width: 375, height: 667)
            defer { window.isHidden = true }
            W18.settle(0.5)
            for id in ["mixer.mode.talk", "mixer.level.more", "mixer.cost", "mixer.session", "mixer.rate"] {
                let f = frame(id, window)
                XCTAssertFalse(f.isNull, "at 375 by 667: no \(id)")
                XCTAssertLessThanOrEqual(f.maxY, 667.5, "at 375 by 667: \(id) is below the screen: \(f)")
                XCTAssertLessThanOrEqual(f.maxX, 375.5, "at 375 by 667: \(id) runs off the screen: \(f)")
            }
            func scrolls(_ view: UIView) -> [UIScrollView] {
                ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrolls)
            }
            let scroll = scrolls(window).first { $0.contentSize.height > $0.bounds.height + 1 }
            XCTAssertNotNil(scroll, "at 375 by 667 the levers do not scroll")
            XCTAssertLessThan(scroll.map { $0.convert($0.bounds, to: window).maxY } ?? .infinity,
                              frame("mixer.cost", window).minY,
                              "at 375 by 667 the levers run under the foot")
            m.endSession()
            W18.settle(0.3)
        }
        for (width, height) in [(CGFloat(402), CGFloat(874)), (375, 874)] {
            let m = W18.started(room)
            m.openMixer()
            let window = W18.host(LiveView(model: m, drawer: .mixer), width: width, height: height)
            defer { window.isHidden = true }
            W18.settle(0.5)
            XCTAssertEqual(label("mixer.actual", window), "ACTUAL —")
            XCTAssertTrue(label("mixer.session", window).hasPrefix("SESSION $0.00 · "), label("mixer.session", window))
            status(m, ["spend_usd": 0.5, "decide_by": "both"])
            W18.settle(0.3)
            XCTAssertEqual(m.mixerOnServer, false)
            XCTAssertEqual(label("mixer.spacing.sub", window), "NEEDS SERVER UPDATE")
            status(m, ["spend_usd": 1.234, "spend": ["usd": 1.234, "usd_per_hour": 2.5], "decide_by": "both"])
            W18.settle(1.2)
            XCTAssertEqual(m.mixerOnServer, true)
            XCTAssertEqual(label("mixer.actual", window), "ACTUAL $2.50/H")
            XCTAssertTrue(label("mixer.session", window).hasPrefix("SESSION $1.23 · "), label("mixer.session", window))
            XCTAssertEqual(label("mixer.spacing.sub", window), "FOLLOWS QUICK CARDS")

            let ids = ["mixer.mode.casual", "mixer.mode.talk", "mixer.cost", "mixer.delta", "mixer.rate",
                       "mixer.session", "mixer.actual", "mixer.cards.cost", "mixer.deep.cost", "mixer.gate.cost",
                       "mixer.spoken.cost", "mixer.angle"]
                + MixerLevel.allCases.map { "mixer.level.\($0.rawValue)" }
                + Settings.Volume.allCases.map { "mixer.cards.\($0.rawValue)" }
                + Settings.Deep.allCases.map { "mixer.deep.\($0.rawValue)" }
                + Levers.spacings.map { "mixer.spacing.\($0)" }
            let before = ids.map { frame($0, window) }
            XCTAssertFalse(before.contains { $0.isNull }, "at \(width): an element is missing: \(zip(ids, before))")
            for f in before {
                XCTAssertGreaterThanOrEqual(f.minX, -0.5, "at \(width): \(f) starts off the screen")
                XCTAssertLessThanOrEqual(f.maxX, width + 0.5, "at \(width): \(f) ends off the screen")
            }
            for tapped in ["mixer.level.more", "mixer.level.hush", "mixer.deep.fewer", "mixer.spacing.40",
                           "mixer.gate.off", "mixer.writer.haiku", "mixer.cards.normal", "mixer.level.normal"] {
                try tap(tapped, window)
                W18.settle(0.3)
                XCTAssertEqual(value(tapped, window), "on", "at \(width): \(tapped) did not take")
                let after = ids.map { frame($0, window) }
                for (k, (a, b)) in zip(before, after).enumerated() {
                    // A text's own width may follow its words; its place and height never move.
                    XCTAssertEqual(b.minY, a.minY, accuracy: 0.5, "at \(width): \(tapped) moved \(ids[k])")
                    XCTAssertEqual(b.height, a.height, accuracy: 0.5, "at \(width): \(tapped) moved \(ids[k])")
                    XCTAssertEqual(b.minX, a.minX, accuracy: 0.5, "at \(width): \(tapped) moved \(ids[k])")
                }
            }
            m.endSession()
            W18.settle(0.3)
        }
    }

    /// The Mixer in both modes, and editing the talk ahead of time, for the Captain to show Atin.
    func testW20MixerShots() throws {
        let m = W18.started(room)
        m.link = .live
        status(m, ["spend_usd": 1.84, "spend": ["usd": 1.84, "usd_per_hour": 2.71], "decide_by": "both"])
        m.openMixer()
        try W18.shoot("w20-mixer-conversation", m)
        m.editMixer(.talk)
        m.editLevers(.talk) { $0 = MixerLevel.more.applied(to: $0) }
        m.editLevers(.talk) { $0.angle = Levers.Angle(facts: 20, insight: 50, disagree: 30) }
        try W18.shoot("w20-mixer-editing-talk", m)
        m.setMode(.talk)
        try W18.shoot("w20-mixer-talk", m)
        m.editLevers(.casual) { $0 = MixerLevel.quiet.applied(to: $0) }
        m.drawer = .menu
        try W18.shoot("w20-mixer-menu", m)
    }

    // MARK: helpers

    /// The conversation's set as today's server has it: what a phone that never touched the Mixer sends (no writer).
    private static let normal = ["cards": "normal", "deep": "normal", "spacing": "90", "writer": "-",
                                 "spoken": "ask", "angle": "-"]

    /// A live session on `server`, named, its status in, its first prefs sent.
    private func live(_ server: FakeServer, _ name: String) throws -> (AppModel, String) {
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: name)
        server.status(id)
        XCTAssertTrue(W18.wait(5) { self.sent(server, id).count == 1 }, "no prefs once the link's status came")
        return (m, id)
    }

    /// Each `prefs` the session sent, as strings (`-` for no writer or no angle, else `facts/insight/disagree`).
    private func sent(_ server: FakeServer, _ id: String) -> [[String: String]] {
        W18.prefs(server, id).map { message in
            var out: [String: String] = [:]
            for key in ["cards", "deep", "spoken"] { out[key] = message[key] as? String ?? "?" }
            out["writer"] = message["writer"].map { $0 as? String ?? "?" } ?? "-"
            out["spacing"] = (message["spacing"] as? NSNumber).map { "\($0.intValue)" } ?? "?"
            out["angle"] = (message["angle"] as? [String: Any]).map { a in
                ["facts", "insight", "disagree"].map { "\((a[$0] as? NSNumber)?.intValue ?? -1)" }.joined(separator: "/")
            } ?? "-"
            return out
        }
    }

    private func decides(_ server: FakeServer, _ id: String) -> [String] {
        server.messages(id).filter { $0["type"] as? String == "decide" }.map { $0["by"] as? String ?? "?" }
    }

    private func status(_ model: AppModel, _ fields: [String: Any]) {
        var msg: [String: Any] = ["type": "status", "ai_out": false, "mode": model.mode.rawValue]
        msg.merge(fields) { $1 }
        model.received(try! JSONSerialization.data(withJSONObject: msg))
    }

    private func tap(_ id: String, _ window: UIWindow) throws {
        let element = try XCTUnwrap(Self.element(id, in: window), "no \(id)")
        XCTAssertTrue(element.accessibilityActivate(), "\(id) did not activate")
        W18.settle(0.1)
    }

    private func value(_ id: String, _ window: UIWindow) -> String {
        Self.element(id, in: window)?.accessibilityValue ?? "none"
    }

    private func label(_ id: String, _ window: UIWindow) -> String {
        Self.element(id, in: window)?.accessibilityLabel ?? "none"
    }

    private func frame(_ id: String, _ window: UIWindow) -> CGRect {
        Self.element(id, in: window)?.accessibilityFrame ?? .null
    }

    /// As ScheduleProbes finds one: through the accessibility elements, the container protocol, the automation
    /// elements (how SwiftUI hands a scroll view's content to XCTest) and the subviews.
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
               let more = node.value(forKey: "automationElements") as? [NSObject] {
                kids += more
            }
            if let view = node as? UIView { kids += view.subviews }
            for kid in kids { if let found = walk(kid) { return found } }
            return nil
        }
        return walk(root)
    }
}
