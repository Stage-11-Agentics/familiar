import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// *(w16, F64)* The top line after Atin's cellular test (Dec 3, 1:55 PM): the round trip, live (`TripReadout`), beside
/// F65's time at the right (`W16TimeProbes`). W12 Settings' spec, rows 103 and 104. Pictures go to `/tmp/familiar-shots/w16-top-*.png` on the
/// machine running the simulator. Run: `ios/probe.py W16TopLineProbes` on Atlas.
@MainActor
final class W16TopLineProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w16-top-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: the round trip, measured

    /// The reading is new at each arrival of a final line: from when it was said (its `audio_end` on the phone's
    /// clock) to now. A partial line, or one no later in the audio than one measured, is not measured. Then the link
    /// drops: `—`, and still `—` on the new link until its first line.
    func testTheReadingIsNewAtEachArrivalAndADashWhenTheLinkDrops() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let startID = server.hellos[0]
        server.name(startID, as: "w16-trip")
        server.status(startID)
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(10) { model.link == .live && engine.samplesWrittenForProbe > 3 * 16_000 },
                      "the control failed: no audio on a live link")
        XCTAssertNil(model.trip, "a reading before any line")
        XCTAssertEqual(TripReadout.shown(model), nil)
        XCTAssertEqual(TripReadout.spoken(model), "Round trip, none yet")

        // A line that ended 1 s ago (its end on the phone's own clock): about 1 s. The probes' file input hands over
        // each chunk at the start of its time, so the samples on disk run up to a chunk (about 0.25 s) ahead of the
        // wall clock: the bounds allow that much short. The link is named by its hello's start id until a
        // reconnect, which says hello with the session's id.
        var link = startID
        func line(_ id: String, endingAgo ago: Double, final: Bool = true) -> Double {
            let end = Double(engine.samplesWrittenForProbe) / 16_000 - ago
            server.send(#"{"type":"transcript","id":"\#(id)","text":"line \#(id)","audio_start":\#(max(0, end - 2)),"audio_end":\#(end),"final":\#(final),"emitted_at":"\#(Clock.stamp())"}"#,
                        to: link)
            return end
        }
        let end1 = line("t1", endingAgo: 1)
        XCTAssertTrue(wait(5) { model.trip != nil }, "the first line was not measured")
        let first = try XCTUnwrap(model.trip)
        let firstAt = try XCTUnwrap(model.tripAt)
        XCTAssertTrue((0.6...2.5).contains(first), "a line said 1 s ago read \(first) s")
        XCTAssertEqual(TripReadout.shown(model), first)

        settle(1.2)
        _ = line("t2", endingAgo: 0.2)
        XCTAssertTrue(wait(5) { model.tripAt != firstAt }, "the second line was not measured: the reading is not new")
        let second = try XCTUnwrap(model.trip)
        XCTAssertTrue((0...1.5).contains(second), "a line said 0.2 s ago read \(second) s")
        let secondAt = try XCTUnwrap(model.tripAt)

        // A partial line, and the first line sent again: neither is measured.
        _ = line("t3", endingAgo: 0, final: false)
        server.send(#"{"type":"transcript","id":"t1","text":"line t1","audio_start":0,"audio_end":\#(end1),"final":true,"emitted_at":"\#(Clock.stamp())"}"#,
                    to: link)
        settle(1)
        XCTAssertEqual(model.tripAt, secondAt, "a partial line or a line sent again changed the reading")

        // The link drops: the dash; the new link has no reading until its first line.
        server.drop(link)
        XCTAssertTrue(wait(5) { model.link != .live }, "the control failed: the link never dropped")
        XCTAssertNil(TripReadout.shown(model), "a reading with the link down")
        XCTAssertEqual(TripReadout.spoken(model), "Round trip, none yet")
        XCTAssertTrue(wait(10) { server.greetings.count >= 2 }, "the phone never tried a new link")
        link = "w16-trip"
        server.send(#"{"type":"resumed","session_id":"w16-trip","next_sample":0}"#, to: link)
        server.status(link)
        XCTAssertTrue(wait(10) { model.link == .live }, "the control failed: the new link never went live")
        XCTAssertNil(TripReadout.shown(model), "the old link's reading came back on the new one")
        _ = line("t4", endingAgo: 0.5)
        XCTAssertTrue(wait(5) { model.trip != nil }, "the new link's first line was not measured")
        XCTAssertTrue((0.15...2).contains(model.trip ?? -1), "a line said 0.5 s ago read \(model.trip ?? -1) s")
    }

    /// The format (five characters at most), the accent from 5 s (held a second against a burst), and the time at
    /// the right this session's.
    func testTheReadingsWordsAndItsAccent() {
        XCTAssertEqual(TripReadout.word(0.04), "0.0 S")
        XCTAssertEqual(TripReadout.word(1.24), "1.2 S")
        XCTAssertEqual(TripReadout.word(9.94), "9.9 S")
        XCTAssertEqual(TripReadout.word(9.96), "10 S")
        XCTAssertEqual(TripReadout.word(12.4), "12 S")
        XCTAssertEqual(TripReadout.word(59.6), "1:00")
        XCTAssertEqual(TripReadout.word(77), "1:17")
        XCTAssertEqual(TripReadout.word(599), "9:59")
        XCTAssertEqual(TripReadout.word(640), "10 M")
        for s in [0.0, 9.96, 59.4, 599.4, 5_999.0, 59_999.0] {
            XCTAssertLessThanOrEqual(TripReadout.word(s).count, 5, "\(s) s reads \(TripReadout.word(s))")
        }

        let model = live { _ in }
        let t0 = Date()
        model.noteTrip(1.2, at: t0)
        XCTAssertFalse(TripReadout.hot(model))
        XCTAssertEqual(TripReadout.spoken(model), "Round trip, 1.2 seconds")
        model.noteTrip(6, at: t0.addingTimeInterval(0.1))
        XCTAssertTrue(TripReadout.hot(model), "6 s is not in the accent")
        // Under 5 again within the second: held; then the next second it follows.
        model.noteTrip(2, at: t0.addingTimeInterval(0.4))
        XCTAssertTrue(TripReadout.hot(model), "the accent changed twice in a second")
        XCTAssertTrue(wait(2) { !TripReadout.hot(model) }, "the accent stayed after a reading under 5 s")
        // BEHIND in the word: the readout is in the accent too, whatever it reads.
        model.noteBehind(12)
        XCTAssertEqual(StateBand.word(model).0, "12 S BEHIND")
        XCTAssertTrue(TripReadout.hot(model), "the word reads BEHIND and the readout does not agree")
        model.noteBehind(0)
        XCTAssertFalse(TripReadout.hot(model))
        // Not live: the dash, and no accent from the old reading.
        model.link = .reconnecting
        XCTAssertNil(TripReadout.shown(model))
        XCTAssertFalse(TripReadout.hot(model))
    }

    // MARK: nothing moves

    /// The top line's places, in every state the readout has: no reading, a reading, the accent beside `12 S BEHIND`,
    /// ten minutes, the link holding, STOP showing, the thinking mark, and off the record. The readout is at 122 to
    /// 172; nothing else in the line changes place.
    func testNothingInTheLineChangesPlace() throws {
        try Self.enableAccessibility()
        let model = live { _ in }
        let window = Self.host(model)
        defer { window.isHidden = true }
        settle(0.5)
        let root = try XCTUnwrap(window.rootViewController?.view)
        let places = ["menu.open", "speech.stop", "link.trip", "record.toggle", "record.time"]
        func look() -> [String: CGRect] {
            settle(0.4)
            window.rootViewController?.view.layoutIfNeeded()
            var seen: [String: CGRect] = [:]
            for id in places { if let e = Self.element(id, in: root) { seen[id] = e.accessibilityFrame } }
            if let e = Self.element("listener.thinking", in: root) { seen["listener.thinking"] = e.accessibilityFrame }
            return seen
        }
        let rest = look()
        let trip = try XCTUnwrap(rest["link.trip"], "no readout in the top line")
        XCTAssertEqual(trip.minX, 122, accuracy: 0.5, "the readout is not at 122: \(trip)")
        XCTAssertEqual(trip.width, 50, accuracy: 0.5, "the readout is not 50 wide: \(trip)")
        XCTAssertEqual(Self.element("link.trip", in: root)?.accessibilityLabel, "Round trip, none yet")
        let stop = try XCTUnwrap(rest["speech.stop"])
        XCTAssertLessThanOrEqual(stop.maxX, trip.minX, "STOP's place runs into the readout: \(stop) \(trip)")
        let key = try XCTUnwrap(rest["record.toggle"])
        XCTAssertGreaterThan(key.maxX, trip.maxX, "the recording key's touch is not past the readout")

        let states: [(String, (AppModel) -> Void)] = [
            ("a reading", { $0.noteTrip(1.2) }),
            ("12 S BEHIND", { $0.noteTrip(12); $0.noteBehind(12) }),
            ("ten minutes", { $0.noteTrip(640) }),
            ("holding", { $0.link = .reconnecting }),
            ("live again", { $0.link = .live; $0.noteBehind(0); $0.noteTrip(0.4) }),
            ("STOP", { $0.cards = [Card(id: "p1", kind: "said", text: "A line said.", emittedAt: Date(), person: nil,
                                        photoURL: nil, agent: .gregorovich, speech: .speaking)] }),
            ("ten hours", { m in
                let day = Calendar.current.dateInterval(of: .day, for: Date())!
                m.recorded = RecordedToday(day: day, others: 0, mine: 36_000, session: 36_000)
            }),
        ]
        for (name, change) in states {
            change(model)
            let now = look()
            for id in places {
                XCTAssertEqual(now[id], rest[id], "\(id) changed place with \(name): \(String(describing: now[id])) "
                               + "from \(String(describing: rest[id]))")
            }
        }
        XCTAssertEqual(Self.element("link.trip", in: root)?.accessibilityLabel, "Round trip, 0.4 seconds")
        XCTAssertEqual(Self.element("link.trip", in: root)?.accessibilityValue, "400")

        model.onRecord = false
        let off = look()
        XCTAssertNil(off["link.trip"], "the readout is drawn off the record")
        for id in ["menu.open", "record.toggle", "record.time"] {
            XCTAssertEqual(off[id], rest[id], "\(id) changed place off the record")
        }
    }

    // MARK: pictures for W12 Settings

    func testTopLineShots() throws {
        let day = Calendar.current.dateInterval(of: .day, for: Date())!
        func at(_ m: AppModel) { m.recorded = RecordedToday(day: day, others: 2_770, mine: 1_578, session: 1_578) }
        try shoot("w16-top-1-rest", live { m in at(m); m.noteTrip(0.4) })
        try shoot("w16-top-2-dash", live { m in at(m) })
        try shoot("w16-top-3-behind", live { m in at(m); m.noteTrip(12.4); m.noteBehind(12) })
        try shoot("w16-top-4-stop", live { m in
            at(m)
            m.noteTrip(1.2)
            m.cards = [Card(id: "p1", kind: "said", text: "Varga's lab showed soil fungi move water.",
                            emittedAt: Date(), person: nil, photoURL: nil, agent: .gregorovich, speech: .speaking)]
        })
        try shoot("w16-top-5-off", live { m in
            at(m)
            m.noteTrip(0.4)
            m.onRecord = false
            m.offSince = Date().addingTimeInterval(-83)
        })
        try shoot("w16-top-6-old", live { m in at(m); m.noteTrip(2.1, at: Date().addingTimeInterval(-31)) }, wait: 0.9)
        try shoot("w16-top-7-menu-today", live { m in at(m); m.noteTrip(0.4); m.drawer = .menu })
    }

    // MARK: helpers

    private func live(_ configure: (AppModel) -> Void) -> AppModel {
        var stillConfig = config()
        stillConfig.still = true
        let model = AppModel(config: stillConfig)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = Date().addingTimeInterval(-600)
        configure(model)
        return model
    }

    /// Never the live server (LaunchConfig's default): a port nothing listens on, unless a FakeServer is given.
    private func config(server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    private func shoot(_ name: String, _ model: AppModel, wait: Double = 0.6) throws {
        let window = Self.host(model, still: true)
        RunLoop.current.run(until: Date().addingTimeInterval(wait))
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
        window.isHidden = true
    }

    /// The live screen as FamiliarApp.swift draws it, on an iPhone 17 Pro's 402 x 874 (the safe area's 778 for a picture).
    private static func host(_ model: AppModel, still: Bool = false) -> UIWindow {
        let root = ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, still)
        .preferredColorScheme(.dark)
        let controller = UIHostingController(rootView: root)
        if still { controller.safeAreaRegions = [] }
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: still ? 778 : 874))
        window.overrideUserInterfaceStyle = .dark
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

    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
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

    private static func writeTone(_ url: URL, seconds: Double) throws {
        let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)!
        let file = try AVAudioFile(forWriting: url, settings: [AVFormatIDKey: kAudioFormatLinearPCM,
                                                               AVSampleRateKey: 16_000, AVNumberOfChannelsKey: 1,
                                                               AVLinearPCMBitDepthKey: 16,
                                                               AVLinearPCMIsFloatKey: false],
                                   commonFormat: .pcmFormatFloat32, interleaved: false)
        let frames = AVAudioFrameCount(seconds * 16_000)
        let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames)!
        buffer.frameLength = frames
        let samples = buffer.floatChannelData![0]
        for i in 0..<Int(frames) { samples[i] = 0.3 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }
}
