import Network
import SwiftUI
import UIKit
import XCTest

/// (w16) My day on the Schedule (PROTOCOL.md, "The iPhone app", and "The programme" for `GET` and `POST /myday`): a
/// box at each row's right end, filled when the session is one of his picks. Against an HTTP server of the probe's
/// own on 127.0.0.1 (port 0) answering `/myday` as Familiar's `myday.menu` does (drops, then picks, each pick dropping
/// the picks it overlaps; 400 for a pick not in the programme; 404 with FAMILIAR_MYDAY_PHONE off), on the synthetic
/// programme of `Fixtures/w16-schedule/` at FAMILIAR_CLOCK's mid-afternoon (Sat Dec 5, 3:40 PM: 210 and 211 on now and
/// overlapping, 212 and 213 next, 207 To be announced, 209 ended). The list's content is read as ScheduleProbes read
/// it (`ScheduleListBody` hosted alone on the same model). Screens for the design keeper:
/// `/tmp/familiar-w16-myday-shots/<name>.png` on the machine running the simulator (1206 x 2334).
/// Run: `ios/probe.py MyDayProbes` on Atlas.
@MainActor
final class MyDayProbes: XCTestCase {
    private var room: URL!
    private var zone: TimeZone!

    private static let midAfternoon = "2026-12-05T15:40:00-08:00"
    private static let shots = URL(fileURLWithPath: "/tmp/familiar-w16-myday-shots")

