import SwiftUI
import UIKit
import XCTest

/// (w15) The conference's rules on the phone: the bundled phrase list hears every example the server's list says it
/// must and none it must not (the same file, read by ICU here and Python's re there); the watch hears a request split
/// across results; *(Atin, Dec 3, 9:16 AM)* an ask from a `no_ais_ask` event, what its card says and what its answers
/// carry; the leave's state from his LEAVE's `ai_out` echo, and when BACK ON THE RECORD asks first; and the hearing
/// band's faces and the ask card, drawn to `/tmp/familiar-shots/w15-*.png` for a person to look at. Run:
/// `ios/probe.py W15Probes` on Atlas.
@MainActor
final class W15Probes: XCTestCase {
    private struct Examples: Decodable {
        struct Lists: Decodable {
            let leave: [String]
            let stay: [String]
        }

        let examples: Lists
    }

    private func examples() throws -> Examples.Lists {
        let bundle = Bundle(for: W15Probes.self)
        let url = try XCTUnwrap(bundle.url(forResource: "no_ais", withExtension: "json"), "no_ais.json is not bundled")
        return try JSONDecoder().decode(Examples.self, from: Data(contentsOf: url)).examples
    }

    func testPhrasesHearTheExamples() throws {
        let phrases = NoAIsPhrases.shared
        let lists = try examples()
        XCTAssertGreaterThan(phrases.patterns.count, 5, "the bundled list did not load; the fallback stands in")
        for text in lists.leave {
            XCTAssertNotNil(phrases.heard(text), "must leave on: \(text)")
        }
        for text in lists.stay {
            XCTAssertNil(phrases.heard(text), "must stay on: \(text) (heard \(phrases.heard(text) ?? ""))")
        }
        // (review) As the server's `rules.normalize`: a line with words starts with the clause mark `xx`.
        XCTAssertEqual(phrases.normalized("No A.I.s, please!"), "xx no ais please")
        XCTAssertEqual(phrases.normalized("an AI-free  session."), "xx an ai free session")
    }

    /// (review) Only final results act; a request split across final results is heard; the words already heard are
    /// not heard again from the tail alone. Built on the bundled list's own shortest example, so a new list keeps it.
    func testWatchHearsAcrossResults() throws {
        let request = try XCTUnwrap(try examples().leave.min { $0.count < $1.count }, "no example to leave on")
        var watch = NoAIsWatch()
        XCTAssertNil(watch.read(request, final: false), "a volatile result acted: \(request)")
        XCTAssertEqual(watch.tail, "", "a volatile result moved the tail")
        XCTAssertNotNil(watch.read(request, final: true), "the final result did not act: \(request)")
        XCTAssertNil(watch.read(" Thank you all for coming.", final: true), "the tail alone was heard again")
        watch.clear()
        XCTAssertNil(watch.read(" welcome back", final: false))

        let words = request.split(separator: " ")
        let cut = max(1, words.count / 2)
        var split = NoAIsWatch()
        let first = split.read(words[..<cut].joined(separator: " "), final: true)
        let second = split.read(words[cut...].joined(separator: " "), final: true)
        XCTAssertTrue(first != nil || second != nil, "a request split across two final results was not heard")

        // (review) The words heard are said as the server says them: no clause marks, whatever the sentence ends.
        for line in try examples().leave {
            let heard = try XCTUnwrap(NoAIsPhrases.shared.heard("Thank you. " + line), "not heard: \(line)")
            XCTAssertFalse(heard.split(separator: " ").contains("xx"), "a clause mark in the words heard: \(heard)")
        }
        XCTAssertEqual(NoAIsWatch.tailWords, 12, "the tail is not the server's TAIL_WORDS")
    }

