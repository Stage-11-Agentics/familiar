import SwiftUI
import UIKit
import XCTest

/// Renders the screens Atin's Nov 30 feedback reshaped, with made-up data, to PNG files for a person to look at:
/// `/tmp/familiar-shots/<name>.png` on the machine running the simulator (an iPhone 17 Pro's 402 x 778 pt inside its
/// safe area, at 3x). Asserts only that each screen drew something. Run: `ios/probe.py ScreenProbes` on Atlas.
@MainActor
final class ScreenProbes: XCTestCase {
    private let size = CGSize(width: 402, height: 778)
    private let out = URL(fileURLWithPath: "/tmp/familiar-shots")
    private let now = Date()

    private func shoot(_ name: String, _ view: some View, contrast: Bool = false, height: CGFloat? = nil) throws {
        let size = CGSize(width: self.size.width, height: height ?? self.size.height)
        let controller = UIHostingController(rootView: AnyView(view.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []     // `size` is already the safe area: none of it is taken again
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        if contrast { window.traitOverrides.accessibilityContrast = .high }
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        RunLoop.current.run(until: Date().addingTimeInterval(0.6))
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        // A hostless bundle has no screen to snapshot, so the layer tree is drawn directly.
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        let data = try XCTUnwrap(image.pngData())
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try data.write(to: out.appendingPathComponent("\(name).png"))
        let renderer = ImageRenderer(content: AnyView(view.frame(width: size.width, height: size.height)
            .environment(\.colorScheme, .dark)))
        renderer.scale = 3
        if let other = renderer.uiImage?.pngData() {
            try other.write(to: out.appendingPathComponent("\(name)-ir.png"))
        }
        window.isHidden = true
    }

    /// The app's root as FamiliarApp.swift draws it (that file is not in the probes).
    private func screen(_ model: AppModel) -> some View {
        ZStack {
            Theme.surface.ignoresSafeArea()
            switch model.screen {
            case .start: StartView(model: model)
            case .consent: ConsentView(model: model)
            case .live: LiveView(model: model)
            case .leftOpen: LeftOpenView(model: model)
            }
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
    }

    private func live(_ configure: (AppModel) -> Void) -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = now.addingTimeInterval(-600)
        model.sessionID = "2026-11-30T19-02-11"
        model.spend = 0.0123
        configure(model)
        return model
    }

    private func lines(_ texts: [String]) -> [TranscriptLine] {
        texts.enumerated().map { (i: Int, text: String) -> TranscriptLine in
            TranscriptLine(id: "t\(i + 1)", text: text, audioStart: Double(i * 5), audioEnd: Double(i * 5 + 4),
                           emittedAt: now.addingTimeInterval(Double(i * 5 - 60)))
        }
    }

    private let heard = [
        "Welcome back, everyone, to the afternoon session on collective intelligence.",
        "Our next speaker works on fungal networks under old forests.",
        "I hope to meet Marlow Prentice while we are here this week.",
        "The question is whether a forest keeps a memory of the trees it has lost.",
        "And if it does, could we plant into that memory on purpose?",
    ]

    private func person(_ slug: String, _ name: String, _ line: String) -> Card {
        Card(id: "c-\(slug)", kind: "person", text: "", emittedAt: now,
             person: Person(slug: slug, name: name, oneLine: line, lookFor: "Grey jacket, by the left aisle",
                            openers: [], photo: nil),
             photoURL: nil)
    }

    /// A speaker's card as the server sends it (w6), with invented words of a full card's length, and a drawn photo.
    private func speaker(_ m: AppModel, talk: Talk?, photo: Bool) -> Card {
        let slug = "imre-castellanos"
        let card = Card(id: "c-\(slug)", kind: "person", text: "", emittedAt: now,
                        person: Person(slug: slug, name: "Imre Castellanos",
                                       oneLine: "Engineer who builds small tide gauges for fishing harbours, and "
                                           + "writes the software that turns their readings into a weekly chart.",
                                       lookFor: "Tall, grey wool scarf", openers: [
                                           "What does a harbour master do differently once a gauge is on the wall, "
                                               + "and how long does it take before they stop checking it by eye?",
                                           "If a gauge cost half as much, which harbours would buy one first, and "
                                               + "what would they want it to measure next?",
                                       ], photo: photo ? "photos/imre-1.jpg" : nil,
                                       speaking: "Sat 1:30–2:00 PM, Stage 1", talks: talk.map { [$0] } ?? []),
                        photoURL: photo ? URL(string: "http://127.0.0.1/people/\(slug)/photo") : nil)
        if photo {
            let image = UIGraphicsImageRenderer(size: CGSize(width: 96, height: 96)).image { ctx in
                UIColor(white: 0.32, alpha: 1).setFill()
                ctx.fill(CGRect(x: 0, y: 0, width: 96, height: 96))
                UIColor(white: 0.55, alpha: 1).setFill()
                ctx.cgContext.fillEllipse(in: CGRect(x: 30, y: 16, width: 36, height: 40))
                ctx.cgContext.fillEllipse(in: CGRect(x: 14, y: 62, width: 68, height: 60))
            }
            m.photos[card.id] = .drawn(image)
        }
        return card
    }

    private func requests() -> [ListenerRequest] {
        var r1 = ListenerRequest(id: "r1", startedAt: now.addingTimeInterval(-40), trigger: "pause")
        r1.finish(["outcome": "card", "card_id": "c7",
                   "calls": [["model": "claude-haiku-5-5", "usd": 0.00012, "latency_s": 0.84],
                             ["model": "claude-opus-5-5", "usd": 0.0031, "latency_s": 2.4]]],
                  at: now.addingTimeInterval(-36.8))
        var r2 = ListenerRequest(id: "r2", startedAt: now.addingTimeInterval(-20), trigger: "pause")
        r2.finish(["outcome": "held", "held": "card_gap",
                   "calls": [["model": "claude-haiku-5-5", "usd": 0.0001, "latency_s": 0.71]]],
                  at: now.addingTimeInterval(-19.2))
        var r3 = ListenerRequest(id: "r3", startedAt: now.addingTimeInterval(-12), trigger: "say")
        r3.finish(["outcome": "pass", "calls": [["model": "claude-haiku-5-5", "usd": 0.0001, "latency_s": 0.65]]],
                  at: now.addingTimeInterval(-11.3))
        let r4 = ListenerRequest(id: "r4", startedAt: now.addingTimeInterval(-3), trigger: "pause")
        return [r4, r3, r2, r1]
    }

    func testShots() throws {
        try shoot("1-start", screen(live { $0.screen = .start }))
        try shoot("2-live-hint", screen(live { _ in }))
        try shoot("3-live-card", screen(live { m in
            m.lines = lines(heard)
            m.cards = [Card(id: "c7", kind: "question", text: "Ask how a fungus would know a tree was felled, not just sick, before it rots.",
                            emittedAt: now.addingTimeInterval(-30), person: nil, photoURL: nil)]
            m.surfaced = "c7"
            m.feedback = ["c7": .excellent]
            m.requests = requests()
        }))
        try shoot("4-live-off", screen(live { m in
            m.lines = lines(heard)
            m.onRecord = false
            m.offSince = now.addingTimeInterval(-83)
        }))
        try shoot("5-live-tech", LiveView(model: live { m in
            m.lines = lines(heard)
            m.requests = requests()
            m.rawEvents = [
                RawEvent(id: 3, type: "listener", text: #"{"type":"listener","id":"r4","state":"thinking","trigger":"pause"}"#, at: now),
                RawEvent(id: 2, type: "status", text: #"{"type":"status","mode":"casual","spend_usd":0.0123,"ai_out":false}"#, at: now, count: 14),
                RawEvent(id: 1, type: "transcript", text: #"{"type":"transcript","id":"t5","text":"And if they do, what does it mean"}"#, at: now),
            ]
        }, drawer: .tech).background(Theme.surface).foregroundStyle(Theme.text).monospacedDigit().environment(\.still, true))
        try shoot("6-live-proposal-said", screen(live { m in
            m.lines = lines(heard)
            m.proposals = [Proposal(id: "p3", agent: "gregorovich", text: "Can I add one thing about memory in tissue?",
                                    emittedAt: now, expiresAt: now.addingTimeInterval(52), answer: nil)]
            m.cards = [Card(id: "p2", kind: "said", text: "Varga's lab showed soil fungi move water between trees they never touch, not only their own.",
                            emittedAt: now, person: nil, photoURL: nil, agent: .gregorovich, speech: .speaking)]
            m.surfaced = "p2"
        }))
        try shoot("7-live-people", screen(live { m in
            m.lines = lines(heard)
            var varga = person("ronan-varga", "Ronan Varga", "Soil fungi and forest recovery.")
            varga.heardAs = "Ronan Varka"
            let people = [varga,
                          person("ada-quill", "Ada Quillfeather", "Swarm robotics at the edge."),
                          person("bram-oy", "Bram Oyelaran", "Collective decision making in ants."),
                          person("lena-ko", "Lena Kovač", "Morphogenetic computation.")]
            m.cards = people
            m.surfaced = people[3].id
        }))
        try shoot("8-live-two-cards", screen(live { m in
            m.lines = lines(heard)
            m.cards = [Card(id: "c1", kind: "comment", text: "This echoes what you said about memory in the Hearth notes last spring.",
                            emittedAt: now.addingTimeInterval(-90), person: nil, photoURL: nil),
                       Card(id: "c2", kind: "question", text: "Ask whether the pattern memory survives a second cut.",
                            emittedAt: now, person: nil, photoURL: nil)]
            m.surfaced = "c2"
        }))
        try shoot("12-live-person", screen(live { m in
            m.lines = lines(heard)
            let talk = Talk(startsAt: now.addingTimeInterval(86_400 * 4 + 3_600), endsAt: nil, stage: "Stage 1",
                            title: "The cost of a tide gauge")
            let card = speaker(m, talk: talk, photo: true)
            m.cards = [card]
            m.surfaced = card.id
        }))
        try shoot("13-live-person-now", screen(live { m in
            m.lines = lines(heard)
            let talk = Talk(startsAt: now.addingTimeInterval(-600), endsAt: now.addingTimeInterval(1_200),
                            stage: "Main hall (keynote)", title: "")
            let card = speaker(m, talk: talk, photo: true)
            m.cards = [card]
            m.surfaced = card.id
            m.feedback = [card.id: .excellent]
        }))
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasSuffix(".png") }
        XCTAssertGreaterThanOrEqual(names.count, 10, "drew \(names.sorted())")
    }

    /// The feedback and the record key (w6, seat W6 Controls): a card before any choice, liked for a reason, not liked
    /// for a reason; a proposal liked and a spoken line not; people shown together, each a row of thumbs and reasons;
    /// the record key on the record (RECORDING, the red dot) and off it (PAUSED, the pause mark).
    func testControlsShots() throws {
        let card = Card(id: "c7", kind: "question",
                        text: "Ask how a fungus would know a tree was felled, not just sick, before it rots.",
                        emittedAt: now.addingTimeInterval(-30), person: nil, photoURL: nil)
        func one(_ choice: Feedback?) -> AppModel {
            live { m in
                m.lines = lines(heard)
                m.cards = [card]
                m.surfaced = "c7"
                if let choice { m.feedback = ["c7": choice] }
            }
        }
        try shoot("w6-1-card-unrated", screen(one(nil)))
        try shoot("w6-2-card-like", screen(one(.like)))
        try shoot("w6-3-card-like-excellent", screen(one(.excellent)))
        try shoot("w6-4-card-dislike-wrong-time", screen(one(.wrongTime)))
        try shoot("w6-5-proposal-said", screen(live { m in
            m.lines = lines(heard)
            m.proposals = [Proposal(id: "p3", agent: "gregorovich", text: "Can I add one thing about memory in tissue?",
                                    emittedAt: now, expiresAt: now.addingTimeInterval(52), answer: nil)]
            m.cards = [Card(id: "p2", kind: "said", text: "Varga's lab showed soil fungi move water between trees they never touch, not only their own.",
                            emittedAt: now, person: nil, photoURL: nil, agent: .gregorovich, speech: .said)]
            m.surfaced = "p2"
            m.feedback = ["p3": .like, "p2": .tooTechnical]
        }))
        try shoot("w6-6-people", screen(live { m in
            m.lines = lines(heard)
            let people = [person("ronan-varga", "Ronan Varga", "Soil fungi and forest recovery."),
                          person("ada-quill", "Ada Quillfeather", "Swarm robotics at the edge."),
                          person("lena-ko", "Lena Kovač", "Morphogenetic computation.")]
            m.cards = people
            m.surfaced = people[2].id
            m.feedback = [people[0].id: .rightTime, people[1].id: .dislike]
        }))
        try shoot("w6-8-person-dislike", screen(live { m in
            m.lines = lines(heard)
            let talk = Talk(startsAt: now.addingTimeInterval(86_400 * 4 + 3_600), endsAt: nil, stage: "Stage 1",
                            title: "The cost of a tide gauge")
            let card = speaker(m, talk: talk, photo: true)
            m.cards = [card]
            m.surfaced = card.id
            m.feedback = [card.id: .tooTechnical]
        }))
        try shoot("w6-7-paused", screen(live { m in
            m.lines = lines(heard)
            m.cards = [card]
            m.surfaced = "c7"
            m.feedback = ["c7": .newToMe]
            m.onRecord = false
            m.offSince = now.addingTimeInterval(-83)
        }))
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasPrefix("w6-") }
        XCTAssertGreaterThanOrEqual(names.count, 8, "drew \(names.sorted())")
    }

    /// Off the record in stripes, and the day's recording time in the top-right (w7, seat W7 Chrome): on the record
    /// with a card; past ten hours with the thinking mark and STOP showing (the band still fits); paused, the time
    /// standing still; paused under Increase Contrast.
    func testChromeShots() throws {
        let card = Card(id: "c7", kind: "question",
                        text: "Ask how a fungus would know a tree was felled, not just sick, before it rots.",
                        emittedAt: now.addingTimeInterval(-30), person: nil, photoURL: nil)
        let day = Calendar.current.dateInterval(of: .day, for: now)!
        func one(off: Bool, recorded: TimeInterval) -> AppModel {
            live { m in
                m.lines = lines(heard)
                m.cards = [card]
                m.surfaced = "c7"
                m.feedback = ["c7": .newToMe]
                m.recorded = RecordedToday(day: day, others: recorded - 412, mine: 412)
                if off {
                    m.onRecord = false
                    m.offSince = now.addingTimeInterval(-83)
                }
            }
        }
        try shoot("w7-chrome-1-recording", screen(one(off: false, recorded: 2_832)))
        try shoot("w7-chrome-2-recording-ten-hours", screen(live { m in
            m.lines = lines(heard)
            m.requests = requests()
            m.cards = [Card(id: "p2", kind: "said", text: "Varga's lab showed soil fungi move water between trees they never touch.",
                            emittedAt: now, person: nil, photoURL: nil, agent: .gregorovich, speech: .speaking)]
            m.surfaced = "p2"
            m.recorded = RecordedToday(day: day, others: 35_000, mine: 1_723)
        }))
        try shoot("w7-chrome-3-paused", screen(one(off: true, recorded: 2_832)))
        try shoot("w7-chrome-4-paused-contrast", screen(one(off: true, recorded: 2_832)), contrast: true)
        try shoot("w7-chrome-5-paused-log", LiveView(model: one(off: true, recorded: 2_832), drawer: .transcript)
            .background(Theme.surface).foregroundStyle(Theme.text).monospacedDigit().environment(\.still, true))
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasPrefix("w7-chrome-") }
        XCTAssertGreaterThanOrEqual(names.count, 5, "drew \(names.sorted())")
    }

    /// The cards (w7, seat W7 Cards): the strip's mini cards (a person with a photo, one not coming, others by their
    /// text) and a person on the stage; the person in full, as it opens and whole (a tall screen); another card in
    /// full, with what was said before it; feedback choosing, sent, waiting for the link and refused.
    func testCardsShots() throws {
        let talk = Talk(startsAt: now.addingTimeInterval(86_400 * 4 + 3_600),
                        endsAt: now.addingTimeInterval(86_400 * 4 + 5_400), stage: "Stage 1",
                        title: "The cost of a tide gauge",
                        description: "What a small harbour can measure, what that costs, and how the numbers "
                            + "change when the parts get cheaper.", url: "https://example.org/talks/t-077")
        let question = Card(id: "c7", kind: "question",
                            text: "Ask how a fungus would know a tree was felled, not just sick, before it rots.",
                            emittedAt: now.addingTimeInterval(-30), person: nil, photoURL: nil)
        func detailed(_ m: AppModel, coming: Bool = true) -> Card {
            let base = speaker(m, talk: talk, photo: true)
            guard var person = base.person else { return base }
            person.listedAs = "Engineer, a harbour workshop"
            person.track = "Oceans"
            person.handles = "@zz_test_imre (X)"
            person.lately = "Has been testing a gauge that runs a whole winter on one battery, and writing up what "
                + "the harbours in the trial asked for next."
            person.siteProfile = SiteProfile(
                line: "Engineer, a harbour workshop",
                about: "Imre builds tide gauges and the software that reads them.\n\nImre likes instruments that a "
                    + "harbour can fix with the tools it already has.",
                links: ["https://example.org/imre", "https://example.com"], url: "https://example.org/attendees/a-901")
            if !coming {
                person.status = "not coming"
                person.statusNote = "The organisers: Imre can no longer come."
            }
            m.dossiers[person.slug] = .shown(section: "Who", paragraphs: [
                "Imre Castellanos is an engineer who builds small tide gauges and the software that charts "
                    + "their readings.",
                "The gauges are meant to be mended with ordinary tools, by the harbours that use them."])
            var card = Card(id: base.id, kind: "person", text: "", emittedAt: base.emittedAt, person: person,
                            photoURL: base.photoURL)
            card.heard = "mentioned"
            return card
        }
        func stage(_ card: (AppModel) -> Card, _ more: (AppModel, String) -> Void = { _, _ in }) -> AppModel {
            live { m in
                m.lines = lines(heard)
                let shown = card(m)
                m.cards = [shown]
                m.surfaced = shown.id
                more(m, shown.id)
            }
        }
        func send(_ state: FeedbackSend.State, _ verdict: Feedback, why: String = "") -> FeedbackSend {
            FeedbackSend(state: state, verdict: verdict, ref: "f1", until: now.addingTimeInterval(5), why: why)
        }
        try shoot("w7-1-mini-cards", screen(live { m in
            m.lines = lines(heard)
            var away = person("ronan-varga", "Ronan Varga", "Soil fungi and forest recovery.")
            away.read = true
            if var who = away.person {
                who.status = "not coming"
                away = Card(id: away.id, kind: "person", text: "", emittedAt: now.addingTimeInterval(-900),
                            person: who, photoURL: nil, read: true)
            }
            var asked = question
            asked.read = true
            let here = detailed(m)
            m.cards = [away, asked, here]
            m.surfaced = here.id
            m.feedback = ["c7": .excellent]
            m.sends = ["c7": send(.sent, .excellent)]
        }))
        try shoot("w7-11-people", screen(live { m in
            m.lines = lines(heard)
            let people = [person("ronan-varga", "Ronan Varga", "Soil fungi and forest recovery."),
                          person("ada-quill", "Ada Quillfeather", "Swarm robotics at the edge."),
                          person("lena-ko", "Lena Kovač", "Morphogenetic computation.")]
            m.cards = people
            m.surfaced = people[2].id
            m.feedback = [people[0].id: .rightTime, people[1].id: .dislike]
            m.sends = [people[0].id: send(.sent, .rightTime), people[1].id: send(.choosing, .dislike)]
        }))
        try shoot("w7-2-person-mini-not-coming", screen(stage({ m in
            var away = detailed(m, coming: false)
            away.heardAs = "Emre Castellanos"
            return away
        })))
        try shoot("w7-3-person-full", screen(stage({ detailed($0) }) { $0.page = $1 }))
        try shoot("w7-4-person-full-whole", screen(stage({ detailed($0, coming: false) }) { $0.page = $1 }),
                  height: 2_000)
        try shoot("w7-5-card-full", screen(stage({ _ in question }) { $0.page = $1 }))
        try shoot("w7-6-choosing", screen(stage({ _ in question }) { m, id in
            m.feedback = [id: .like]
            m.sends = [id: send(.choosing, .like)]
        }))
        try shoot("w7-7-sent", screen(stage({ detailed($0) }) { m, id in
            m.feedback = [id: .excellent]
            m.sends = [id: send(.sent, .excellent)]
        }))
        try shoot("w7-8-full-sent", screen(stage({ detailed($0) }) { m, id in
            m.feedback = [id: .excellent]
            m.sends = [id: send(.sent, .excellent)]
            m.page = id
        }))
        try shoot("w7-9-not-sent-no-link", screen(stage({ _ in question }) { m, id in
            m.feedback = [id: .tooBasic]
            m.sends = [id: send(.sending, .tooBasic)]
            m.link = .reconnecting
        }))
        try shoot("w7-10-refused", screen(stage({ _ in question }) { m, id in
            m.feedback = [id: .useful]
            m.sends = [id: send(.failed, .useful, why: "the server does not know this card")]
        }))
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasPrefix("w7-") }
        XCTAssertGreaterThanOrEqual(names.count, 10, "drew \(names.sorted())")
    }

    /// The phone's own words (w6): heard while said, in the newest slot under Atlas's last two lines; and the
    /// technical view's row for them, listening and, on a device without a model, unavailable.
    func testWordsShots() throws {
        func hearing(_ m: AppModel) {
            m.lines = lines(Array(heard.prefix(4)))
            m.wordsStarted(1)
            m.wordsReported(.status(.listening("on device · en_US")), run: 1)
            m.wordsReported(.result(WordsResult(words: [HeardWord(text: " And if they do,", start: 20.0, end: 21.4)],
                                                final: true, start: 20.0, end: 21.4)), run: 1)
            m.wordsReported(.result(WordsResult(words: SpeechWords.split(" what does it mean to rewrite", start: 21.4,
                                                                         end: 23.2),
                                                final: false, start: 21.4, end: 23.2)), run: 1)
        }
        try shoot("9-live-words", screen(live(hearing)))
        try shoot("10-live-words-tech", LiveView(model: live(hearing), drawer: .tech).background(Theme.surface)
            .foregroundStyle(Theme.text).monospacedDigit().environment(\.still, true))
        try shoot("11-live-no-words-tech", LiveView(model: live { m in
            m.lines = lines(heard)
            m.wordsStatus = .unavailable("no speech model on this device (SpeechTranscriber)")
        }, drawer: .tech).background(Theme.surface).foregroundStyle(Theme.text).monospacedDigit().environment(\.still, true))
    }
}