    override func setUpWithError() throws {
        try super.setUpWithError()
        zone = NSTimeZone.default
        NSTimeZone.default = TimeZone(identifier: "America/Los_Angeles")!
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w16-myday-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: room, withIntermediateDirectories: true)
        // The programme is on the phone (no `/schedule` fetch); his day is the store under test.
        ScheduleStore.file = room.appendingPathComponent("schedule.json")
        ScheduleStore.fetching = false
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        MyDayStore.file = room.appendingPathComponent("myday.json")
        MyDayStore.fetching = true
        MyDayStore.drawsBeforeAnswer = true
        MyDayStore.timeout = 2
        MyDayStore.statusGap = 20
    }

    override func tearDown() {
        TalkClock.set(nil)
        ScheduleStore.file = nil
        ScheduleStore.fetching = !LaunchConfig.underTest
        MyDayStore.file = nil
        MyDayStore.fetching = !LaunchConfig.underTest
        MyDayStore.drawsBeforeAnswer = !LaunchConfig.underTest
        MyDayStore.timeout = 10
        MyDayStore.statusGap = 20
        if let zone { NSTimeZone.default = zone }
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: (a) a tap

    /// A tap fills the box at once (before the server answers: its answer is held 1.5 s), is on disk at once, and one
    /// POST goes with `{"pick": ["211"]}`; the answer is applied (his own item kept in the set and shown nowhere).
    func testATapFillsTheBoxAtOnceAndOnePostGoes() throws {
        let server = try MyDayServer(.on, programme: try Self.programme(), picks: ["own-1"])
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read: \(m.myDay.last)") { m.myDay.route == .on && !m.myDay.busy }
        XCTAssertEqual(server.asked.map(\.method), ["GET"])
        XCTAssertEqual(m.myDay.picked, ["own-1"], "a pick of his own is not kept")
        m.openSchedule()
        try until("opening the Schedule did not read his day") { !m.myDay.busy && server.asked.count == 2 }
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        let shown = boxes(in: list)
        XCTAssertEqual(shown.count, Self.saturday.count - 1, "every row but To be announced has a box: \(shown.keys.sorted())")
        XCTAssertEqual(shown.values.filter { $0 == "picked" }.count, 0, "his own item is shown on a row")
        let box = try XCTUnwrap(find("schedule.row.211.pick", in: list), "no box on 211")
        XCTAssertEqual(box.accessibilityLabel, "My day, \(Self.orchard)")
        XCTAssertEqual(box.accessibilityValue, "not picked")
        XCTAssertTrue(box.accessibilityTraits.contains(.button), "the box is not a button to VoiceOver")

        server.delayPosts(1.5)
        tap(box, "211", m)
        settle(0.3)
        XCTAssertTrue(m.myDay.picked.contains("211"), "the tap waited for the server")
        XCTAssertEqual(server.asked.filter { $0.method == "POST" }.count, 1, "no POST went at the tap")
        XCTAssertTrue(m.myDay.busy, "the server answered before the box was read: nothing proves it did not wait")
        XCTAssertEqual(find("schedule.row.211.pick", in: list)?.accessibilityValue, "picked", "the box did not fill at once")
        XCTAssertEqual(try Self.waitingOnDisk(), ["211"], "the tap is not on disk at once")

        try until("the POST was never answered: \(m.myDay.last)") { m.myDay.waiting.isEmpty && !m.myDay.busy }
        XCTAssertEqual(server.posts.count, 1, "more than one POST: \(server.asked.map(\.method))")
        XCTAssertEqual(server.posts.first.flatMap { Self.body($0) }, ["pick": ["211"]])
        XCTAssertEqual(server.picks, ["own-1", "211"])
        XCTAssertEqual(m.myDay.picked, ["own-1", "211"], "the answer was not applied")
        settle(0.2)
        XCTAssertEqual(boxes(in: list).filter { $0.value == "picked" }.map(\.key), ["211"])
        XCTAssertEqual(try Self.waitingOnDisk(), [], "what the server has still waits on disk")
    }

    // MARK: (b) overlap

    /// The rule (starts before the other ends and ends after the other starts; no end runs 30 minutes), then on the
    /// screen: 210 picked, a tap on 211 (they overlap) fills 211 and empties 210 at the same tap, before any answer,
    /// and no row moves or changes size; nothing goes while a POST is out; the server ends with 211 alone.
    func testAPickThatOverlapsEmptiesTheOtherBoxInPlace() throws {
        let p = try Self.programme()
        XCTAssertEqual(MyDayStore.overlapping("211", among: ["210", "209", "212", "own-1"], in: p.sessions), ["210"])
        XCTAssertEqual(MyDayStore.overlapping("217", among: ["216"], in: p.sessions), [],
                       "216 has no end: it runs 30 minutes, to 8:00 PM, when 217 starts")
        XCTAssertEqual(MyDayStore.overlapping("216", among: ["215"], in: p.sessions), [], "one ends as the other starts")
        let la = try XCTUnwrap(TimeZone(identifier: "America/Los_Angeles"))
        let late = ProgrammeSession(id: "x", startsAt: try XCTUnwrap(Clock.parse("2026-12-05T19:45:00-08:00")),
                                    endsAt: nil, stage: "Stage 3", title: "A Late One", zone: la)
        XCTAssertEqual(MyDayStore.overlapping("x", among: ["216", "217", "215"], in: p.sessions + [late]).sorted(),
                       ["216", "217"])
        XCTAssertTrue(MyDayStore.pickable(try XCTUnwrap(p.sessions.first { $0.id == "211" })))
        XCTAssertFalse(MyDayStore.pickable(try XCTUnwrap(p.sessions.first { $0.id == "207" })), "a tba row is pickable")
        let umbrella = ProgrammeSession(id: "u", startsAt: late.startsAt, endsAt: nil, stage: "", kind: "parallel",
                                        title: "An Umbrella", zone: la)
        XCTAssertFalse(MyDayStore.pickable(umbrella), "an umbrella is pickable: the server has no such item")

        let server = try MyDayServer(.on, programme: p, picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        let (screenWindow, _) = try host(m)
        defer { screenWindow.isHidden = true }
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        settle(0.4)
        let drawn = try XCTUnwrap(m.scheduleView.board)
        let draws = m.scheduleView.redraws
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        let order = rows(in: list)
        let before = frames(in: list)
        XCTAssertEqual(find("schedule.row.210.pick", in: list)?.accessibilityValue, "picked")
        XCTAssertEqual(find("schedule.row.211.pick", in: list)?.accessibilityValue, "not picked")

        // The answer held 2.5 s (room for a relaunch's read before it lands), inside the request's timeout.
        MyDayStore.timeout = 6
        server.delayPosts(2.5)
        tap(try XCTUnwrap(find("schedule.row.211.pick", in: list), "no box on 211"), "211", m)
        settle(0.3)
        XCTAssertTrue(m.myDay.busy, "the answer came before the screen was read")
        // 210's emptying is the pick's own, for the screen only (Merge's verifier on 6a66d1b0): one change waits, on
        // disk with its `empties`, and a relaunch reads it so.
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["211"], "a drop of 210 waits beside the pick")
        XCTAssertEqual(m.myDay.waiting.first?.empties, ["210"])
        let onDisk = try XCTUnwrap(try JSONSerialization.jsonObject(with: Data(contentsOf: try XCTUnwrap(MyDayStore.file)))
            as? [String: Any])
        let entries = onDisk["waiting"] as? [[String: Any]] ?? []
        XCTAssertEqual(entries.compactMap { $0["id"] as? String }, ["211"])
        XCTAssertEqual(entries.first?["empties"] as? [String], ["210"], "the pick's empties are not on disk")
        let next = model(server.url)
        XCTAssertEqual(next.myDay.picked, ["211"], "a relaunch shows 210 picked while 211's pick waits")
        XCTAssertEqual(next.myDay.waiting.first?.empties, ["210"])
        XCTAssertTrue(m.myDay.busy, "the answer came before the relaunch was read")
        XCTAssertEqual(find("schedule.row.211.pick", in: list)?.accessibilityValue, "picked", "211 did not fill at the tap")
        XCTAssertEqual(find("schedule.row.210.pick", in: list)?.accessibilityValue, "not picked",
                       "210 did not empty at the same tap")
        XCTAssertEqual(rows(in: list), order, "a row moved at the tap")
        XCTAssertEqual(frames(in: list), before, "something moved or changed size at the tap")
        XCTAssertEqual(m.scheduleView.board, drawn, "the tap drew the list again")
        XCTAssertEqual(m.scheduleView.redraws, draws, "the tap drew the list again")
        // Nothing goes while a POST is out.
        let asked = server.asked.count
        m.syncMyDay("probe")
        settle(0.3)
        XCTAssertEqual(server.asked.count, asked, "a request went while a POST was out")

        try until("the POST was never answered", seconds: 5) { m.myDay.waiting.isEmpty && !m.myDay.busy }
        let body = try XCTUnwrap(server.posts.first.flatMap { Self.body($0) }, "no POST")
        XCTAssertEqual(body, ["pick": ["211"]], "not the pick alone: the server's pick drops what it overlaps")
        XCTAssertEqual(server.posts.count, 1)
        XCTAssertEqual(server.picks, ["211"])
        XCTAssertEqual(m.myDay.picked, ["211"])
        settle(0.2)
        XCTAssertEqual(find("schedule.row.211.pick", in: list)?.accessibilityValue, "picked")
        XCTAssertEqual(find("schedule.row.210.pick", in: list)?.accessibilityValue, "not picked")
        XCTAssertEqual(frames(in: list), before, "something moved when the answer came")
        XCTAssertEqual(m.scheduleView.board, drawn)
    }

    /// The picks a tap empties are its own change's, never a drop sent (Merge's verifier on 6a66d1b0). Offline, 210
    /// held: a tap on 211 waits as one pick emptying 210; a tap on 210 then takes that pick back and waits as a pick
    /// itself (the failed request for 211 may have reached the server; a pick of one it holds changes nothing); a pick
    /// of 213 still waiting is taken back by a tap on 212, which overlaps it. At the link up one POST goes, the picks of
    /// 210 and 212 and no drop, and the server holds 210 and 212.
    func testATapOnAnOverlapTakesBackAWaitingPickAndSendsNoDrop() throws {
        let server = try MyDayServer(.on, programme: try Self.programme(), picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        server.set(.down)
        m.tapMyDay("211")
        try until("211's tap never settled offline") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["211"])
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["211"])
        m.tapMyDay("210")
        try until("210's tap never settled offline") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["210"], "210 did not come back")
        // The pick of 210 goes though the phone holds it: the failed request for 211 may have reached the server.
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["210"], "the pick of 211 was not taken back, or 210's does not wait")
        XCTAssertEqual(m.myDay.waiting.first?.empties, ["211"])
        XCTAssertTrue(m.myDay.waiting.allSatisfy(\.on), "a drop waits")
        m.tapMyDay("213")
        try until("213's tap never settled offline") { !m.myDay.busy }
        m.tapMyDay("212")
        try until("212's tap never settled offline") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["210", "212"])
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["210", "212"], "the pick of 213 was not taken back, or a drop waits")
        XCTAssertEqual(m.myDay.waiting.last?.empties, ["213"])
        XCTAssertTrue(m.myDay.waiting.allSatisfy(\.on), "a drop waits")

        server.set(.on)
        let asked = server.asked.count
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("the pick never went: \(m.myDay.last)", seconds: 5) { m.myDay.waiting.isEmpty && !m.myDay.busy }
        XCTAssertEqual(server.asked.dropFirst(asked).map(\.method), ["POST"])
        XCTAssertEqual(server.asked.dropFirst(asked).first.flatMap { Self.body($0) }, ["pick": ["210", "212"]])
        XCTAssertEqual(server.picks, ["210", "212"])
        XCTAssertEqual(m.myDay.picked, ["210", "212"])
    }

    // MARK: (c) offline

    /// A phone that has never heard (route unknown) draws its boxes, so the first tap offline counts. Offline the tap
    /// holds through failed tries; two taps on one id leave one change or none; a `status` after a failure tries no
    /// sooner than its wait. A relaunch (a new AppModel on the same file) has the tap before any network, and a
    /// `status` sends it once a server answers: one POST, the server's picks then the phone's.
    func testOfflineTheTapHoldsSurvivesARelaunchAndGoesWhenAServerAnswers() throws {
        let server = try MyDayServer(.down, programme: try Self.programme())
        defer { server.close() }
        let m = model(server.url)
        XCTAssertEqual(m.myDay.route, .unknown)
        XCTAssertTrue(m.myDay.boxes, "a phone that has never heard draws no box: the first tap offline would not count")
        m.foregrounded()
        try until("the read never failed: \(m.myDay.last)") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }

        tap(try XCTUnwrap(find("schedule.row.211.pick", in: list), "offline: no box on 211"), "211 (offline)", m)
        settle(0.1)
        XCTAssertTrue(m.myDay.picked.contains("211"), "offline: the tap waited")
        try until("the send never failed") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        settle(0.2)
        XCTAssertEqual(m.myDay.picked, ["211"], "offline: a failed send cost the tap")
        XCTAssertEqual(find("schedule.row.211.pick", in: list)?.accessibilityValue, "picked")
        XCTAssertEqual(try Self.waitingOnDisk(), ["211"])

        // Two taps on one id.
        m.tapMyDay("213")
        try until("213's first tap never settled") { !m.myDay.busy }
        m.tapMyDay("213")
        try until("213's second tap never settled") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["211"])
        let for213 = m.myDay.waiting.filter { $0.id == "213" }
        XCTAssertLessThanOrEqual(for213.count, 1, "two changes wait for one id")
        XCTAssertFalse(for213.first?.on ?? false, "213 waits as a pick after two taps")

        // A status after a failure waits (20 s doubled), so nothing goes now.
        let tried = server.asked.count
        for _ in 0..<5 { m.received(Data(#"{"type":"status","session_id":"s1"}"#.utf8)) }
        settle(0.5)
        XCTAssertEqual(server.asked.count, tried, "a status tried again at once after a failure")
        XCTAssertFalse(m.myDay.busy)

        // The relaunch: his day is read off the main thread, and until it lands no box is drawn and nothing goes.
        let next = model(server.url, waitForCopy: false)
        XCTAssertFalse(next.myDay.loaded, "his day was read in the model's init, on the main thread")
        XCTAssertFalse(next.myDay.boxes, "a box before his day was read")
        try until("his day on disk was never read") { next.myDay.loaded && next.schedule.loaded }
        XCTAssertEqual(next.myDay.requests, 0)
        XCTAssertEqual(next.myDay.picked, ["211"], "the relaunch lost the tap")
        XCTAssertEqual(next.myDay.waiting.filter { $0.id == "211" }.map(\.on), [true])
        XCTAssertTrue(next.myDay.boxes)
        // The list drawn with no request (opening the Schedule would try the down server and set back the status).
        let (nextWindow, nextList) = try hostList(next) { $0.scheduleView.open($0.schedule.programme, now: TalkClock.now()) }
        defer { nextWindow.isHidden = true }
        XCTAssertEqual(next.myDay.requests, 0)
        XCTAssertEqual(find("schedule.row.211.pick", in: nextList)?.accessibilityValue, "picked", "after the relaunch")

        server.set(.on)
        next.received(Data(#"{"type":"status","session_id":"s1"}"#.utf8))
        try until("the waiting change never went: \(next.myDay.last)", seconds: 5) {
            next.myDay.waiting.isEmpty && !next.myDay.busy
        }
        XCTAssertEqual(server.posts.count, 1, "not one POST: \(server.asked.map { "\($0.method) \($0.answered)" })")
        let body = try XCTUnwrap(server.posts.first.flatMap { Self.body($0) })
        XCTAssertEqual(body["pick"], ["211"])
        XCTAssertTrue((body["drop"] ?? []).allSatisfy { $0 == "213" }, "a drop of another: \(body)")
        XCTAssertEqual(server.picks, ["211"])
        XCTAssertEqual(next.myDay.picked, ["211"])
        XCTAssertEqual(next.myDay.route, .on)
        // Nothing waits: a status sends nothing; a link that comes up reads.
        let answered = server.asked.count
        for _ in 0..<3 { next.received(Data(#"{"type":"status","session_id":"s1"}"#.utf8)) }
        settle(0.4)
        XCTAssertEqual(server.asked.count, answered, "a status with nothing waiting sent")
        next.linkChanged(.offline)
        next.linkChanged(.live)
        try until("a link up never read his day") { server.asked.count == answered + 1 && !next.myDay.busy }
        XCTAssertEqual(server.asked.last?.method, "GET")
    }

    /// A link that comes up while a request is out (Merge's verifier on the box, item 8; ScheduleProbes'
    /// testQueuedRefreshSurvivesFailure for the programme): a tap's POST gets no answer (its timeout here 1 s); the link
    /// comes up meanwhile and asks for a send, which waits its turn; the POST fails, and the send asked for goes as soon
    /// as it is done, with nothing more asked of the app (no tap, no front, no link, no status): the pick reaches the
    /// server. Nothing retries by itself: a `status` while a request is out asks for nothing, and a failure with nothing
    /// asked meanwhile is followed by no request.
    func testALinkUpWhileARequestIsOutGoesWhenItFails() throws {
        MyDayStore.timeout = 1
        let server = try MyDayServer(.hang, programme: try Self.programme())
        defer { server.close() }
        let m = model(server.url)
        m.tapMyDay("211")                                    // its POST: no answer comes
        try until("211's POST never went") { server.asked.count == 1 }
        XCTAssertTrue(m.myDay.busy)
        // The link is good again, and the app is told so while that POST is still out.
        server.set(.on)
        m.linkChanged(.offline)
        m.linkChanged(.live)
        XCTAssertEqual(m.myDay.requests, 1, "a second request went beside the first")
        try until("the send asked for meanwhile never ran: \(m.myDay.last), \(server.asked.count) asked", seconds: 6) {
            server.picks == ["211"] && !m.myDay.busy
        }
        XCTAssertEqual(server.asked.map(\.method), ["POST", "POST"])
        XCTAssertEqual(m.myDay.requests, 2)
        XCTAssertEqual(m.myDay.last, "sent")
        XCTAssertTrue(m.myDay.waiting.isEmpty)
        XCTAssertEqual(m.myDay.picked, ["211"])

        // Nothing retries by itself.
        server.set(.hang)
        m.tapMyDay("213")
        try until("213's POST never went") { server.asked.count == 3 }
        for _ in 0..<3 { m.received(Data(#"{"type":"status","session_id":"s1"}"#.utf8)) }
        try until("213's POST never failed: \(m.myDay.last)", seconds: 4) { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        settle(1.5)
        XCTAssertEqual(server.asked.count, 3, "a request went again with nothing asked meanwhile but a status")
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["213"])
        XCTAssertEqual(m.myDay.picked, ["211", "213"])
    }

    // MARK: (d) a 400

    /// The server refuses the change (400): the box goes back, and his day is read again.
    func testARefusalEmptiesTheBoxAgain() throws {
        let server = try MyDayServer(.on, programme: try Self.programme())
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.route == .on && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        server.set(.refuse)
        server.delayPosts(1)
        let asked = server.asked.count
        tap(try XCTUnwrap(find("schedule.row.212.pick", in: list), "no box on 212"), "212", m)
        settle(0.2)
        XCTAssertTrue(m.myDay.picked.contains("212"), "the tap waited")
        try until("no read after the refusal: \(server.asked.map(\.method))", seconds: 5) {
            !m.myDay.busy && server.asked.count >= asked + 2
        }
        XCTAssertEqual(server.asked.dropFirst(asked).map(\.method), ["POST", "GET"])
        XCTAssertEqual(m.myDay.last, "read")
        XCTAssertEqual(m.myDay.picked, [], "a refused pick stayed")
        XCTAssertTrue(m.myDay.waiting.isEmpty, "a refused change still waits")
        XCTAssertTrue(m.myDay.boxes, "a refusal took the boxes away")
        settle(0.2)
        XCTAssertEqual(find("schedule.row.212.pick", in: list)?.accessibilityValue, "not picked", "the box did not go back")

        // A 415 (a body not said to be JSON) is no 200 and no 400: the change stays and goes again, here on a link.
        server.delayPosts(0)
        server.set(.unsupported)
        m.tapMyDay("213")
        try until("the 415 never came: \(m.myDay.last)") { m.myDay.last == "failed: HTTP 415" && !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["213"], "a 415 cost the pick")
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["213"])
        server.set(.on)
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("the change never went after the 415") { m.myDay.waiting.isEmpty && !m.myDay.busy }
        XCTAssertEqual(server.picks, ["213"])
    }

    /// A 400 for a request that carried several changes (the design keeper, Dec 3, 3:48 PM, spec row 111; Merge's
    /// verifier on the box, item 7): offline he picks 211, then 213; meanwhile 213 leaves the server's programme. At the
    /// link up the POST of both is 400; the phone sends each again alone, in the order made, keeps 211, drops 213 (refused
    /// alone), then reads his day. 213's box empties in place and nothing else on the list changes: no row moves, no new
    /// words.
    func testARefusedRequestOfSeveralGoesAgainOneAtATime() throws {
        let server = try MyDayServer(.down, programme: try Self.programme(without: "213"))
        defer { server.close() }
        let m = model(server.url)
        m.openSchedule()
        try until("the Schedule's read never failed: \(m.myDay.last)") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        m.tapMyDay("211")
        try until("211's tap never settled offline") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        m.tapMyDay("213")
        try until("213's tap never settled offline") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["211", "213"])
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["211", "213"])
        settle(0.3)
        let before = frames(in: list)
        let words = says(in: list)
        let drawn = m.scheduleView.board
        var expected = boxes(in: list)
        XCTAssertEqual(expected["211"], "picked")
        XCTAssertEqual(expected["213"], "picked")
        expected["213"] = "not picked"

        server.set(.on)
        let asked = server.asked.count
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("his day never settled: \(server.asked.dropFirst(asked).map(\.method)), \(m.myDay.last)", seconds: 6) {
            !m.myDay.busy && m.myDay.waiting.isEmpty && server.asked.count >= asked + 4
        }
        settle(0.4)
        let went = Array(server.asked.dropFirst(asked))
        XCTAssertEqual(went.map(\.method), ["POST", "POST", "POST", "GET"], "not both, then each alone, then a read")
        XCTAssertEqual(went.prefix(3).map { Self.body($0)?["pick"] ?? [] }, [["211", "213"], ["211"], ["213"]])
        XCTAssertEqual(server.picks, ["211"], "the pick the server could take was lost with the refused request")
        XCTAssertEqual(m.myDay.picked, ["211"], "211 was dropped with 213, or 213 stayed")
        XCTAssertEqual(m.myDay.route, .on)
        XCTAssertEqual(m.myDay.last, "read")
        XCTAssertEqual(try Self.waitingOnDisk(), [])
        XCTAssertEqual(boxes(in: list), expected, "not 213's box alone emptied")
        XCTAssertEqual(frames(in: list), before, "a row moved or changed size")
        XCTAssertEqual(says(in: list), words, "the list's words changed")
        XCTAssertEqual(m.scheduleView.board, drawn, "the order changed")
    }

    /// (Verifier, not for the branch) 210 is held; one tap on 211 (which overlaps 210) makes two changes, drop 210 and
    /// pick 211. The server's programme no longer has 211, so the pick is refused. 210 must come back, as at a367649d.
    /// Since the fix the tap makes one change, the pick of 211 emptying 210 on the screen only: no drop is sent, the
    /// pick goes alone, is refused alone and dropped with what it emptied, and his day is read.
    func testVerifierARefusedPickKeepsThePickItsTapEmptied() throws {
        let server = try MyDayServer(.on, programme: try Self.programme(without: "211"), picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        let asked = server.asked.count
        m.tapMyDay("211")
        XCTAssertEqual(m.myDay.picked, ["211"])
        XCTAssertEqual(m.myDay.waiting.map(\.id), ["211"])
        XCTAssertEqual(m.myDay.waiting.first?.empties, ["210"])
        try until("his day never settled: \(m.myDay.last)", seconds: 8) {
            !m.myDay.busy && m.myDay.waiting.isEmpty && server.asked.count >= asked + 2
        }
        settle(0.6)
        let went = server.asked.dropFirst(asked).map { "\($0.method) \(Self.body($0) ?? [:])" }
        XCTAssertEqual(server.picks, ["210"], "210 lost on the server though the pick that emptied it was refused; went: \(went)")
        XCTAssertEqual(m.myDay.picked, ["210"], "210's box did not come back; went: \(went)")
        XCTAssertEqual(server.asked.dropFirst(asked).map(\.method), ["POST", "GET"], "went: \(went)")
        XCTAssertEqual(server.asked.dropFirst(asked).first.flatMap { Self.body($0) }, ["pick": ["211"]], "went: \(went)")
    }

    /// (Verifier on 37499562, not for the branch) Two quick taps over a held pick: 210 held; offline, a tap on 211 (over
    /// 210), then on 290 (over 210 and 211). 210 must stay empty on the screen, across a relaunch too, and the server
    /// ends with 290 alone.
    func testVerifierTwoQuickTapsOverAHeldPickKeepItEmpty() throws {
        let data = try Self.verifierProgramme()
        try data.write(to: try XCTUnwrap(ScheduleStore.file))
        let programme = try XCTUnwrap(Programme.decode(data), "the verifier's programme does not read")
        let server = try MyDayServer(.on, programme: programme, picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        XCTAssertNotNil(m.schedule.programme?.sessions.first { $0.id == "290" }, "290 is not on the phone")
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        server.set(.down)
        m.tapMyDay("211")
        try until("211's tap never settled offline") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["211"])
        m.tapMyDay("290")
        try until("290's tap never settled offline") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["290"], "210 shows picked again beside 290, which overlaps it")
        do {
            let again = model(server.url)
            XCTAssertEqual(again.myDay.picked, ["290"], "after a relaunch, 210 shows picked beside 290")
        }
        server.set(.on)
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("the pick never went: \(m.myDay.last)", seconds: 6) { m.myDay.waiting.isEmpty && !m.myDay.busy }
        XCTAssertEqual(server.picks, ["290"])
        XCTAssertEqual(m.myDay.picked, ["290"])
    }

    /// (Verifier on 37499562, not for the branch) 210 held; offline, a tap on 209 (over 210), a tap on 211 (over 210,
    /// not 209), then 209 again (un-picked). 211 still waits and overlaps 210, and its pick will drop 210 on the server:
    /// 210 must stay empty, and the server ends with 211 alone.
    func testVerifierAnUnpickLeavesTheHeldPickEmptyWhileAnOverlapWaits() throws {
        let server = try MyDayServer(.on, programme: try Self.programme(), picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        server.set(.down)
        m.tapMyDay("209")
        try until("209's tap never settled offline") { m.myDay.last.hasPrefix("failed") && !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["209"])
        m.tapMyDay("211")
        try until("211's tap never settled offline") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["209", "211"])
        m.tapMyDay("209")
        try until("209's second tap never settled offline") { !m.myDay.busy }
        XCTAssertEqual(m.myDay.picked, ["211"], "210 shows picked beside 211, which overlaps it and will drop it")
        server.set(.on)
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("the changes never went: \(m.myDay.last)", seconds: 6) { m.myDay.waiting.isEmpty && !m.myDay.busy }
        XCTAssertEqual(server.picks, ["211"])
        XCTAssertEqual(m.myDay.picked, ["211"])
    }

    /// The fixture with one more Saturday session, 290, 3:30 to 3:50 PM on Stage 3: it overlaps 210 and 211.
    private static func verifierProgramme() throws -> Data {
        var json = try XCTUnwrap(try JSONSerialization.jsonObject(with: try fixture("programme")) as? [String: Any])
        let days = try XCTUnwrap(json["days"] as? [[String: Any]])
        json["days"] = days.map { day -> [String: Any] in
            guard day["date"] as? String == "2026-12-05" else { return day }
            var day = day
            var sessions = day["sessions"] as? [[String: Any]] ?? []
            sessions.append(["id": "290", "date": "2026-12-05", "start": "15:30", "end": "15:50",
                             "starts_at": "2026-12-05T15:30:00-08:00", "ends_at": "2026-12-05T15:50:00-08:00",
                             "stage": "Stage 3", "kind": "talk", "title": "A Verifier's Talk", "speakers": []])
            day["sessions"] = sessions
            return day
        }
        return try JSONSerialization.data(withJSONObject: json)
    }

    // MARK: (e) a 404, and the column's place

    /// The row as it was before this work, measured with no boxes (the state ScheduleProbes run in); with boxes, line 1
    /// (the countdown) as it was, each box the right 44 pt of its row at its whole height, names and their count before
    /// the column. Whether the column is drawn is read at each draw of the list and held while it is open (the design
    /// keeper, Dec 3, 3:12 PM): a 404 (the switch off) while open drops what waits and leaves the boxes as drawn, taking
    /// no tap; at the next draw there are none and each row is exactly as it was before; a 200 while open brings them
    /// back only at the draw after it. The 404 is remembered across a relaunch until a read answers 200.
    func testANotFoundLeavesNoBoxAndTheRowAsItWas() throws {
        MyDayStore.drawsBeforeAnswer = false
        let plain = model()
        plain.openSchedule()
        try until("the plain model's read never ended") { !plain.myDay.busy }
        XCTAssertFalse(plain.myDay.boxes)
        let (plainWindow, plainList) = try hostList(plain)
        XCTAssertNil(ids(in: plainList).first { $0.hasSuffix(".pick") }, "a box with no answer and none asked for")
        let shape = frames(in: plainList)
        plainWindow.isHidden = true
        MyDayStore.drawsBeforeAnswer = true

        // Boxes drawn (no answer yet): the column's place.
        let boxed = model()
        boxed.openSchedule()
        try until("the boxed model's read never ended") { !boxed.myDay.busy }
        XCTAssertTrue(boxed.myDay.boxes)
        let (boxedWindow, boxedList) = try hostList(boxed)
        defer { boxedWindow.isHidden = true }
        let all = frames(in: boxedList)
        for id in Self.saturday {
            let row = try XCTUnwrap(all["schedule.row.\(id)"], "no row \(id)")
            // A row's accessibility frame is the union of what it holds, not its 76 pt: with a box (the row's whole
            // height) it is the row; without one it begins at line 1's text, and a count's touch reaches the margin.
            // Its left edge and its foot are its place either way (run at f93e042b, Dec 3, 3:02 PM).
            let plainRow = try XCTUnwrap(shape["schedule.row.\(id)"], "no row \(id) before the boxes")
            XCTAssertEqual(row.minX, plainRow.minX, accuracy: 0.5, "\(id): the row moved: \(row) was \(plainRow)")
            XCTAssertEqual(row.maxY, plainRow.maxY, accuracy: 0.5, "\(id): the row moved: \(row) was \(plainRow)")
            let dial = try XCTUnwrap(all["schedule.row.\(id).countdown"], "\(id): no countdown")
            let plainDial = try XCTUnwrap(shape["schedule.row.\(id).countdown"], "\(id): no countdown before the boxes")
            XCTAssertTrue(Self.same(dial, plainDial), "\(id): the countdown moved: \(dial) was \(plainDial)")
            guard id != "207" else {
                XCTAssertNil(all["schedule.row.207.pick"], "a To be announced row has a box")
                continue
            }
            let box = try XCTUnwrap(all["schedule.row.\(id).pick"], "\(id): no box")
            XCTAssertEqual(box.width, 44, accuracy: 0.5, "\(id): the box's column")
            XCTAssertEqual(box.height, 76, accuracy: 0.5, "\(id): the box's touch is not the row's height")
            XCTAssertEqual(box.maxX, row.maxX, accuracy: 0.5, "\(id): the box is not at the row's right end")
            XCTAssertEqual(box.minY, row.minY, accuracy: 0.5)
        }
        // A name ends 8 pt before the column; the count's touch (its glyph ends with the names) and the whole row's
        // key (one person) end at the column's edge, never in it.
        for (key, place) in all where key.contains(".person.") || key.hasSuffix(".more") {
            let parts = key.split(separator: ".")
            let row = try XCTUnwrap(all["schedule.row.\(parts[2])"])
            let gap: CGFloat = place.height > 70 || key.hasSuffix(".more") ? 44 : 52
            XCTAssertLessThanOrEqual(place.maxX, row.maxX - gap + 0.5, "\(key) reaches into the box's column")
        }
        note("with boxes, 211 shows \(ids(in: boxedList).filter { $0.hasPrefix("schedule.row.211.person.") }.count) names")

        // The switch off, the Schedule open (the design keeper, Dec 3, 3:12 PM: the column never comes or goes while it
        // is open, so no title changes width under his eye): the boxes drawn at the opening stay as drawn, and a tap
        // there changes nothing and sends nothing; a tap made before the answer is dropped with what waits. At the
        // next draw, none.
        let server = try MyDayServer(.off, programme: try Self.programme())
        defer { server.close() }
        let m = model(server.url)
        XCTAssertTrue(m.myDay.boxes)
        m.openSchedule()                                    // its read: the 404 comes while it is open
        m.tapMyDay("211")
        XCTAssertTrue(m.myDay.picked.contains("211"))
        try until("the 404 never came: \(m.myDay.last)") { m.myDay.route == .off && !m.myDay.busy }
        XCTAssertFalse(m.myDay.boxes)
        XCTAssertTrue(m.myDay.waiting.isEmpty, "a 404 left a change waiting")
        XCTAssertEqual(m.myDay.picked, [])
        do {
            let (window, list) = try hostList(m)
            defer { window.isHidden = true }
            XCTAssertEqual(boxes(in: list).count, Self.saturday.count - 1, "the boxes went while the Schedule was open")
            XCTAssertEqual(frames(in: list), all, "a row changed while the Schedule was open")
            let asked = server.asked.count
            tap(try XCTUnwrap(find("schedule.row.212.pick", in: list), "no box on 212"), "212 (switch off)", m)
            settle(0.3)
            XCTAssertEqual(m.myDay.picked, [], "a tap with the switch off picked")
            XCTAssertTrue(m.myDay.waiting.isEmpty, "a tap with the switch off waits to go")
            XCTAssertEqual(server.asked.count, asked, "a tap with the switch off sent")
            XCTAssertEqual(find("schedule.row.212.pick", in: list)?.accessibilityValue, "not picked")
        }
        m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        do {
            let (window, list) = try hostList(m)
            defer { window.isHidden = true }
            XCTAssertNil(ids(in: list).first { $0.hasSuffix(".pick") }, "a box with the switch off, at the next draw")
            XCTAssertEqual(frames(in: list), shape, "with the switch off a row is not as it was before")
        }
        // A 200 while open brings no column either; the next draw does.
        server.set(.on)
        m.syncMyDay("probe")
        try until("the 200 never came: \(m.myDay.last)") { m.myDay.route == .on && !m.myDay.busy }
        XCTAssertTrue(m.myDay.boxes)
        do {
            let (window, list) = try hostList(m)
            defer { window.isHidden = true }
            XCTAssertNil(ids(in: list).first { $0.hasSuffix(".pick") }, "the column came while the Schedule was open")
        }
        m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        do {
            let (window, list) = try hostList(m)
            defer { window.isHidden = true }
            XCTAssertEqual(boxes(in: list).count, Self.saturday.count - 1, "no column at the draw after a 200")
        }
        // The switch off again, so the relaunch below starts from a 404 remembered (the 200 above cleared it).
        server.set(.off)
        m.syncMyDay("probe")
        try until("the second 404 never came: \(m.myDay.last)") { m.myDay.route == .off && !m.myDay.busy }

        // Remembered: a relaunch draws no box before any answer, until a read answers 200.
        let again = model(server.url)
        XCTAssertEqual(again.myDay.route, .off)
        XCTAssertFalse(again.myDay.boxes, "the 404 was not remembered")
        server.set(.on)
        again.foregrounded()
        try until("a 200 never brought the boxes back: \(again.myDay.last)") { again.myDay.route == .on && !again.myDay.busy }
        XCTAssertTrue(again.myDay.boxes)
    }

    // MARK: (f) order

    /// His pick comes first among rows of one start and leads NOW, at a draw; a tap moves nothing; the next draw (a
    /// day's cell, the front after the background, `↑ UPDATED`) puts the new pick first.
    func testHisPicksComeFirstAtADrawAndNothingMovesOnATap() throws {
        let p = try Self.programme()
        let at = try XCTUnwrap(Clock.parse(Self.midAfternoon))
        XCTAssertEqual(ScheduleBoard.make(p, day: "2026-12-05", now: at).rows.map(\.id), Self.saturday)
        let mine = ScheduleBoard.make(p, day: "2026-12-05", now: at, picked: ["210", "213", "204", "own-1"])
        XCTAssertEqual(mine.rows.map(\.id), ["201", "202", "204", "203", "205", "206", "207", "208", "209",
                                             "210", "211", "213", "212", "214", "215", "216", "217"])
        XCTAssertEqual(mine.zones.map(\.kind), [.earlier, .now, .next, .later])
        let friday = ScheduleBoard.make(p, day: "2026-12-04", now: at, picked: ["104"])
        XCTAssertEqual(friday.rows.map(\.id), ["101", "102", "104", "103", "105", "106", "107", "108"])

        let server = try MyDayServer(.on, programme: p, picks: ["210"])
        defer { server.close() }
        let m = model(server.url)
        let (screenWindow, _) = try host(m)
        defer { screenWindow.isHidden = true }
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["210"] && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        settle(0.3)
        let drawn = try XCTUnwrap(m.scheduleView.board)
        XCTAssertEqual(drawn.zones.first { $0.kind == .now }?.rows.map(\.id), ["210", "211"], "his pick does not lead NOW")
        let draws = m.scheduleView.redraws
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        let order = rows(in: list)
        XCTAssertEqual(order, drawn.rows.map(\.id))
        let before = frames(in: list)
        tap(try XCTUnwrap(find("schedule.row.211.pick", in: list), "no box on 211"), "211", m)
        try until("the tap never settled") { m.myDay.waiting.isEmpty && !m.myDay.busy }
        settle(0.3)
        XCTAssertEqual(m.scheduleView.board, drawn, "a tap changed the order")
        XCTAssertEqual(m.scheduleView.redraws, draws, "a tap drew the list again")
        XCTAssertEqual(rows(in: list), order)
        XCTAssertEqual(frames(in: list), before, "a tap moved something")

        // The next draw.
        m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        XCTAssertEqual(m.scheduleView.board?.zones.first { $0.kind == .now }?.rows.map(\.id), ["211", "210"],
                       "the next draw does not put the new pick first")
    }

    // MARK: (g) elsewhere

    /// A pick made elsewhere (said aloud, `familiar myday pick` on Atlas) shows when his day is read: at the front, on
    /// a link that comes up; in place.
    func testAReadShowsAPickMadeElsewhere() throws {
        let server = try MyDayServer(.on, programme: try Self.programme())
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.route == .on && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        let drawn = try XCTUnwrap(m.scheduleView.board)
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        let before = frames(in: list)
        XCTAssertEqual(find("schedule.row.214.pick", in: list)?.accessibilityValue, "not picked")
        server.setPicks(["214"])
        let asked = server.asked.count
        m.foregrounded()                                   // back from inactive: read, the list not drawn again
        try until("the front never read his day") { server.asked.count == asked + 1 && !m.myDay.busy }
        settle(0.2)
        XCTAssertEqual(m.myDay.picked, ["214"])
        XCTAssertEqual(find("schedule.row.214.pick", in: list)?.accessibilityValue, "picked", "a pick made elsewhere")
        XCTAssertEqual(frames(in: list), before)
        XCTAssertEqual(m.scheduleView.board, drawn)
        server.setPicks(["212"])
        m.linkChanged(.offline)
        m.linkChanged(.live)
        try until("a link up never read his day") { m.myDay.picked == ["212"] && !m.myDay.busy }
        settle(0.2)
        XCTAssertEqual(find("schedule.row.212.pick", in: list)?.accessibilityValue, "picked")
        XCTAssertEqual(find("schedule.row.214.pick", in: list)?.accessibilityValue, "not picked")
    }

    // MARK: (h) rows with no box, and ended rows

    /// A To be announced row (the server cannot pick it) has an empty column and takes no pick; an ended row shows its
    /// box as it stands (one picked earlier stays filled) and takes no tap.
    func testATBARowHasNoBoxAndAnEndedOneTakesNoTap() throws {
        let server = try MyDayServer(.on, programme: try Self.programme(), picks: ["205"])
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        try until("his day was never read") { m.myDay.picked == ["205"] && !m.myDay.busy }
        m.openSchedule()
        try until("the Schedule's read never ended") { !m.myDay.busy }
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        XCTAssertNotNil(find("schedule.row.207", in: list))
        XCTAssertNil(find("schedule.row.207.pick", in: list), "a To be announced row has a box")
        XCTAssertNotNil(find("schedule.row.206.pick", in: list))
        // Its line 1 as every row's (the row's place, boxed or not, is (e)'s; its accessibility frame is only what
        // it holds, and it holds no names).
        let (tba, boxed) = (try XCTUnwrap(frame("schedule.row.207.countdown", in: list)),
                            try XCTUnwrap(frame("schedule.row.206.countdown", in: list)))
        XCTAssertEqual(tba.maxX, boxed.maxX, accuracy: 0.5, "a To be announced row's countdown is not where a row's is")
        let asked = server.asked.count
        m.tapMyDay("207")
        settle(0.3)
        XCTAssertTrue(m.myDay.waiting.isEmpty, "a To be announced row took a pick")
        XCTAssertEqual(server.asked.count, asked)

        let ended = try XCTUnwrap(find("schedule.row.205.pick", in: list), "an ended row has no box")
        XCTAssertEqual(ended.accessibilityValue, "picked", "an ended pick does not show as it stands")
        XCTAssertTrue(ended.accessibilityTraits.contains(.notEnabled), "an ended row's box takes a tap")
        let empty = try XCTUnwrap(find("schedule.row.209.pick", in: list))
        XCTAssertEqual(empty.accessibilityValue, "not picked")
        XCTAssertTrue(empty.accessibilityTraits.contains(.notEnabled), "an ended row's box takes a tap")
        _ = empty.accessibilityActivate()
        settle(0.3)
        XCTAssertTrue(m.myDay.waiting.isEmpty, "an ended row's box took a tap")
        XCTAssertFalse(find("schedule.row.211.pick", in: list)?.accessibilityTraits.contains(.notEnabled) ?? true,
                       "a row on now takes no tap")
    }

    // MARK: (i) screens for the design keeper

    /// j1 today mid-afternoon, a NOW row (it leads) and a LATER row picked; j2 and j3 the pair that overlaps, before
    /// and after a tap on the other; j4 the list's top: ended rows (one picked, dim), To be announced's empty column.
    func testScreensForTheKeeper() throws {
        try? FileManager.default.removeItem(at: Self.shots)
        try FileManager.default.createDirectory(at: Self.shots, withIntermediateDirectories: true)
        let server = try MyDayServer(.on, programme: try Self.programme(), picks: ["210", "214"])
        defer { server.close() }

        let a = model(server.url)
        a.foregrounded()
        try until("j1: his day was never read") { a.myDay.picked == ["210", "214"] && !a.myDay.busy }
        try shoot("j1-my-day", a) { $0.openSchedule() }

        server.setPicks(["210"])
        let b = model(server.url)
        b.foregrounded()
        try until("j2: his day was never read") { b.myDay.picked == ["210"] && !b.myDay.busy }
        try shoot("j2-overlap-before", b) { $0.openSchedule() }
        try shoot("j3-overlap-after", b, then: { $0.tapMyDay("211") })
        XCTAssertEqual(b.myDay.picked, ["211"])

        server.setPicks(["205"])
        let c = model(server.url)
        c.foregrounded()
        try until("j4: his day was never read") { c.myDay.picked == ["205"] && !c.myDay.busy }
        try shoot("j4-ended-and-tba", c, then: { $0.scheduleView.showTop() }) { $0.openSchedule() }

        let names = try FileManager.default.contentsOfDirectory(atPath: Self.shots.path).sorted()
        note("screens in \(Self.shots.path): \(names.joined(separator: ", "))")
        XCTAssertEqual(names, ["j1-my-day.png", "j2-overlap-before.png", "j3-overlap-after.png", "j4-ended-and-tba.png"])
    }

    // MARK: helpers

    private static let notesFile = URL(fileURLWithPath: "/tmp/familiar-w16-myday-notes.txt")

    private func note(_ line: String) {
        let stamped = "\(name): \(line)\n"
        if let handle = try? FileHandle(forWritingTo: Self.notesFile) {
            handle.seekToEndOfFile()
            handle.write(Data(stamped.utf8))
            try? handle.close()
        } else {
            try? Data(stamped.utf8).write(to: Self.notesFile)
        }
    }

    /// Saturday at mid-afternoon with no picks, in the order drawn: EARLIER, NOW (latest start first), NEXT, LATER.
    private static let saturday = ["201", "202", "203", "204", "205", "206", "207", "208", "209",
                                   "211", "210", "212", "213", "214", "215", "216", "217"]

    private static let orchard = "What the Orchard Remembers: Grafting, Patience and the Long Arithmetic of Trees That "
        + "Outlive Their Planters"

    /// Waits for `condition`; when it never holds, fails and ends the probe there.
    private func until(_ what: @autoclosure () -> String, seconds: Double = 3, _ condition: () -> Bool) throws {
        guard wait(seconds, condition) else {
            let words = what()
            XCTFail(words)
            throw MyDayUnmet(description: words)
        }
    }

    private static func fixture(_ name: String) throws -> Data {
        if let url = Bundle(for: MyDayProbes.self).url(forResource: name, withExtension: "json") {
            return try Data(contentsOf: url)
        }
        let here = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        return try Data(contentsOf: here.appendingPathComponent("Fixtures/w16-schedule/\(name).json"))
    }

    private static func programme() throws -> Programme {
        try XCTUnwrap(Programme.decode(try fixture("programme")), "the fixture does not read")
    }

    /// The fixture without session `id` (a talk the site dropped): the server's programme after it left.
    private static func programme(without id: String) throws -> Programme {
        var json = try XCTUnwrap(try JSONSerialization.jsonObject(with: try fixture("programme")) as? [String: Any])
        let days = try XCTUnwrap(json["days"] as? [[String: Any]])
        json["days"] = days.map { day -> [String: Any] in
            var day = day
            day["sessions"] = (day["sessions"] as? [[String: Any]] ?? []).filter { $0["id"] as? String != id }
            return day
        }
        let p = try XCTUnwrap(Programme.decode(try JSONSerialization.data(withJSONObject: json)), "the trimmed fixture")
        XCTAssertFalse(p.sessions.contains { $0.id == id }, "\(id) is still in the programme")
        return p
    }

    /// The ids of the changes waiting in the phone's file, in order.
    private static func waitingOnDisk() throws -> [String] {
        let data = try Data(contentsOf: try XCTUnwrap(MyDayStore.file))
        let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        return (object["waiting"] as? [[String: Any]] ?? []).compactMap { $0["id"] as? String }
    }

    /// A POST's body as `{"pick": [...], "drop": [...]}`.
    private static func body(_ asked: MyDayServer.Asked) -> [String: [String]]? {
        (try? JSONSerialization.jsonObject(with: asked.body)) as? [String: [String]]
    }

    /// A model on `server` (the unroutable default otherwise), on the live screen with its link up and no engine, at
    /// FAMILIAR_CLOCK's mid-afternoon. `waitForCopy`: wait for the launch's reads of the programme and of his day (off
    /// the main thread) to land, as they have long before a hand can open the Schedule.
    private func model(_ server: URL? = nil, waitForCopy: Bool = true) -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        if let server { config.server = server }
        config.clock = Clock.parse(Self.midAfternoon)
        let m = AppModel(config: config)
        if waitForCopy {
            XCTAssertTrue(wait(5) { m.schedule.loaded && m.myDay.loaded }, "the copies on disk were never read")
        }
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = TalkClock.now().addingTimeInterval(-600)
        m.sessionID = "s-w16-myday"
        return m
    }

    /// Taps a box as VoiceOver would; when the hostless tree will not, does what its tap does, and says so.
    private func tap(_ element: NSObject, _ name: String, _ m: AppModel) {
        if element.accessibilityActivate() {
            note("\(name)'s box activated")
        } else {
            note("\(name)'s box did not activate; its action called directly")
            m.tapMyDay(name.components(separatedBy: " ").first ?? name)
        }
    }

    /// Every row's box: session id to its value.
    private func boxes(in root: UIView) -> [String: String] {
        var out: [String: String] = [:]
        for (id, element) in all(in: root) {
            if let match = id.wholeMatch(of: /^schedule\.row\.([^.]+)\.pick$/) {
                out[String(match.1)] = element.accessibilityValue ?? ""
            }
        }
        return out
    }

    /// Every identified element's words (label and value), but the boxes'.
    private func says(in root: UIView) -> [String: String] {
        Dictionary(all(in: root).filter { !$0.0.hasSuffix(".pick") }.map { id, element in
            (id, "\(element.accessibilityLabel ?? "") | \(element.accessibilityValue ?? "")")
        }, uniquingKeysWith: { first, _ in first })
    }

    /// Every identified element's frame.
    private func frames(in root: UIView) -> [String: CGRect] {
        Dictionary(all(in: root).map { ($0.0, $0.1.accessibilityFrame) }, uniquingKeysWith: { first, _ in first })
    }

    /// The app's root as FamiliarApp.swift draws it, in a window of 402 x 874.
    private func host(_ m: AppModel) throws -> (UIWindow, UIView) {
        try Self.enableAccessibility()
        let controller = UIHostingController(rootView: AnyView(MyDayProbeRoot(model: m).preferredColorScheme(.dark)))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.6)
        controller.view.layoutIfNeeded()
        return (window, controller.view)
    }

    /// One screen at 402 x 778 pt (an iPhone 17 Pro's safe area) at 3x, as ScheduleProbes draw them. `before` runs
    /// before the first frame, `then` once it has been drawn.
    private func shoot(_ name: String, _ m: AppModel, then: ((AppModel) -> Void)? = nil,
                       _ before: ((AppModel) -> Void)? = nil) throws {
        before?(m)
        let size = CGSize(width: 402, height: 778)
        let controller = UIHostingController(rootView: AnyView(MyDayProbeRoot(model: m).preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.8)
        if let then {
            then(m)
            settle(0.8)
        }
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        XCTAssertEqual(image.size.width * image.scale, 1206)
        XCTAssertEqual(image.size.height * image.scale, 2334)
        try XCTUnwrap(image.pngData()).write(to: Self.shots.appendingPathComponent("\(name).png"))
        window.isHidden = true
    }

    /// The list's content as the Schedule draws it now (its board, its programme, the clock), on the same model, in a
    /// window of its own tall enough for any day. `first` runs before it is read (opening the Schedule).
    private func hostList(_ m: AppModel, first: ((AppModel) -> Void)? = nil) throws -> (UIWindow, UIView) {
        first?(m)
        let programme = try XCTUnwrap(m.scheduleView.drawn, "nothing drawn")
        let board = try XCTUnwrap(m.scheduleView.board, "no board")
        let width: CGFloat = 378
        return try hostView(ScheduleListBody(model: m, programme: programme, board: board, now: TalkClock.now(),
                                             width: width)
            .frame(width: width)
            .padding(.horizontal, 12), height: 2000)
    }

    private func hostView(_ view: some View, height: CGFloat) throws -> (UIWindow, UIView) {
        try Self.enableAccessibility()
        let root = view
            .frame(width: 402, alignment: .topLeading)
            .background(Theme.surface)
            .foregroundStyle(Theme.text)
            .monospacedDigit()
            .environment(\.still, true)
            .preferredColorScheme(.dark)
        let controller = UIHostingController(rootView: AnyView(root))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: height))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.5)
        controller.view.layoutIfNeeded()
        return (window, controller.view)
    }

    private func rows(in root: UIView) -> [String] {
        all(in: root)
            .compactMap { id, element in
                id.wholeMatch(of: /^schedule\.row\.([^.]+)$/).map { (String($0.1), element.accessibilityFrame.minY) }
            }
            .sorted { $0.1 < $1.1 }
            .map(\.0)
    }

    private func ids(in root: UIView) -> [String] { all(in: root).map(\.0) }

    private func find(_ id: String, in root: UIView) -> NSObject? { Self.element(id, in: root) }

    private func frame(_ id: String, in root: UIView) -> CGRect? { find(id, in: root)?.accessibilityFrame }

    /// Two frames within half a point on every edge (a frame read twice can differ by 1e-13).
    private static func same(_ a: CGRect, _ b: CGRect) -> Bool {
        abs(a.minX - b.minX) <= 0.5 && abs(a.minY - b.minY) <= 0.5 && abs(a.maxX - b.maxX) <= 0.5
            && abs(a.maxY - b.maxY) <= 0.5
    }

    /// Every element with an identifier, once each, in the tree's order.
    private func all(in root: NSObject) -> [(String, NSObject)] {
        var found: [(String, NSObject)] = []
        var seen = Set<String>()
        var visited = Set<ObjectIdentifier>()
        func walk(_ node: NSObject) {
            guard visited.insert(ObjectIdentifier(node)).inserted else { return }
            if let id = Self.identifier(node), !seen.contains(id) {
                seen.insert(id)
                found.append((id, node))
            }
            Self.kids(node).forEach(walk)
        }
        walk(root)
        return found
    }

    private static func identifier(_ node: NSObject) -> String? {
        guard node.responds(to: Selector(("accessibilityIdentifier"))),
              let id = node.value(forKey: "accessibilityIdentifier") as? String, !id.isEmpty else { return nil }
        return id
    }

    /// A node's children as VoiceOver and XCTest reach them (ScheduleProbes' walk).
    private static func kids(_ node: NSObject) -> [NSObject] {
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
        return kids
    }

    private static func element(_ id: String, in root: NSObject) -> NSObject? {
        var visited = Set<ObjectIdentifier>()
        func walk(_ node: NSObject) -> NSObject? {
            guard visited.insert(ObjectIdentifier(node)).inserted else { return nil }
            if identifier(node) == id { return node }
            for kid in kids(node) { if let found = walk(kid) { return found } }
            return nil
        }
        return walk(root)
    }

    private func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    private func settle(_ seconds: Double) { RunLoop.current.run(until: Date().addingTimeInterval(seconds)) }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    private static func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }
}

/// What a probe waited for and never came: it ends the probe there.
private struct MyDayUnmet: Error, CustomStringConvertible {
    let description: String
}

/// The app's root as FamiliarApp.swift draws it (that file is not in the probes), read on each change of screen.
private struct MyDayProbeRoot: View {
    let model: AppModel

    var body: some View {
        ZStack {
            Theme.surface.ignoresSafeArea()
            switch model.screen {
            case .start: StartView(model: model, menu: false)
            case .consent: ConsentView(model: model)
            case .live: LiveView(model: model)
            case .leftOpen: LeftOpenView(model: model)
            }
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
    }
}

/// (w16) An HTTP server on 127.0.0.1 (port 0) answering `GET` and `POST /myday` as Familiar's does (`myday.menu`):
/// `{at, threshold, picks, added, removed}`, with keys the phone does not read and nulls; a POST drops, then picks,
/// each pick dropping every pick it overlaps (a session with no end runs 30 minutes); a pick not in the programme (a
/// To be announced row included) is 400 and changes nothing, a drop of one not picked changes nothing; a POST not said
/// to be JSON (`Content-Type: application/json`, parameters allowed) is 415 and changes nothing. Modes: `on`; `off`
/// (404 on both, FAMILIAR_MYDAY_PHONE off); `refuse` (400 on every POST); `unsupported` (415 on every POST); `down`
/// (the connection closed with no answer: offline); `hang` (his day's requests kept open with no answer and nothing
/// changed, a link gone dead mid-request: the phone's timeout ends them). Every other path is a 404. Each request is
/// kept with its body.
final class MyDayServer: @unchecked Sendable {
    enum Mode: Sendable { case on, off, refuse, unsupported, down, hang }

    struct Asked: Sendable {
        let method: String
        let path: String
        let body: Data
        let answered: Bool
    }

    struct Failed: Error {}

    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.myday-server")
    private let lock = NSLock()
    private var mode: Mode
    private var held: [String]
    private var postDelay: TimeInterval = 0
    private var log: [Asked] = []
    private var open: [NWConnection] = []
    private let sessions: [ProgrammeSession]
    private let listener: NWListener
    private(set) var port: UInt16 = 0

    init(_ mode: Mode, programme: Programme, picks: [String] = []) throws {
        self.mode = mode
        held = picks
        // The server's programme: a tba row is not an item (PROTOCOL.md, "His day").
        sessions = programme.sessions.filter { $0.kind != "tba" }
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
        let listener = try NWListener(using: parameters)
        let ready = DispatchSemaphore(value: 0)
        listener.stateUpdateHandler = { state in
            switch state {
            case .ready, .failed, .cancelled: ready.signal()
            default: break
            }
        }
        self.listener = listener
        listener.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        listener.start(queue: queue)
        guard ready.wait(timeout: .now() + 5) == .success, let port = listener.port?.rawValue, port != 0 else {
            listener.cancel()
            throw Failed()
        }
        self.port = port
    }

    deinit { close() }

    /// The session's server: his day is at its origin.
    var url: URL { URL(string: "ws://127.0.0.1:\(port)/ws")! }

    /// Every request for his day (`/myday`), in order.
    var asked: [Asked] { lock.withLock { log } }

    /// The POSTs taken (not those a `down` server closed).
    var posts: [Asked] { asked.filter { $0.method == "POST" && $0.answered } }

    /// His picks on the server, in order.
    var picks: [String] { lock.withLock { held } }

    func set(_ mode: Mode) { lock.withLock { self.mode = mode } }

    /// Picks made elsewhere.
    func setPicks(_ picks: [String]) { lock.withLock { held = picks } }

    /// A POST's answer is held this long (a GET's never).
    func delayPosts(_ seconds: TimeInterval) { lock.withLock { postDelay = seconds } }

    func close() {
        listener.cancel()
        let all = lock.withLock { open }
        all.forEach { $0.cancel() }
    }

    private func accept(_ connection: NWConnection) {
        lock.withLock { open.append(connection) }
        connection.start(queue: queue)
        read(connection, Data())
    }

    private func read(_ connection: NWConnection, _ so: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, done, error in
            guard let self else { return }
            var got = so
            if let data { got.append(data) }
            if let end = got.range(of: Data("\r\n\r\n".utf8)) {
                let head = String(decoding: got[..<end.lowerBound], as: UTF8.self)
                let body = Data(got[end.upperBound...])
                let length = Self.contentLength(head)
                if body.count >= length {
                    self.answer(head, Data(body.prefix(length)), on: connection)
                    return
                }
            }
            if error == nil, !done { self.read(connection, got) } else { connection.cancel() }
        }
    }

    private static func contentLength(_ head: String) -> Int {
        for line in head.components(separatedBy: "\r\n").dropFirst() {
            let lower = line.lowercased()
            if lower.hasPrefix("content-length:") {
                return Int(lower.dropFirst("content-length:".count).trimmingCharacters(in: .whitespaces)) ?? 0
            }
        }
        return 0
    }

    private func answer(_ head: String, _ body: Data, on connection: NWConnection) {
        let lines = head.components(separatedBy: "\r\n")
        let parts = (lines.first ?? "").split(separator: " ")
        let method = parts.first.map(String.init) ?? ""
        let path = parts.count > 1 ? String(parts[1]) : ""
        let type = lines.dropFirst().first { $0.lowercased().hasPrefix("content-type:") }
            .map { $0.dropFirst("content-type:".count).trimmingCharacters(in: .whitespaces).lowercased() }
        let json = type.map { $0 == "application/json" || $0.hasPrefix("application/json;") } ?? false
        let (mode, delay) = lock.withLock { (self.mode, self.postDelay) }
        // Only his day's requests are counted: the app asks this origin for other things at the same moments (My Card's
        // `GET /leave` at the front and at each link up, since train 40), which this server answers 404 as any other.
        if path == "/myday" {
            lock.withLock { log.append(Asked(method: method, path: path, body: body, answered: mode != .down)) }
        }
        if mode == .down {
            connection.cancel()
            return
        }
        if mode == .hang, path == "/myday" { return }   // no answer; `close` ends the connection
        guard path == "/myday", mode != .off else {
            return reply(connection, 404, Data(#"{"error":"not found"}"#.utf8))
        }
        guard method == "POST" else {
            let state = lock.withLock { stateLocked(added: [], removed: []) }
            return reply(connection, 200, state)
        }
        let refusal: (Int, Data)? = mode == .unsupported || !json
            ? (415, Data(#"{"error":"a POST must say Content-Type: application/json"}"#.utf8))
            : mode == .refuse ? (400, Data(#"{"error":"refused by the probe"}"#.utf8)) : nil
        let (code, out) = refusal ?? change(body)
        if delay > 0 {
            queue.asyncAfter(deadline: .now() + delay) { [weak self] in self?.reply(connection, code, out) }
        } else {
            reply(connection, code, out)
        }
    }

    /// `myday.menu`'s rules: drops, then picks, each pick dropping the picks it overlaps.
    private func change(_ body: Data) -> (Int, Data) {
        guard let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] else {
            return (400, Data(#"{"error":"the body is not JSON"}"#.utf8))
        }
        let pick = object["pick"] as? [String] ?? []
        let drop = object["drop"] as? [String] ?? []
        if let stranger = pick.first(where: { id in !sessions.contains { $0.id == id } }) {
            return (400, Data(#"{"error":"not in the programme: \#(stranger)"}"#.utf8))
        }
        return lock.withLock { () -> (Int, Data) in
            var added: [String] = []
            var removed: [String] = []
            for id in drop where held.contains(id) {
                held.removeAll { $0 == id }
                removed.append(id)
            }
            for id in pick {
                guard let item = session(id), !held.contains(id) else { continue }
                let clash = held.filter { other in
                    guard let o = session(other) else { return false }
                    return o.startsAt < item.until && item.startsAt < o.until
                }
                held.removeAll { clash.contains($0) }
                removed += clash
                held.append(id)
                added.append(id)
            }
            return (200, stateLocked(added: added, removed: removed))
        }
    }

    private func session(_ id: String) -> ProgrammeSession? { sessions.first { $0.id == id } }

    /// His day as `GET` and `POST` answer it (with keys the phone does not read, and nulls).
    private func stateLocked(added: [String], removed: [String]) -> Data {
        let picks = held.map { id -> [String: Any] in
            guard let s = session(id) else {
                return ["id": id, "kind": "own", "label": "Tea by the lawn", "starts_at": NSNull(), "ends_at": NSNull()]
            }
            return ["id": s.id, "label": s.label, "title": s.title, "stage": s.stage, "kind": s.kind,
                    "starts_at": "2026-12-05", "ends_at": NSNull(), "picked": true, "via": "phone"]
        }
        let brief = { (ids: [String]) -> [[String: Any]] in ids.map { ["id": $0, "label": "", "starts_at": NSNull()] } }
        let object: [String: Any] = ["at": "2026-12-05T15:40:00-08:00", "threshold": true, "picks": picks,
                                     "added": brief(added), "removed": brief(removed), "later": NSNull()]
        return (try? JSONSerialization.data(withJSONObject: object)) ?? Data()
    }

    private func reply(_ connection: NWConnection, _ code: Int, _ body: Data) {
        let reason = [200: "OK", 400: "Bad Request", 404: "Not Found", 415: "Unsupported Media Type"][code] ?? "Status"
        var head = "HTTP/1.1 \(code) \(reason)\r\nContent-Length: \(body.count)\r\nConnection: close\r\n"
        head += "Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n"
        var out = Data(head.utf8)
        out.append(body)
        connection.send(content: out, completion: .contentProcessed { _ in connection.cancel() })
    }
}