    /// The leave from an `ai_out` event (the slim seam: no `excluded_from`, nothing sealed), and when BACK ON THE
    /// RECORD asks first: before the talk's `until`, never with no talk known or after it, and while the leave itself is
    /// not yet known (a reconnect's reason before its `ai_out`).
    func testLeaveFromEvent() throws {
        let event: [String: Any] = ["type": "event", "kind": "ai_out", "at": "2026-12-04T10:42:05.000-08:00",
                                    "requested_at": "2026-12-04T10:42:03.000-08:00", "reason": "no_ais", "by": "server",
                                    "heard": "no ais", "samples": 160_000,
                                    "talk": ["title": "Forest memory", "stage": "Stage 2",
                                             "starts_at": "2026-12-04T10:30:00-08:00",
                                             "ends_at": "2026-12-04T11:00:00-08:00",
                                             "until": "2026-12-04T11:00:00-08:00"]]
        let leave = try XCTUnwrap(NoAIsLeave.from(event: event, known: nil))
        XCTAssertEqual(leave.by, "server")
        // (Atin, Dec 3, 9:16 AM) He left at his LEAVE (the event); the request was made before it.
        XCTAssertEqual(leave.left_at, "2026-12-04T10:42:05.000-08:00", "the leave's time is not the event's")
        XCTAssertEqual(leave.asked_at, "2026-12-04T10:42:03.000-08:00", "the request's time is not kept")
        XCTAssertEqual(leave.heard, "no ais")
        let until = try XCTUnwrap(Clock.parse("2026-12-04T11:00:00-08:00"))
        XCTAssertTrue(leave.asksFirst(at: until.addingTimeInterval(-1)), "before the talk's end the key must ask")
        XCTAssertFalse(leave.asksFirst(at: until), "after the talk's end the key must not ask")
        // The phone's own leave keeps its time; with no talk known, the key never asks.
        let mine = NoAIsLeave(left_at: "2026-12-04T10:41:58.000-08:00", heard: "no ais", by: "phone")
        var bare = event
        bare["talk"] = NSNull()
        let merged = try XCTUnwrap(NoAIsLeave.from(event: bare, known: mine))
        XCTAssertEqual(merged.left_at, mine.left_at)
        XCTAssertNil(merged.until)
        XCTAssertFalse(merged.asksFirst(at: until.addingTimeInterval(-3600)), "no talk known: the key must not ask")
        // A reconnect's reason before its leave: no time made up, and the key asks until the leave comes.
        XCTAssertTrue(NoAIsLeave(by: "server").asksFirst(at: Date()))
        XCTAssertNil(NoAIsLeave.from(event: ["kind": "ai_out", "at": "2026-12-04T10:42:05.000-08:00"], known: nil))

        // (review of 49b7993, R8) An echo is a leave's own only when it carries the request time that leave sent, in
        // any offset; with none, its `by` and words; a leave not yet known takes any; a plain pause is no leave's.
        let sent = NoAIsLeave(left_at: "2026-12-04T10:42:06.000-08:00", heard: "no ais", by: "server",
                              asked_at: "2026-12-04T10:42:03.000-08:00")
        XCTAssertTrue(sent.matches(event: event))
        var utc = event
        utc["requested_at"] = "2026-12-04T18:42:03.000+00:00"
        XCTAssertTrue(sent.matches(event: utc), "the same request time in UTC")
        var earlier = event
        earlier["requested_at"] = "2026-12-04T10:40:00.000-08:00"
        XCTAssertFalse(sent.matches(event: earlier), "an earlier leave's echo")
        var timeless = event
        timeless["requested_at"] = nil
        XCTAssertTrue(sent.matches(event: timeless), "no request time: the same `by` and words")
        timeless["heard"] = "please turn off your ai agents"
        XCTAssertFalse(sent.matches(event: timeless), "no request time, other words")
        XCTAssertTrue(NoAIsLeave(by: "server").matches(event: earlier), "a leave not yet known takes any echo")
        XCTAssertFalse(sent.matches(event: ["kind": "ai_out", "requested_at": "2026-12-04T10:42:03.000-08:00"]),
                       "a plain pause's echo")
    }

