import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// *(w16, F65)* The time at the right of the top line after Atin's cellular test (Dec 3, 1:53 PM: "I don't know what
/// that time indicates"): this session's, with today's total named in the Menu (`RecordedTodayLine`). W12 Settings'
/// spec, rows 103 and 104. Pictures go to `/tmp/familiar-shots/w16-f65-*.png` on the machine running the simulator.
/// Run: `ios/probe.py W16TimeProbes` on Atlas.
@MainActor
final class W16TimeProbes: XCTestCase {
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

    // MARK: the time at the right, this session's (F65)

    /// The engine counts this session's time on the record for the top line, and the day's for the Menu.
    func testTheTimeIsThisSessionsAndTheDaysIsNamedInTheMenu() throws {
        let model = AppModel(config: config())
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(10) { Self.samples(of: engine) > 3 * 16_000 && model.recorded.session >= 3 },
                      "the session's time never counted: \(model.recorded.session)")
        let onDisk = Double(Self.samples(of: engine)) / 16_000
        XCTAssertEqual(model.recorded.session, onDisk, accuracy: 1.5, "the session's time is not what it recorded")

        // A day with an hour from other sessions: the top line reads this session's, the Menu the day's. (A new
        // model has counted no other recorder: the line under END SESSION is the day's.)
        let day = try XCTUnwrap(Calendar.current.dateInterval(of: .day, for: Date()))
        let shown = live { m in m.recorded = RecordedToday(day: day, others: 3_600, mine: 75, session: 75) }
        let window = Self.host(shown)
        defer { window.isHidden = true }
        try Self.enableAccessibility()
        settle(0.5)
        let root = try XCTUnwrap(window.rootViewController?.view)
        let time = try XCTUnwrap(Self.element("record.time", in: root), "no time in the top line")
        XCTAssertEqual(time.accessibilityLabel, "Recorded this session 01:15")
        XCTAssertEqual(time.accessibilityValue, "75")
        shown.drawer = .menu
        settle(0.8)
        let today = try XCTUnwrap(Self.element("record.today", in: root), "no day's total under END SESSION")
        XCTAssertEqual(today.accessibilityLabel, "Recorded today 1:01:15")
        XCTAssertEqual(today.accessibilityValue, "3675")
    }

    // MARK: pictures for W12 Settings

    func testTimeShots() throws {
        let day = Calendar.current.dateInterval(of: .day, for: Date())!
        func at(_ m: AppModel) { m.recorded = RecordedToday(day: day, others: 2_770, mine: 1_578, session: 1_578) }
        try shoot("w16-f65-1-top", live { m in at(m) })
        try shoot("w16-f65-2-start", live { m in m.recorded = RecordedToday(day: day, others: 4_348, mine: 0) })
        try shoot("w16-f65-3-paused", live { m in
            at(m)
            m.onRecord = false
            m.offSince = Date().addingTimeInterval(-83)
        })
        try shoot("w16-f65-4-menu-today", live { m in at(m); m.drawer = .menu })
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

    private static func samples(of engine: SessionEngine) -> Int {
        let audio = LocalSession.sessionsRoot.appendingPathComponent(LocalSession.pendingPrefix + engine.recordingKey)
            .appendingPathComponent("audio.pcm")
        let size = (try? FileManager.default.attributesOfItem(atPath: audio.path)[.size] as? NSNumber)?.intValue
        return (size ?? 0) / 2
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
