import SwiftUI
import XCTest

/// (w13) Who said each line. The model takes `speaker` and `speaker_name` from a `transcript` message and follows
/// `speakers` events (two voices found to be one, a voice that gave its name); both are kept beside the recording,
/// so a relaunch shows the same; the transcript drawer shows the name above the first line of each stretch of one
/// voice. `testShot` draws the drawer to `/tmp/familiar-shots/w13-transcript.png` on the machine that runs the probes.
final class W13SpeakerProbes: XCTestCase {
    private let session = "w13-probe"

    private func wipe() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func setUp() {
        super.setUp()
        wipe()
    }

    override func tearDown() {
        wipe()
        super.tearDown()
    }

    @MainActor private func model() throws -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = Date().addingTimeInterval(-600)
        m.sessionID = session
        try FileManager.default.createDirectory(at: LocalSession.sessionsRoot.appendingPathComponent(session),
                                                withIntermediateDirectories: true)
        return m
    }

    @MainActor private func line(_ m: AppModel, _ id: String, _ text: String, _ speaker: String? = nil,
                                 _ name: String? = nil) throws {
        var msg: [String: Any] = ["type": "transcript", "id": id, "text": text, "audio_start": 0.0, "audio_end": 2.0,
                                  "final": true, "emitted_at": Clock.stamp(Date())]
        if let speaker { msg["speaker"] = speaker }
        if let name { msg["speaker_name"] = name }
        m.received(try JSONSerialization.data(withJSONObject: msg))
    }

    @MainActor private func speakers(_ m: AppModel, _ id: String, names: [String: String],
                                     lines: [String: String] = [:], why: String = "introduced") throws {
        m.received(try JSONSerialization.data(withJSONObject: [
            "type": "event", "id": id, "kind": "speakers", "at": Clock.stamp(Date()), "why": why,
            "speaker": why == "resumed" ? "" : "s2", "names": names, "lines": lines,
        ]))
    }

    private func said(_ lines: [TranscriptLine]) -> [String] {
        lines.map { "\($0.id) \($0.speaker ?? "-") \($0.speakerName ?? "-")" }
    }

    /// Lines carry their voice; a voice that gives its name is renamed on the lines it already spoke; two voices
    /// found to be one move their lines; a line whose voice was not told stays without one; a relaunch reads the same.
    @MainActor func testLinesFollowTheirSpeakers() throws {
        let m = try model()
        try line(m, "t1", "Hi, I'm Atin.", "atin", "Atin")
        try line(m, "t2", "Good to meet you.", "s2", "Speaker 2")
        try line(m, "t3", "Someone coughs.")
        XCTAssertEqual(said(m.lines), ["t1 atin Atin", "t2 s2 Speaker 2", "t3 - -"])

        try speakers(m, "e1", names: ["atin": "Atin", "s2": "Mara Quillfeather"])
        try line(m, "t4", "I'm Mara Quillfeather.", "s2", "Mara Quillfeather")
        try line(m, "t5", "And what do you study?", "s3", "Speaker 3")
        XCTAssertEqual(said(m.lines), ["t1 atin Atin", "t2 s2 Mara Quillfeather", "t3 - -",
                                      "t4 s2 Mara Quillfeather", "t5 s3 Speaker 3"])

        try speakers(m, "e2", names: ["atin": "Atin", "s2": "Mara Quillfeather"], lines: ["t5": "atin"])
        let after = ["t1 atin Atin", "t2 s2 Mara Quillfeather", "t3 - -", "t4 s2 Mara Quillfeather", "t5 atin Atin"]
        XCTAssertEqual(said(m.lines), after)
        XCTAssertEqual(said(LocalSession.lines(of: session)), after, "a relaunch would not show the same speakers")
        XCTAssertEqual(LocalSession.lines(of: session).map(\.text), m.lines.map(\.text))

        // The same event again (a history replayed after a reconnect) changes nothing.
        try speakers(m, "e2", names: ["atin": "Atin", "s2": "Mara Quillfeather"], lines: ["t5": "atin"])
        XCTAssertEqual(said(m.lines), after)
    }

    /// A phone that was away when a voice gave its name and two voices turned out to be one is told where the voices
    /// stand when it resumes (`why: "resumed"`, every correction at once): the lines it kept end as the events would
    /// have left them, a second resume changes nothing, and a relaunch reads the same.
    @MainActor func testAResumeTellsWhereTheVoicesStand() throws {
        let m = try model()
        try line(m, "t1", "Hi, I'm Atin.", "atin", "Atin")
        try line(m, "t2", "Good to meet you.", "s2", "Speaker 2")
        try line(m, "t3", "Someone coughs.")
        try line(m, "t4", "And what do you study?", "s3", "Speaker 3")
        let after = ["t1 atin Atin", "t2 s2 Mara Quillfeather", "t3 - -", "t4 atin Atin"]
        for resume in 1...2 {
            try speakers(m, "v\(resume)", names: ["atin": "Atin", "s2": "Mara Quillfeather"], lines: ["t4": "atin"],
                         why: "resumed")
            XCTAssertEqual(said(m.lines), after, "resume \(resume)")
            XCTAssertEqual(said(LocalSession.lines(of: session)), after, "a relaunch after resume \(resume)")
        }
        try line(m, "t5", "Shared memory.", "s2", "Mara Quillfeather")
        XCTAssertEqual(said(LocalSession.lines(of: session)), after + ["t5 s2 Mara Quillfeather"])
    }

    /// (0.8's rows, with W13 Diarization's on top) Over the first line of each stretch of one voice stands who spoke,
    /// his own voice as You. A line no voice was told for stands under Unsure when it follows one with a voice, and
    /// the next line with a voice is named again. Every line's value is its voice's name, and all of it follows
    /// `speakers` events, `apart` among them.
    @MainActor func testTheTranscriptSaysWhoSpoke() throws {
        let m = try model()
        try line(m, "t0", "A door closes.")
        try line(m, "t1", "So that is the whole idea.", "atin", "Atin")
        try line(m, "t2", "I only glance at it.", "atin", "Atin")
        try line(m, "t3", "And it knows who is talking?", "s2", "Speaker 2")
        try line(m, "t4", "Mm.")
        try line(m, "t5", "Hm.")
        try line(m, "t6", "Are you staying through Sunday?", "s2", "Speaker 2")
        func shown() -> [String] {
            m.transcriptRows.filter { $0.tag == nil }.sorted { $0.id < $1.id }.map {
                "\($0.id) \($0.speaker ?? "-")\($0.isAtin ? " (his)" : "")\($0.unsure ? " (unsure)" : "") | \($0.name ?? "-")"
            }
        }
        XCTAssertEqual(shown(), ["t0 - | -", "t1 You (his) | Atin", "t2 - | Atin", "t3 Speaker 2 | Speaker 2",
                                 "t4 Unsure (unsure) | -", "t5 - | -", "t6 Speaker 2 | Speaker 2"])
        try speakers(m, "e1", names: ["atin": "Atin", "s2": "Mara Quillfeather"])
        XCTAssertEqual(shown()[3], "t3 Mara Quillfeather | Mara Quillfeather")
        XCTAssertEqual(shown()[6], "t6 Mara Quillfeather | Mara Quillfeather")
        // The voice model and the voices' own words disagreed: the voice is back under its number.
        try speakers(m, "e2", names: ["atin": "Atin", "s2": "Speaker 2"], why: "apart")
        XCTAssertEqual(shown()[3], "t3 Speaker 2 | Speaker 2")
        XCTAssertEqual(said(LocalSession.lines(of: session))[3], "t3 s2 Speaker 2")
    }

    /// The transcript drawer with three voices, as the phone draws it.
    @MainActor func testShot() throws {
        let m = try model()
        let spoken: [(String, String?, String?)] = [
            ("So that is the whole idea: the phone listens, and the cards come to me.", "atin", "Atin"),
            ("I only glance at it when something is worth it.", "atin", "Atin"),
            ("And it knows who is talking?", "s2", "Speaker 2"),
            ("It knows my voice. Everyone else is a number until they say who they are.", "atin", "Atin"),
            ("Well, I'm Mara Quillfeather. I work on shared memory.", "s2", "Mara Quillfeather"),
            ("Then you two should talk about the afternoon panel.", "s3", "Speaker 3"),
            ("Mm.", nil, nil),
            ("Gladly. Are you staying through Sunday?", "s2", "Mara Quillfeather"),
            ("Through Sunday, yes.", "atin", "Atin"),
        ]
        for (i, row) in spoken.enumerated() {
            if i == 4 { try speakers(m, "e1", names: ["atin": "Atin", "s2": "Mara Quillfeather"]) }
            try line(m, "t\(i + 1)", row.0, row.1, row.2)
        }
        let size = CGSize(width: 402, height: 778)
        let view = ZStack {
            Theme.surface.ignoresSafeArea()
            TranscriptDrawer(model: m)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
        let controller = UIHostingController(rootView: AnyView(view.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        RunLoop.current.run(until: Date().addingTimeInterval(0.6))
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("w13-transcript.png"))
        window.isHidden = true
        XCTAssertEqual(m.lines.count, spoken.count)
        XCTAssertEqual(m.lines[2].speakerName, "Mara Quillfeather")
    }
}