    /// *(Atin, Dec 3, 9:16 AM)* A `no_ais_ask` event as the phone reads it: by the server (the words, the request's
    /// time), by the schedule (the talk, no words: `at` is when the ask came); what the card says; what LEAVE and STAY
    /// carry (`by`, `heard`, `at`); LEAVE's reason (the talk's end, for BACK ON THE RECORD's question); and the card
    /// kept in the feed's JSON comes back as it was.
    func testAskFromEvent() throws {
        let talk: [String: Any] = ["title": "Forest memory", "stage": "Stage 2",
                                   "starts_at": "2026-12-04T10:30:00-08:00", "ends_at": "2026-12-04T11:00:00-08:00",
                                   "until": "2026-12-04T11:00:00-08:00"]
        let heard = try XCTUnwrap(NoAIsAsk.from(event: [
            "type": "event", "kind": "no_ais_ask", "at": "2026-12-04T10:42:05.000-08:00", "by": "server",
            "heard": "no ais in this session please", "requested_at": "2026-12-04T10:42:03.000-08:00", "talk": talk,
            "id": "e41"]))
        XCTAssertEqual(heard.by, "server")
        XCTAssertEqual(heard.event_id, "e41", "the server's id for the ask")
        XCTAssertTrue(heard.bySpeech)
        XCTAssertEqual(heard.at, "2026-12-04T10:42:03.000-08:00", "`at` is the request's time")
        XCTAssertEqual(heard.text, "“no AIs in this session please”", "the words heard, in quotes")
        XCTAssertTrue(heard.line.hasPrefix("HEARD IN THE TRANSCRIPT · STAGE 2 · UNTIL "), heard.line)
        // (W12 Settings, 10:43 AM) three stages or more read ALL STAGES, as the Schedule does; two stay as written.
        var everywhere = heard
        everywhere.by = "schedule"
        everywhere.talk?.stage = "Stage 1, Stage 2, Stage 3"
        XCTAssertTrue(everywhere.line.hasPrefix("NO AIS ON THE SCHEDULE · ALL STAGES · UNTIL "), everywhere.line)
        everywhere.talk?.stage = "Stage 1, Stage 2"
        XCTAssertTrue(everywhere.line.hasPrefix("NO AIS ON THE SCHEDULE · STAGE 1, STAGE 2 · UNTIL "), everywhere.line)
        XCTAssertEqual(heard.fields, ["by": "server", "heard": "no ais in this session please",
                                      "at": "2026-12-04T10:42:03.000-08:00"])
        var left = heard
        left.answer = .left
        left.answered_at = "2026-12-04T10:42:07.000-08:00"
        XCTAssertEqual(left.leave, NoAIsLeave(left_at: "2026-12-04T10:42:07.000-08:00",
                                              until: "2026-12-04T11:00:00-08:00",
                                              heard: "no ais in this session please", by: "server",
                                              asked_at: "2026-12-04T10:42:03.000-08:00"),
                       "LEAVE's reason: left at his answer, asked at the request")
        let before = try XCTUnwrap(Clock.parse("2026-12-04T10:59:00-08:00"))
        XCTAssertTrue(heard.leave.asksFirst(at: before), "before the talk's end BACK ON THE RECORD must ask")

        let schedule = try XCTUnwrap(NoAIsAsk.from(event: [
            "type": "event", "kind": "no_ais_ask", "at": "2026-12-04T10:30:12.000-08:00", "by": "schedule",
            "talk": talk]))
        XCTAssertFalse(schedule.bySpeech)
        XCTAssertNil(schedule.heard)
        XCTAssertEqual(schedule.at, "2026-12-04T10:30:12.000-08:00", "no request time: when the ask came")
        XCTAssertEqual(schedule.text, "Forest memory", "the talk's title")
        XCTAssertEqual(schedule.fields, ["by": "schedule", "at": "2026-12-04T10:30:12.000-08:00"])
        XCTAssertNil(NoAIsAsk.from(event: ["type": "event", "kind": "ai_out", "by": "server"]))

        // (review of 49b7993, R6 and R7) The same request by when it was made, in any offset; the schedule's by its talk.
        var later = heard
        later.event_id = "e43"   // another of the server's asks: by its time
        later.at = "2026-12-04T18:42:50.000+00:00"
        XCTAssertTrue(later.isSameRequest(as: heard), "47 s apart, written in UTC: the same request")
        later.at = "2026-12-04T18:43:05.000+00:00"
        XCTAssertFalse(later.isSameRequest(as: heard), "62 s apart: another request")
        XCTAssertFalse(schedule.isSameRequest(as: heard), "a schedule ask is never a speech ask's request")
        var replayed = schedule
        replayed.at = "2026-12-04T10:44:00.000-08:00"
        XCTAssertTrue(replayed.isSameRequest(as: schedule), "no ids (an older server): the same talk's ask, again")
        replayed.talk?.starts_at = "2026-12-04T11:00:00-08:00"
        XCTAssertFalse(replayed.isSameRequest(as: schedule), "another talk's ask")
        // The server's id (coordinator, from the server seat, 11:40 AM): its replay is the same ask whatever it says;
        // a schedule ask with a new id is a new ask, the same talk's included (raised again after his pause closed it);
        // the phone's own ask and the server's of one request have different ids and are one request by their time.
        var asked = schedule
        asked.event_id = "e7"
        var again = asked
        again.at = "2026-12-04T10:50:00.000-08:00"
        XCTAssertTrue(again.isSameRequest(as: asked), "the server's replay of its ask (the same `id`)")
        again.event_id = "e9"
        XCTAssertFalse(again.isSameRequest(as: asked), "the same talk's ask raised again, with a new id")
        var mine = heard
        mine.by = "phone"
        mine.event_id = nil
        mine.at = "2026-12-04T10:42:01.000-08:00"
        XCTAssertTrue(heard.isSameRequest(as: mine), "the server heard what the phone heard: one request")
        var other = heard
        other.event_id = "e42"
        other.at = "2026-12-04T10:44:00.000-08:00"
        XCTAssertFalse(other.isSameRequest(as: heard), "another of the server's asks, two minutes on")

        var answered = heard
        answered.answer = .stayed
        answered.answered_at = "2026-12-04T10:42:09.000-08:00"
        XCTAssertTrue(answered.answerLine.hasPrefix("STAYED · "), answered.answerLine)
        let kept = answered.message(id: "ask1", emittedAt: Date())
        XCTAssertEqual(kept["kind"] as? String, NoAIsAsk.kind)
        XCTAssertEqual(NoAIsAsk.stored(kept["ask"]), answered, "the card kept in the feed did not come back as it was")
        XCTAssertTrue(AppModel.isLocal("ask1"), "an ask card is the phone's own: never rated, never reported rendered")
    }

    // MARK: the band's faces

    private let size = CGSize(width: 402, height: 778)
    private let out = URL(fileURLWithPath: "/tmp/familiar-shots")
    private let now = Date()

    private func shoot(_ name: String, _ view: some View) throws {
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
        let data = try XCTUnwrap(image.pngData())
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try data.write(to: out.appendingPathComponent("\(name).png"))
        window.isHidden = true
    }

    private func live(_ configure: (AppModel) -> Void) -> some View {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.badge = false
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = now.addingTimeInterval(-600)
        model.sessionID = "2026-12-04T10-02-11"
        configure(model)
        return ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
    }

    /// The feed's newest card alone, as the feed draws it: a hostless render does not honour the feed's scroll
    /// position, so the live screen would show its listening page instead (the UI check's `--shots` show it in place).
    private func newestCard(_ configure: (AppModel) -> Void) -> some View {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.badge = false
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = now.addingTimeInterval(-600)
        model.sessionID = "2026-12-04T10-02-11"
        configure(model)
        return ZStack(alignment: .top) {
            Theme.surface.ignoresSafeArea()
            if let entry = model.feed.first {
                FeedCard(entry: entry, model: model).padding(.horizontal, 12).padding(.top, 12)
            }
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
    }

    private func lines(_ texts: [String]) -> [TranscriptLine] {
        texts.enumerated().map { (i: Int, text: String) -> TranscriptLine in
            TranscriptLine(id: "t\(i + 1)", text: text, audioStart: Double(i * 5), audioEnd: Double(i * 5 + 4),
                           emittedAt: now.addingTimeInterval(Double(i * 5 - 60)))
        }
    }

    private func left(_ m: AppModel, asking: Bool) {
        m.onRecord = false
        m.offSince = now.addingTimeInterval(-90)
        m.noAIs = NoAIsLeave(left_at: Clock.stamp(now.addingTimeInterval(-90)),
                             until: Clock.stamp(now.addingTimeInterval(1200)), heard: "no ais", by: "phone")
        m.askingBack = asking
    }

    func testRulesShots() throws {
        let heard = ["Welcome back, everyone, to the afternoon session on collective intelligence.",
                     "Our next speaker works on fungal networks under old forests.",
                     "Before we start, I'd ask that this session be held without AIs."]
        try shoot("w15-1-agent-line", live { $0.lines = lines(heard) })
        try shoot("w15-2-agent-line-hint", live { _ in })
        try shoot("w15-3-phosphor", live { m in
            m.agent = .phosphor
            m.lines = lines(heard)
        })
        // (the Familiar Captain, Dec 3, 8:29 AM) One key back, BACK ON THE RECORD, beside the time it left.
        try shoot("w15-4-no-ais", live { m in left(m, asking: false) })
        try shoot("w15-5-no-ais-unknown-time", live { m in
            left(m, asking: false)
            m.noAIs?.left_at = nil
        })
        try shoot("w15-6-no-ais-ask", live { m in left(m, asking: true) })
        try shoot("w15-7-own-pause", live { m in
            m.lines = lines(heard)
            m.onRecord = false
            m.offSince = now.addingTimeInterval(-30)
        })
        try shoot("w15-8-badge-gate", live { $0.badgeGate = true })
        // (Atin, Dec 3, 9:16 AM) The ask card (alone: see `newestCard`): open, answered LEFT, answered STAYED, a talk
        // the schedule marks; and LEAVE? · CLOSE in a page's bar and the Menu's header while it waits.
        let phone = NoAIsAsk(by: "phone", heard: "no ais in this session please", at: Clock.stamp(now))
        try shoot("w15-9-ask-open", newestCard { m in m.noAIsAsked(phone) })
        try shoot("w15-10-ask-left", newestCard { m in
            m.noAIsAsked(phone)
            m.feedMovedAt = nil
            m.leaveForAsk("ask1")
        })
        try shoot("w15-11-ask-stayed", newestCard { m in
            m.noAIsAsked(phone)
            m.feedMovedAt = nil
            m.stayForAsk("ask1")
        })
        let talk = NoAIsAsk.Talk(title: "Forest memory", stage: "Stage 2",
                                 starts_at: Clock.stamp(now.addingTimeInterval(-30)),
                                 ends_at: Clock.stamp(now.addingTimeInterval(1770)),
                                 until: Clock.stamp(now.addingTimeInterval(1770)))
        try shoot("w15-12-ask-schedule", newestCard { m in
            m.noAIsAsked(NoAIsAsk(by: "schedule", at: Clock.stamp(now), talk: talk))
        })
        try shoot("w15-13-ask-under-page", live { m in
            m.received(Data(#"{"type":"card","id":"m1","kind":"comment","text":"Fungal threads carry memory."}"#.utf8))
            m.openPage("m1")
            m.noAIsAsked(phone)
        })
        try shoot("w15-14-ask-under-menu", live { m in
            m.noAIsAsked(phone)
            m.drawer = .menu
        })
        // (the Familiar Captain, Dec 3, 9:52 AM) The one line of why before the system's question about notifications.
        try shoot("w15-15-notify-gate", live { $0.notifyGate = true })
        // (review of 49b7993, R9) Moved back to an older card when the ask came: LATEST reads LEAVE? in the accent.
        try shoot("w15-16-latest-leave", live { m in
            m.received(Data(#"{"type":"card","id":"m1","kind":"comment","text":"Fungal threads carry memory."}"#.utf8))
            m.received(Data(#"{"type":"card","id":"m2","kind":"comment","text":"Regeneration as recall."}"#.utf8))
            m.feedRested("m1")
            m.noAIsAsked(phone)
        })
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasPrefix("w15-") }
        XCTAssertGreaterThanOrEqual(names.count, 16, "drew \(names.sorted())")
    }
}
