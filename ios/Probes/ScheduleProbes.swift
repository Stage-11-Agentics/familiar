import AVFoundation
import Network
import SwiftUI
import UIKit
import XCTest

/// (w16) The Schedule (PROTOCOL.md, "The iPhone app" and "The programme"): the programme the phone keeps and the
/// screen that shows it, on a synthetic programme of invented people (`Fixtures/w16-schedule/programme.json`, the
/// server's own `familiar programme json` of `schedule.json` and `people.json` beside it). The store against an HTTP
/// server of the probe's own on 127.0.0.1 (port 0) answering `GET /schedule` as Familiar's does (ETag, 304, 404 with
/// the switch off, bad JSON, no answer); a relaunch with no server. The screen hosted in a window of 402 x 874 and read
/// through its accessibility tree, at FAMILIAR_CLOCK's mid-afternoon (Sat Dec 5, 3:40 PM): zones and order, the
/// resting place, a day's cell, a name's page and CLOSE back to the list where it was, the order frozen while open
/// with `↑ UPDATED`, the empty state. Screens for the design keeper: `/tmp/familiar-w16-schedule-shots/<name>.png`
/// on the machine running the simulator (1206 x 2334). Run: `ios/probe.py ScheduleProbes` on Atlas.
@MainActor
final class ScheduleProbes: XCTestCase {
    private var room: URL!
    private var zone: TimeZone!

    private static let v1 = "acb2eded8b1bbcfe"
    private static let midAfternoon = "2026-12-05T15:40:00-08:00"
    private static let shots = URL(fileURLWithPath: "/tmp/familiar-w16-schedule-shots")

    override func setUpWithError() throws {
        try super.setUpWithError()
        // The fixture's times are the conference's (Pacific); every row is drawn on the phone's clock.
        zone = NSTimeZone.default
        NSTimeZone.default = TimeZone(identifier: "America/Los_Angeles")!
        XCTAssertEqual(TimeZone.current.identifier, "America/Los_Angeles", "the phone's zone did not follow")
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w16-schedule-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: room, withIntermediateDirectories: true)
        ScheduleStore.file = room.appendingPathComponent("schedule.json")
        ScheduleStore.fetching = true
        ScheduleStore.timeout = 2
    }

    override func tearDown() {
        TalkClock.set(nil)
        ScheduleStore.file = nil
        ScheduleStore.fetching = !LaunchConfig.underTest
        ScheduleStore.timeout = 10
        if let zone { NSTimeZone.default = zone }
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: the model

    /// The server's programme reads whole: three days, 30 sessions (the parallel row dropped by the server), 17
    /// speakers; a session with no end runs 30 minutes; line 2 and line 3 as the keeper ruled; the stage's words.
    func testTheProgrammeReadsAsTheServerWritesIt() throws {
        let p = try XCTUnwrap(Programme.decode(try Self.fixture("programme")), "the fixture does not read")
        XCTAssertEqual(p.version, Self.v1)
        XCTAssertEqual(p.days.map(\.date), ["2026-12-04", "2026-12-05", "2026-12-06"])
        XCTAssertEqual(p.sessions.count, 30)
        XCTAssertEqual(p.speakers.count, 17)
        let s = Dictionary(uniqueKeysWithValues: p.sessions.map { ($0.id, $0) })
        let fire = try XCTUnwrap(s["216"])
        XCTAssertNil(fire.endsAt)
        XCTAssertEqual(fire.until.timeIntervalSince(fire.startsAt), 30 * 60)
        XCTAssertEqual(try XCTUnwrap(s["208"]).speakers.first?.slug, nil, "a name the people file lacks keeps no slug")
        for id in ["104", "203", "212", "303"] {
            XCTAssertEqual(try XCTUnwrap(s[id]).named, [], "\(id): the title is only the speaker's name: line 3 empty")
        }
        XCTAssertEqual(try XCTUnwrap(s["205"]).named.map(\.name), ["Priya Lindqvist"])
        XCTAssertEqual(try XCTUnwrap(s["205"]).headline, "Tidal Memory in Coastal Towns")
        XCTAssertEqual(try XCTUnwrap(s["211"]).named.count, 3)
        XCTAssertEqual(try XCTUnwrap(s["207"]).headline, "To be announced")
        XCTAssertEqual(try XCTUnwrap(s["207"]).named, [])
        XCTAssertEqual(try XCTUnwrap(s["201"]).stageWords, "MAIN HALL")
        XCTAssertEqual(try XCTUnwrap(s["211"]).stageWords, "STAGE 2")
        let speaker = try XCTUnwrap(p.speaker("june-abernathy-qi"))
        XCTAssertEqual(speaker.card.name, "June Abernathy-Qi")
        XCTAssertEqual(speaker.card.oneLine, "Teaches grafting to children in city schoolyards.")
        XCTAssertEqual(speaker.card.talks.count, 2, "the person as a card carries it: their talks")
        // Written back as it came: the copy on disk reads again the same.
        XCTAssertEqual(try Programme.decode(JSONEncoder().encode(p)), p)
    }

    /// Lenient: an unknown key, a null where the contract allows one, a value of the wrong type cost nothing; a
    /// session with no start, a day with no date, a speaker with no slug cost only themselves; a programme with no
    /// session at all, or not JSON, is no programme.
    func testAnOddProgrammeCostsOnlyTheOddParts() throws {
        let odd = #"""
        {"version": "odd1", "extra": {"x": 1}, "zone": null, "read": 5, "days": [
          {"date": "2026-12-05", "name": "Saturday", "sessions": [
            {"id": 7, "date": "2026-12-05", "start": "10:00", "end": null, "starts_at": "2026-12-05T10:00:00-08:00",
             "ends_at": null, "stage": "Stage 1 & Stage 2 & Stage 3", "kind": "talk", "title": "Someone: Something",
             "label": null, "topic": "Something", "speakers": null, "tags": null, "going": "many", "url": null,
             "new_key": [1, 2]},
            {"id": "no-start", "title": "Lost"},
            {"id": "wall", "date": "2026-12-05", "start": "11:30", "end": "11:50", "stage": "Stage 2",
             "title": "From the wall clock", "speakers": [{"name": "A Person", "slug": "a-person"}, {"slug": null},
             {"name": "", "slug": "b-person"}]},
            "not a session"]},
          {"name": "no date and no sessions"},
          5],
         "speakers": [{"slug": "a-person", "name": "A Person", "person": null, "photo_url": null},
                      {"name": "no slug"},
                      {"slug": "b-person", "photo": "yes", "person": {"slug": "b-person", "name": "B Person",
                       "one_line": "Made up.", "openers": ["Hello?"]}}]}
        """#
        let p = try XCTUnwrap(Programme.decode(Data(odd.utf8)), "an odd programme was thrown away whole")
        XCTAssertEqual(p.version, "odd1")
        XCTAssertEqual(p.zone, "America/Los_Angeles")
        XCTAssertEqual(p.read, "")
        XCTAssertEqual(p.days.count, 1)
        XCTAssertEqual(p.sessions.map(\.id), ["7", "wall"])
        let seven = p.sessions[0]
        XCTAssertEqual(seven.label, "Someone: Something")
        XCTAssertEqual(seven.speakers, [])
        XCTAssertNil(seven.going)
        XCTAssertEqual(seven.until.timeIntervalSince(seven.startsAt), 30 * 60)
        XCTAssertEqual(seven.stageWords, "ALL STAGES")
        let wall = p.sessions[1]
        XCTAssertEqual(wall.startsAt, Clock.parse("2026-12-05T11:30:00-08:00"), "the wall clock read on Pacific time")
        XCTAssertEqual(wall.endsAt, Clock.parse("2026-12-05T11:50:00-08:00"))
        XCTAssertEqual(wall.speakers.map(\.name), ["A Person", "b-person"])
        XCTAssertEqual(p.speakers.map(\.slug), ["a-person", "b-person"])
        XCTAssertEqual(p.speakers[0].card.name, "A Person", "no person: their name alone")
        XCTAssertEqual(p.speakers[1].card.oneLine, "Made up.")
        XCTAssertFalse(p.speakers[1].photo)
        XCTAssertEqual(try Programme.decode(JSONEncoder().encode(p)), p)
        XCTAssertNil(Programme.decode(Data(#"{"version": "x", "days": []}"#.utf8)))
        XCTAssertNil(Programme.decode(Data(#"{"version": "x", "days": ["#.utf8)))
        XCTAssertNil(Programme.decode(Data("<html>".utf8)))
    }

    /// The Menu row's value, zones by the clock, the day it opens on, times, the last line, names that fit.
    func testTheBoardByTheClock() throws {
        let p = try XCTUnwrap(Programme.decode(try Self.fixture("programme")))
        func at(_ text: String) -> Date { Clock.parse(text)! }
        XCTAssertEqual(ScheduleBoard.door(p, now: at(Self.midAfternoon)), "2 ON NOW")
        XCTAssertEqual(ScheduleBoard.door(p, now: at("2026-12-05T16:20:00-08:00")), "NEXT 4:30 PM")
        XCTAssertEqual(ScheduleBoard.door(p, now: at("2026-12-03T12:00:00-08:00")), "NEXT FRI 2:00 PM")
        XCTAssertEqual(ScheduleBoard.door(p, now: at("2026-12-07T09:00:00-08:00")), "ENDED")
        XCTAssertEqual(ScheduleBoard.door(nil, now: at(Self.midAfternoon)), "NOT ON THIS PHONE")

        let board = ScheduleBoard.make(p, day: "2026-12-05", now: at(Self.midAfternoon))
        XCTAssertEqual(board.zones.map(\.kind), [.earlier, .now, .next, .later])
        XCTAssertEqual(board.rows.map(\.id), ["201", "202", "203", "204", "205", "206", "207", "208", "209",
                                              "211", "210", "212", "213", "214", "215", "216", "217"])
        XCTAssertEqual(board.rest, .now)
        XCTAssertEqual(board.zones.map { board.caption($0, now: at(Self.midAfternoon)) },
                       ["EARLIER · 9", "NOW · 2", "NEXT · IN 50 MIN", "LATER · 4"])
        let gap = ScheduleBoard.make(p, day: "2026-12-05", now: at("2026-12-05T16:20:00-08:00"))
        XCTAssertEqual(gap.zones.map(\.kind), [.earlier, .next, .later], "nothing on: no NOW zone")
        XCTAssertEqual(gap.rest, .next, "nothing on: it rests on NEXT")
        let sunday = ScheduleBoard.make(p, day: "2026-12-06", now: at(Self.midAfternoon))
        XCTAssertEqual(sunday.zones.map(\.kind), [.day])
        XCTAssertNil(sunday.rest)
        XCTAssertEqual(sunday.caption(sunday.zones[0], now: at(Self.midAfternoon)), "SUNDAY · 5")
        let fridayNight = ScheduleBoard.make(p, day: "2026-12-04", now: at("2026-12-04T23:00:00-08:00"))
        XCTAssertEqual(fridayNight.zones.map(\.kind), [.day], "today with all ended: one zone from the top")
        XCTAssertEqual(fridayNight.state(of: fridayNight.rows[0], in: fridayNight.zones[0]), "ended")

        XCTAssertEqual(ScheduleBoard.openingDay(p, now: at("2026-12-03T12:00:00-08:00")), "2026-12-04")
        XCTAssertEqual(ScheduleBoard.openingDay(p, now: at(Self.midAfternoon)), "2026-12-05")
        XCTAssertEqual(ScheduleBoard.openingDay(p, now: at("2026-12-09T12:00:00-08:00")), "2026-12-06")

        let s = Dictionary(uniqueKeysWithValues: p.sessions.map { ($0.id, $0) })
        XCTAssertEqual(ScheduleBoard.span(s["211"]!), "3:30–4:15 PM")
        XCTAssertEqual(ScheduleBoard.span(s["205"]!), "10:45–11:15 AM")
        XCTAssertEqual(ScheduleBoard.span(s["206"]!), "12:00–1:00 PM")
        XCTAssertEqual(ScheduleBoard.span(s["216"]!), "7:30 PM")
        XCTAssertEqual(ScheduleBoard.asOf(p, storedAt: nil), "AS OF WED 10:57 PM · 30 SESSIONS")

        let three = ["Hollis Farrant ›", "June Abernathy-Qi ›", "Ravi Solberg ›"]
        XCTAssertEqual(ScheduleRow.fit(three, width: 1000), 3)
        XCTAssertEqual(ScheduleRow.fit(three, width: 200), 1)
        note("of 211's three names, \(ScheduleRow.fit(three, width: 378)) fit a row of 378")
        XCTAssertEqual(ScheduleRow.fit(["A very long name that is wider than the whole line of a row ›"], width: 100), 1)
    }

    // MARK: the store

    /// Fetched with no version first (200, written to disk), then with `If-None-Match` (304). With the server's
    /// switch off (404, and `status.schedule` null) the copy stays and the Schedule still shows it; bad JSON and no
    /// answer keep it too. After a relaunch with no server the copy is read before any network, and shown. No
    /// programme is decoded on the main thread (`Programme.decodes`): not a fetched body, not the copy read at launch;
    /// the launch's read is not done in the model's init, and a fetch asked for before it lands waits for it, so it
    /// still names the version held.
    func testTheStoreKeepsTheLastGoodProgrammeAndReadsItOffline() throws {
        let v1 = try Self.fixture("programme")
        let server = try ScheduleServer(.programme(v1, Self.v1))
        defer { server.close() }
        let first = model(server.url, clock: Self.midAfternoon)
        XCTAssertNil(first.schedule.programme)
        XCTAssertEqual(first.scheduleDoor, "NOT ON THIS PHONE")

        let beforeFetch = Programme.decodes
        first.foregrounded()                                       // the launch's (and each return to the front's)
        XCTAssertTrue(wait(5) { first.schedule.version == Self.v1 }, "the first fetch never landed: \(first.schedule.last)")
        XCTAssertEqual(first.schedule.last, "stored")
        XCTAssertEqual(server.schedules.first?.ifNoneMatch, nil, "the first fetch named a version it did not hold")
        XCTAssertEqual(try Data(contentsOf: try XCTUnwrap(ScheduleStore.file)), v1, "the copy on disk is not the body")
        XCTAssertGreaterThan(Programme.decodes.all, beforeFetch.all, "the fetched body was never decoded")
        XCTAssertEqual(Programme.decodes.onMain, beforeFetch.onMain, "a fetched body was decoded on the main thread")

        first.fetchSchedule("probe")
        XCTAssertTrue(wait(5) { first.schedule.last == "same" }, "no 304: \(first.schedule.last)")
        XCTAssertEqual(server.schedules.last?.ifNoneMatch, "\"\(Self.v1)\"")

        // The switch off (FAMILIAR_SCHEDULE_PHONE unset): 404, and status names no version.
        server.set(.missing)
        first.linkChanged(.live)
        XCTAssertTrue(wait(5) { first.schedule.last == "none" }, "the 404 never came: \(first.schedule.last)")
        XCTAssertEqual(first.schedule.version, Self.v1, "a 404 cost the copy")
        let asked = server.schedules.count
        first.received(Data(#"{"type":"status","session_id":"s1","schedule":null}"#.utf8))
        settle(0.5)
        XCTAssertEqual(server.schedules.count, asked, "a null status.schedule fetched")
        XCTAssertEqual(first.schedule.version, Self.v1, "a null status.schedule cost the copy")
        first.linkChanged(.offline)
        do {
            let (window, root) = try host(first)
            defer { window.isHidden = true }
            first.openSchedule()
            settle(0.6)
            try assertShown(first, root, "switch off")
        }

        server.set(.garbage)
        first.fetchSchedule("probe")
        XCTAssertTrue(wait(5) { first.schedule.last == "failed: not a programme" }, "bad JSON: \(first.schedule.last)")
        XCTAssertEqual(first.schedule.version, Self.v1)
        XCTAssertEqual(try Data(contentsOf: try XCTUnwrap(ScheduleStore.file)), v1, "bad JSON touched the copy")

        server.set(.hang)
        ScheduleStore.timeout = 1
        first.fetchSchedule("probe")
        XCTAssertTrue(wait(6) { first.schedule.last.hasPrefix("failed") && first.schedule.last != "failed: not a programme" },
                      "no answer was never given up: \(first.schedule.last)")
        note("no answer reads \(first.schedule.last)")
        XCTAssertEqual(first.schedule.version, Self.v1)

        // The launch's order: the launch's fetch (at the front), asked for at once, before the launch's read of the
        // copy has landed (the main thread is this probe's until it waits), waits for that read and names its version.
        server.set(.programme(v1, Self.v1))
        let fetched = server.schedules.count
        let beforeLaunch = Programme.decodes
        let launch = model(server.url, clock: Self.midAfternoon, waitForCopy: false)
        XCTAssertFalse(launch.schedule.loaded, "the copy on disk was read in the model's init, on the main thread")
        launch.foregrounded()
        XCTAssertTrue(wait(5) { launch.schedule.last == "same" }, "the launch's fetch: \(launch.schedule.last)")
        XCTAssertEqual(server.schedules.count, fetched + 1)
        XCTAssertEqual(server.schedules.last?.ifNoneMatch, "\"\(Self.v1)\"", "the launch's fetch went before the launch's read")
        XCTAssertEqual(launch.schedule.version, Self.v1)
        XCTAssertEqual(Programme.decodes.onMain, beforeLaunch.onMain, "the launch's read decoded on the main thread")
        server.close()

        // A relaunch with no server: the copy is read at launch, before any fetch, off the main thread.
        let beforeRelaunch = Programme.decodes
        let next = model(server.url, clock: Self.midAfternoon, waitForCopy: false)
        XCTAssertFalse(next.schedule.loaded, "the copy on disk was read in the model's init, on the main thread")
        XCTAssertTrue(wait(5) { next.schedule.loaded }, "the copy on disk was never read")
        XCTAssertEqual(next.schedule.fetches, 0)
        XCTAssertEqual(next.schedule.version, Self.v1, "the relaunch did not read the copy on disk")
        XCTAssertGreaterThan(Programme.decodes.all, beforeRelaunch.all, "the launch's read decoded nothing")
        XCTAssertEqual(Programme.decodes.onMain, beforeRelaunch.onMain, "the launch's read decoded on the main thread")
        next.fetchSchedule("probe")
        XCTAssertTrue(wait(5) { next.schedule.last.hasPrefix("failed") }, "no server: \(next.schedule.last)")
        XCTAssertEqual(next.schedule.version, Self.v1)
        let (window, root) = try host(next)
        defer { window.isHidden = true }
        next.openSchedule()
        settle(0.6)
        try assertShown(next, root, "offline after a relaunch")
    }

    /// The Schedule shows the stored programme: its days and Saturday's 17 rows drawn, no empty state, and the list's
    /// content as drawn reads Saturday's rows and the copy's age.
    private func assertShown(_ m: AppModel, _ root: UIView, _ when: String) throws {
        XCTAssertNotNil(find("schedule.view", in: root), "\(when): no Schedule")
        XCTAssertNil(find("schedule.empty", in: root), "\(when): the empty state shows over a stored programme")
        XCTAssertNotNil(find("schedule.day.2026-12-05", in: root), "\(when): no days")
        XCTAssertEqual(m.scheduleView.board?.rows.count, 17, "\(when): Saturday is not drawn")
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        XCTAssertNotNil(find("schedule.row.211", in: list), "\(when): the stored programme is not shown")
        XCTAssertEqual(label("schedule.asof", in: list), "AS OF WED 10:57 PM · 30 SESSIONS")
    }

    /// When the app asks: at the front (and so at launch), on each link that comes up (not on one already up), and on
    /// a `status` that names a version other than the one held; never on one that names the same, or none.
    func testTheProgrammeIsAskedForAtTheFrontOnEachLinkAndOnANewVersion() throws {
        let server = try ScheduleServer(.programme(try Self.fixture("programme"), Self.v1))
        defer { server.close() }
        let m = model(server.url)
        m.foregrounded()
        XCTAssertTrue(wait(5) { m.schedule.version == Self.v1 && server.schedules.count == 1 }, "the front never fetched")
        m.linkChanged(.live)
        XCTAssertTrue(wait(5) { server.schedules.count == 2 && m.schedule.last == "same" }, "a link up never fetched")
        m.linkChanged(.live)
        settle(0.5)
        XCTAssertEqual(server.schedules.count, 2, "a link already up fetched again")
        m.linkChanged(.reconnecting)
        m.linkChanged(.live)
        // Inside 5 s of the last link's fetch it goes at the floor's end (`testALinkThatFlapsFetchesAtMostOnceInFiveSeconds`).
        XCTAssertTrue(wait(7) { server.schedules.count == 3 }, "a link back up never fetched")
        m.received(Data(#"{"type":"status","session_id":"s1","schedule":"\#(Self.v1)"}"#.utf8))
        m.received(Data(#"{"type":"status","session_id":"s1"}"#.utf8))
        settle(0.5)
        XCTAssertEqual(server.schedules.count, 3, "a status naming the version held, or none, fetched")
        m.received(Data(#"{"type":"status","session_id":"s1","schedule":"0123456789abcdef"}"#.utf8))
        XCTAssertTrue(wait(5) { server.schedules.count == 4 }, "a status naming another version never fetched")
        // `status` comes every second and keeps naming it (here a version the server never gives): one fetch, not
        // one a second.
        XCTAssertTrue(wait(5) { m.schedule.last == "same" }, "that fetch never ended: \(m.schedule.last)")
        for _ in 0..<5 {
            m.received(Data(#"{"type":"status","session_id":"s1","schedule":"0123456789abcdef"}"#.utf8))
        }
        settle(0.8)
        XCTAssertEqual(server.schedules.count, 4, "a status that keeps naming a version fetched again at once")
        m.linkChanged(.offline)
    }

    /// A refresh asked for while a fetch is out (the front, a link back up) goes once that fetch is done, whether it
    /// ended well or not. The review of f1b11ca (Astra, P2): a fetch that failed dropped the one asked for behind it,
    /// so a phone with no copy stayed empty on a working link until the next front or Start. With no copy and with a
    /// good one, by the front and by a link back up; and a fetch that fails costs no copy held.
    func testQueuedRefreshSurvivesFailure() throws {
        let v1 = try Self.fixture("programme")
        let v2 = try Self.programme(v1, version: "feedfacecafe0002", adding: Self.lateAddition)
        let file = try XCTUnwrap(ScheduleStore.file)
        ScheduleStore.timeout = 1
        for (copy, by) in [(false, "the front"), (false, "a link back up"), (true, "the front"), (true, "a link back up")] {
            let when = "\(copy ? "a good copy" : "no copy"), \(by)"
            try? FileManager.default.removeItem(at: file)
            if copy { try v1.write(to: file) }
            let server = try ScheduleServer(.hang)
            defer { server.close() }
            let m = model(server.url, clock: Self.midAfternoon)
            XCTAssertEqual(m.schedule.version, copy ? Self.v1 : nil, when)
            m.foregrounded()                                       // the launch's fetch: no answer comes
            XCTAssertTrue(wait(5) { server.schedules.count == 1 }, "\(when): the first fetch never went")
            // The link is good again, and the app is told so while that fetch is still out.
            server.set(copy ? .programme(v2, "feedfacecafe0002") : .programme(v1, Self.v1))
            if by == "the front" {
                m.backgrounded()
                m.foregrounded()
            } else {
                m.linkChanged(.live)
            }
            XCTAssertEqual(m.schedule.fetches, 1, "\(when): a second fetch went beside the first")
            // Nothing more is asked of the app: no tap, no front, no link, no status.
            let wanted = copy ? "feedfacecafe0002" : Self.v1
            XCTAssertTrue(wait(8) { m.schedule.version == wanted },
                          "\(when): the fetch asked for meanwhile never ran: \(m.schedule.last), \(server.schedules.count) asked")
            XCTAssertEqual(m.schedule.last, "stored", when)
            XCTAssertEqual(server.schedules.count, 2, "\(when): fetches asked of the server")
            XCTAssertEqual(server.schedules.last?.ifNoneMatch, copy ? "\"\(Self.v1)\"" : nil,
                           "\(when): the fetch that failed cost the copy held")
            XCTAssertEqual(try Data(contentsOf: file), copy ? v2 : v1, "\(when): the copy on disk")
            let (window, root) = try host(m)
            defer { window.isHidden = true }
            m.openSchedule()
            settle(0.6)
            XCTAssertNil(find("schedule.empty", in: root), "\(when): the empty state shows over the programme")
            XCTAssertEqual(m.scheduleView.board?.rows.count, copy ? 18 : 17, "\(when): Saturday is not drawn")
            let (listWindow, list) = try hostList(m)
            defer { listWindow.isHidden = true }
            XCTAssertNotNil(find("schedule.row.211", in: list), "\(when): the programme is not shown")
            XCTAssertEqual(find("schedule.row.218", in: list) != nil, copy, "\(when): the row added on Atlas")
            m.linkChanged(.offline)
        }
    }

    /// A fetch that ends well ends the long wait its failures set (Astra, P3): `status` starts a fetch again after
    /// the usual gap, never still held back by a failure the phone has recovered from.
    func testAGoodFetchEndsTheWaitItsFailuresSet() throws {
        let v1 = try Self.fixture("programme")
        let v2 = try Self.programme(v1, version: "feedfacecafe0002", adding: Self.lateAddition)
        let server = try ScheduleServer(.garbage)
        defer { server.close() }
        ScheduleStore.statusGap = 0.5
        defer { ScheduleStore.statusGap = 20 }
        let m = model(server.url, clock: Self.midAfternoon)
        for n in 1...6 {                                           // six failures: status would wait 32 s
            m.fetchSchedule("probe")
            XCTAssertTrue(wait(5) { server.schedules.count == n && m.schedule.last == "failed: not a programme" },
                          "failure \(n): \(m.schedule.last)")
            settle(0.3)                                            // that fetch is done before the next is asked for
        }
        XCTAssertEqual(m.schedule.fetches, 6)
        server.set(.programme(v1, Self.v1))
        m.linkChanged(.live)                                       // the link is back: the fetch lands
        XCTAssertTrue(wait(5) { m.schedule.version == Self.v1 }, "the good fetch never landed: \(m.schedule.last)")
        server.set(.programme(v2, "feedfacecafe0002"))             // then Atlas has a correction
        settle(0.7)
        m.received(Data(#"{"type":"status","session_id":"s1","schedule":"feedfacecafe0002"}"#.utf8))
        XCTAssertTrue(wait(5) { m.schedule.version == "feedfacecafe0002" },
                      "status was still held back by the old failures: \(m.schedule.last), \(server.schedules.count) asked")
        m.linkChanged(.offline)
    }

    // MARK: the screen
    //
    // A scroll view's content is out of a hostless bundle's accessibility tree (SwiftUI's HostingScrollView vends no
    // children there; Dec 3 run 5's dump). So the probes read what lies outside the list (the bar, the days, `↑ UPDATED`,
    // a page's bar) on the screen, the list's content as drawn (`ScheduleListBody` on the same model, the same board,
    // hosted alone: its rows, captions, countdowns and names, pressed as VoiceOver presses them), and the list's place
    // from its scroll view's offset.

    /// From the Menu at mid-afternoon: the row says `2 ON NOW`; the Schedule opens on today, rests with NOW at the
    /// list's top (EARLIER above it, out of view), zones and order as ruled, each row's state and countdown, names.
    func testTheZonesAndTheirOrderMidAfternoon() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        let m = model(live: true, clock: Self.midAfternoon)
        m.drawer = .menu
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        let door = try XCTUnwrap(find("schedule.open", in: root), "no Schedule row on the Menu")
        XCTAssertEqual(door.accessibilityValue, "2 ON NOW")
        press(door, "schedule.open") { m.openSchedule() }
        XCTAssertEqual(m.drawer, .schedule)
        settle(0.6)
        XCTAssertEqual(find("schedule.view", in: root)?.accessibilityValue, "2026-12-05")
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · SAT")
        XCTAssertEqual(find("schedule.day.2026-12-05", in: root)?.accessibilityValue, "on")
        XCTAssertEqual(find("schedule.day.2026-12-04", in: root)?.accessibilityValue, "off")
        XCTAssertNil(find("schedule.updated", in: root))
        let board = try XCTUnwrap(m.scheduleView.board)
        XCTAssertEqual(board.rows.map(\.id), Self.saturday)
        try assertRests(root, board, "at open")

        let (listWindow, list) = try hostList(m)
        defer { listWindow.isHidden = true }
        XCTAssertEqual(label("schedule.zone.earlier", in: list), "EARLIER · 9")
        XCTAssertEqual(label("schedule.zone.now", in: list), "A · NOW · 2")
        XCTAssertEqual(label("schedule.zone.next", in: list), "B · NEXT · IN 50 MIN")
        XCTAssertEqual(label("schedule.zone.later", in: list), "C · LATER · 4")
        XCTAssertEqual(rows(in: list), Self.saturday)
        let states = ["209": "ended", "211": "now", "210": "now", "212": "next", "213": "next", "214": "later"]
        for (id, state) in states { XCTAssertEqual(find("schedule.row.\(id)", in: list)?.accessibilityValue, state, id) }
        XCTAssertEqual(label("schedule.row.211.countdown", in: list), "NOW")
        XCTAssertEqual(label("schedule.row.212.countdown", in: list), "IN 50 MIN")
        XCTAssertEqual(label("schedule.row.214.countdown", in: list), "IN 1 H 35 MIN")
        XCTAssertEqual(label("schedule.row.209.countdown", in: list), "ENDED")
        XCTAssertEqual(label("schedule.row.211", in: list), Self.orchard)
        XCTAssertEqual(label("schedule.asof", in: list), "AS OF WED 10:57 PM · 30 SESSIONS")
        // Names: the panel's, each a page, as many as fit; one with no entry is plain text; a title that is the one
        // speaker's name opens their page from the whole row; nobody, nothing.
        let three = ["Hollis Farrant ›", "June Abernathy-Qi ›", "Ravi Solberg ›"]
        let fits = ScheduleRow.fit(three, width: 378)
        note("of 211's three names, \(fits) fit")
        for (i, slug) in ["hollis-farrant", "june-abernathy-qi", "ravi-solberg"].enumerated() {
            XCTAssertEqual(find("schedule.row.211.person.\(slug)", in: list) != nil, i < fits, "211: \(slug), \(fits) fit")
        }
        XCTAssertEqual(label("schedule.row.211.more", in: list), fits < 3 ? "\(3 - fits) more" : nil)
        XCTAssertNotNil(find("schedule.row.212.person.cosima-ferreira-lund", in: list))
        XCTAssertNil(ids(in: list).first { $0.hasPrefix("schedule.row.208.person.") }, "a name with no entry opens a page")
        XCTAssertNil(ids(in: list).first { $0.hasPrefix("schedule.row.215.person.") }, "a row with nobody opens a page")
        XCTAssertNotNil(find("schedule.row.214.person.tamsin-rook", in: list))
        note("214's line 3 counts \(label("schedule.row.214.more", in: list) ?? "none")")
    }

    /// A tap on a row's count (`+2`) shows the names that did not fit, in the same line; on the last of them the count
    /// reads `←` and a tap there shows the first again. On a narrow row, where three names take three turns: every
    /// name once on the way round, each still the key to its page, no row moving, the row keeping its place and
    /// height. On a row of the phone's width: the lightning talks' five names in two turns. A draw of the list starts
    /// every row from its first names.
    func testTheCountShowsTheNamesThatDidNotFit() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        let slugs = ["hollis-farrant", "june-abernathy-qi", "ravi-solberg"]
        let three = ["Hollis Farrant ›", "June Abernathy-Qi ›", "Ravi Solberg ›"]
        let narrow: CGFloat = 250
        let m = model(live: true, clock: Self.midAfternoon)
        m.openSchedule()
        let (window, list) = try hostList(m, width: narrow)
        defer { window.isHidden = true }
        let order = rows(in: list)
        let place = try XCTUnwrap(frame("schedule.row.211", in: list), "no row 211")
        let first = ScheduleRow.fit(three, width: narrow)
        XCTAssertLessThan(first, 3, "all three names fit a row of \(narrow): nothing to turn to")
        var seen: [String] = []
        var from = 0
        var turns = 0
        while turns < 4 {
            let rest = Array(three.dropFirst(from))
            let shown = ScheduleRow.fit(rest, width: narrow, back: from > 0)
            let left = rest.count - shown
            let here = slugs.filter { find("schedule.row.211.person.\($0)", in: list) != nil }
            XCTAssertEqual(here, Array(slugs[from..<(from + shown)]), "turn \(turns): the names shown")
            seen += here
            let count = try XCTUnwrap(find("schedule.row.211.more", in: list), "turn \(turns): no count")
            XCTAssertEqual(count.accessibilityLabel, left > 0 ? "\(left) more" : "first names", "turn \(turns)")
            XCTAssertEqual(count.accessibilityFrame.height, 44, accuracy: 1, "turn \(turns): the count's key is 44 pt high")
            XCTAssertEqual(frame("schedule.row.211", in: list), place, "turn \(turns): row 211 moved")
            XCTAssertEqual(rows(in: list), order, "turn \(turns): a row changed place")
            press(count, "211's count, turn \(turns)") { m.scheduleView.turn("211", to: left > 0 ? from + shown : 0) }
            turns += 1
            if left == 0 { break }
            from += shown
        }
        XCTAssertEqual(seen, slugs, "every name once on the way round")
        XCTAssertGreaterThan(turns, 1, "the line never turned")
        note("at \(Int(narrow)) pt, 211's three names take \(turns) turns")
        // Round again at the first names, with nothing kept.
        XCTAssertNil(m.scheduleView.turned["211"], "back at the first names, a turn is still kept")
        XCTAssertNotNil(find("schedule.row.211.person.hollis-farrant", in: list), "the first name is not back")
        XCTAssertEqual(label("schedule.row.211.more", in: list), "\(3 - first) more")
        // A name on a turned line is the key to its own page; a draw of the list starts from the first names.
        m.scheduleView.turn("211", to: first)
        settle(0.2)
        XCTAssertNil(find("schedule.row.211.person.hollis-farrant", in: list), "turned, the first name is still shown")
        let next = slugs[first]
        let key = try XCTUnwrap(find("schedule.row.211.person.\(next)", in: list), "turned: no key for \(next)")
        press(key, "211's \(next), turned") { m.openProgrammePerson(next) }
        XCTAssertEqual(m.scheduleView.page, next, "a name on a turned line opens another page")
        m.scheduleView.page = nil
        XCTAssertEqual(m.scheduleView.turned["211"], first, "a page opened and closed turned the line back")
        m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        settle(0.2)
        XCTAssertTrue(m.scheduleView.turned.isEmpty, "a draw kept a turned line")

        // The phone's width: five names, two with pages, three without.
        let five = ["Tamsin Rook ›", "Yusuf Brandt ›", "Oleander Pike", "Halvard Eng", "Noor Castellane"]
        let (wideWindow, wide) = try hostList(m)
        defer { wideWindow.isHidden = true }
        let lead = ScheduleRow.fit(five, width: 378)
        let after = ScheduleRow.fit(Array(five.dropFirst(lead)), width: 378, back: true)
        XCTAssertLessThan(lead, 5, "all five names fit a row of 378")
        let wideCount = try XCTUnwrap(find("schedule.row.214.more", in: wide), "214 has no count")
        XCTAssertEqual(wideCount.accessibilityLabel, "\(5 - lead) more")
        XCTAssertNotNil(find("schedule.row.214.person.tamsin-rook", in: wide))
        let spot = try XCTUnwrap(frame("schedule.row.214", in: wide))
        press(wideCount, "214's count") { m.scheduleView.turn("214", to: lead) }
        XCTAssertEqual(m.scheduleView.turned["214"], lead)
        XCTAssertEqual(label("schedule.row.214.more", in: wide), 5 - lead - after > 0 ? "\(5 - lead - after) more" : "first names")
        XCTAssertNil(find("schedule.row.214.person.tamsin-rook", in: wide), "turned, the first name is still a key")
        XCTAssertEqual(frame("schedule.row.214", in: wide), spot, "214 moved when its line turned")
        note("at 378 pt, 214 shows \(lead) of five, then \(after), its count then \(label("schedule.row.214.more", in: wide) ?? "none")")
    }

    /// A day's cell draws that day in one zone from the top, and back on today it rests at NOW again. A name opens
    /// that person's page over the Schedule (label PERSON, the box live); CLOSE comes back to the list where it was,
    /// scrolled away from its resting place. One person on a row: the whole row opens their page.
    func testADayAndANamesPageAndCloseBackToWhereItWas() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        let m = model(live: true, clock: Self.midAfternoon)
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openSchedule()
        settle(0.6)
        press(try XCTUnwrap(find("schedule.day.2026-12-04", in: root)), "schedule.day.2026-12-04") {
            m.scheduleView.pick("2026-12-04", m.schedule.programme, now: TalkClock.now())
        }
        settle(0.5)
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · FRI")
        XCTAssertEqual(find("schedule.day.2026-12-04", in: root)?.accessibilityValue, "on")
        let friday = try XCTUnwrap(m.scheduleView.board)
        XCTAssertEqual(friday.zones.map(\.kind), [.day])
        XCTAssertEqual(friday.rows.map(\.id), ["101", "102", "103", "104", "105", "106", "107", "108"])
        try assertRests(root, friday, "on another day")
        do {
            let (listWindow, list) = try hostList(m)
            defer { listWindow.isHidden = true }
            XCTAssertEqual(label("schedule.zone.day", in: list), "A · FRIDAY · 8")
            XCTAssertEqual(rows(in: list), friday.rows.map(\.id))
            XCTAssertEqual(find("schedule.row.103", in: list)?.accessibilityValue, "ended")
        }
        press(try XCTUnwrap(find("schedule.day.2026-12-05", in: root)), "schedule.day.2026-12-05") {
            m.scheduleView.pick("2026-12-05", m.schedule.programme, now: TalkClock.now())
        }
        settle(0.5)
        try assertRests(root, try XCTUnwrap(m.scheduleView.board), "back on today")

        // Away from the resting place: the list's very top, EARLIER in view.
        m.scheduleView.showTop()
        settle(0.5)
        let before = try XCTUnwrap(offset(root), "no list")
        XCTAssertEqual(before, 0, accuracy: 1, "the list did not go to its top")

        let (listWindow, list) = try hostList(m)
        defer { listWindow.isHidden = true }
        let name = try XCTUnwrap(find("schedule.row.211.person.june-abernathy-qi", in: list))
        press(name, "schedule.row.211.person.june-abernathy-qi") { m.openProgrammePerson("june-abernathy-qi") }
        settle(0.5)
        XCTAssertEqual(m.scheduleView.page, "june-abernathy-qi")
        let page = try XCTUnwrap(find("full.card", in: root), "the person's page did not open")
        XCTAssertEqual(page.accessibilityValue, "schedule.june-abernathy-qi")
        XCTAssertEqual(label("full.kind", in: root), "PERSON")
        XCTAssertNil(find("schedule.view", in: root), "the Schedule is still in reach under the page")
        // The box's SEND (its field is a text view the hostless tree does not name).
        XCTAssertNotNil(find("chat.send", in: root), "live: the box (a line with no card) is missing")
        XCTAssertNotNil(find("record.toggle", in: root), "live: the page's recording key is missing")

        press(try XCTUnwrap(find("full.close", in: root)), "full.close") { m.scheduleView.page = nil }
        settle(0.5)
        XCTAssertNil(m.scheduleView.page)
        XCTAssertEqual(m.drawer, .schedule, "CLOSE left the Schedule")
        XCTAssertNotNil(find("schedule.view", in: root))
        XCTAssertEqual(try XCTUnwrap(offset(root)), before, accuracy: 1, "CLOSE did not come back to the list where it was")

        // One person on a row: the whole row opens their page.
        press(try XCTUnwrap(find("schedule.row.209.person.esme-achterberg", in: list)), "schedule.row.209 (whole row)") {
            m.openProgrammePerson("esme-achterberg")
        }
        settle(0.4)
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.esme-achterberg")
        m.scheduleView.page = nil
        settle(0.3)

        // ← MENU goes back to the Menu.
        press(try XCTUnwrap(find("menu.back", in: root)), "menu.back") { m.drawer = .menu }
        settle(0.4)
        XCTAssertEqual(m.drawer, .menu)
        XCTAssertNotNil(find("schedule.open", in: root))
    }

    /// A line typed on a person's page from the Schedule (the design keeper, Thu Dec 3): the box asks about them by
    /// name; the line goes as CHAT's own, a `say` with no `about` that says whose page it was typed on (`About June
    /// Abernathy-Qi: <his words>`), and shows that way in CHAT; the page and the Schedule give way to that
    /// conversation. Off the record nothing goes and the page stays. A real session against the chat probes' server.
    func testALineFromAPersonsPageSaysWhoseItIsAndOpensItsConversation() throws {
        XCTAssertEqual(CardPage.boxWords(onRecord: true, own: false, subject: "June Abernathy-Qi", given: true),
                       "Ask about June Abernathy-Qi")
        XCTAssertEqual(CardPage.boxWords(onRecord: true, own: false,
                                         subject: "Maximiliana Wolfeschlegelstein-Hohenzollern", given: true),
                       "Ask about Maximiliana Wolfeschlegelst…", "a long name is cut to keep one line")
        XCTAssertEqual(CardPage.boxWords(onRecord: false, own: false, subject: "June Abernathy-Qi", given: true),
                       "Off the record · nothing is sent")

        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        // Recorders are one list for the whole process (W13ChatProbes' set-up): none left from another probe.
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        defer {
            for engine in Recorders.shared.recording { engine.end(then: {}) }
            try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        }
        let tone = room.appendingPathComponent("room.wav")
        try Self.writeTone(tone, seconds: 30)
        let server = try ChatServer()
        defer { server.close() }
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.server = server.url
        config.input = .file(tone)
        config.clock = Clock.parse(Self.midAfternoon)
        let m = AppModel(config: config)
        m.startSession()
        XCTAssertTrue(wait(10) { m.link == .live }, "the session never went live")

        m.openSchedule()
        m.openProgrammePerson("june-abernathy-qi")
        XCTAssertEqual(m.scheduleView.page, "june-abernathy-qi")
        let name = try XCTUnwrap(m.programmeCard("june-abernathy-qi")?.person?.name)
        XCTAssertEqual(name, "June Abernathy-Qi")

        m.toggleRecord()                                    // off the record: nothing goes, the page stays
        XCTAssertFalse(m.askAbout(name, "What should I ask her?"))
        XCTAssertEqual(m.scheduleView.page, "june-abernathy-qi")
        XCTAssertEqual(m.drawer, .schedule)
        XCTAssertNil(m.page)
        m.toggleRecord()
        XCTAssertFalse(m.askAbout(name, "   "), "nothing typed went")

        XCTAssertTrue(m.askAbout(name, "  What should I ask her?  "))
        let line = "About June Abernathy-Qi: What should I ask her?"
        let key = try XCTUnwrap(m.page, "its conversation's page did not open")
        XCTAssertEqual(m.card(for: key)?.text, line, "CHAT's card does not show the line as it was sent")
        XCTAssertEqual(m.threads[key]?.messages.map(\.text), [line])
        XCTAssertNil(m.scheduleView.page, "the person's page is still over the conversation")
        XCTAssertNil(m.drawer, "the Schedule is still over the conversation")
        let ref = try XCTUnwrap(m.threads[key]?.messages.first?.id)
        XCTAssertTrue(wait(10) { !server.says(ref).isEmpty }, "the line never reached the server")
        XCTAssertEqual(server.says(ref).count, 1, "the line went more than once")
        let say = try XCTUnwrap(server.says(ref).first?.message)
        XCTAssertEqual(say["text"] as? String, line)
        XCTAssertNil(say["about"], "a line from a person's page belongs to no card")
    }

    /// A page open when a programme arrives that no longer names that person (the review of 0fa611f): the page is of
    /// the programme drawn, so it still shows; once the list is drawn from the newer programme the page is closed and
    /// the Schedule in reach, never a sheet that takes no touch under a page that draws nothing.
    func testAPageOutlivesAProgrammeThatDropsItsPerson() throws {
        let v1 = try Self.fixture("programme")
        try v1.write(to: try XCTUnwrap(ScheduleStore.file))
        let v2 = try Self.programme(v1, version: "feedfacecafe0003", without: "june-abernathy-qi")
        let server = try ScheduleServer(.programme(v2, "feedfacecafe0003"))
        defer { server.close() }
        let m = model(server.url, live: true, clock: Self.midAfternoon)
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openSchedule()
        settle(0.6)
        m.openProgrammePerson("june-abernathy-qi")
        settle(0.5)
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.june-abernathy-qi")

        m.received(Data(#"{"type":"status","session_id":"s1","schedule":"feedfacecafe0003"}"#.utf8))
        XCTAssertTrue(wait(5) { m.schedule.version == "feedfacecafe0003" }, "v2 never arrived: \(m.schedule.last)")
        settle(0.4)
        XCTAssertNil(m.schedule.programme?.speaker("june-abernathy-qi"), "the newer programme still names them")
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.june-abernathy-qi",
                       "the open page went with the programme that arrived")
        XCTAssertNil(find("schedule.view", in: root), "the Schedule is in reach under an open page")

        // The list drawn again from the newer programme (the front after the background) with the page still open:
        // the page closes and the Schedule is in reach.
        m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        settle(0.5)
        XCTAssertNil(m.scheduleView.page)
        XCTAssertNil(find("full.card", in: root), "a page of nobody is over the Schedule")
        XCTAssertNotNil(find("schedule.view", in: root), "the Schedule is out of reach with no page over it")
        m.openProgrammePerson("june-abernathy-qi")
        XCTAssertNil(m.scheduleView.page, "a page opened for someone the programme does not name")
    }

    /// The Schedule's times are the conference's (the programme's `zone`) whatever zone the phone is set to (the
    /// review of 0fa611f): the Menu's value, a row's time, the day it opens on and the last line.
    func testTheTimesAreTheConferencesWhateverThePhonesZone() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        NSTimeZone.default = try XCTUnwrap(TimeZone(identifier: "America/New_York"))   // tearDown puts the zone back
        let m = model(live: true, clock: "2026-12-05T16:20:00-08:00")
        let programme = try XCTUnwrap(m.schedule.programme)
        XCTAssertEqual(programme.timeZone.identifier, "America/Los_Angeles")
        XCTAssertEqual(m.scheduleDoor, "NEXT 4:30 PM", "the Menu's value is not on the conference's clock")
        let row = try XCTUnwrap(programme.sessions.first { $0.id == "212" })
        let span = ScheduleBoard.span(row, zone: programme.timeZone)
        XCTAssertTrue(span.hasPrefix("4:30–"), "a row's time is not on the conference's clock: \(span)")

        // Saturday 10:30 PM at the conference is already Sunday on this phone's clock.
        TalkClock.set(Clock.parse("2026-12-05T22:30:00-08:00"))
        XCTAssertEqual(m.scheduleDoor, "NEXT SUN 9:00 AM")
        m.openSchedule()
        XCTAssertEqual(m.scheduleView.day, "2026-12-05", "it did not open on the conference's today")
        let (window, list) = try hostList(m)
        defer { window.isHidden = true }
        XCTAssertEqual(label("schedule.asof", in: list), "AS OF WED 10:57 PM · 30 SESSIONS")
    }

    /// Left open across midnight on the conference's clock (the phone set to New York, where midnight came three
    /// hours before): today's square moves to the new day's cell and the Menu row's value is read again, by the clock
    /// alone, while the list stays as drawn (its zones and order, the day shown, the bar's label: the design keeper,
    /// Thu Dec 3, 2:03 PM, "the square is a fact about the clock, not the list"). With the Menu open the row's value
    /// follows a session's end too.
    func testTodaysSquareAndTheMenuRowFollowTheClock() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        NSTimeZone.default = try XCTUnwrap(TimeZone(identifier: "America/New_York"))   // tearDown puts the zone back
        do {
            let night = "2026-12-04T23:59:53-08:00"
            let menu = model(live: true, clock: night)
            menu.drawer = .menu
            let open = model(live: true, clock: night)
            let (menuWindow, menuRoot) = try host(menu)
            defer { menuWindow.isHidden = true }
            let (window, root) = try host(open)
            defer { window.isHidden = true }
            open.openSchedule()
            settle(0.4)
            let midnight = try XCTUnwrap(Clock.parse("2026-12-05T00:00:00-08:00"))
            XCTAssertLessThan(TalkClock.now(), midnight, "the set-up ran past midnight")
            XCTAssertEqual(find("schedule.open", in: menuRoot)?.accessibilityValue, "NEXT SAT 8:30 AM")
            XCTAssertEqual(find("schedule.days", in: root)?.accessibilityValue, "2026-12-04", "today's square is not Friday's")
            XCTAssertEqual(find("schedule.day.2026-12-04", in: root)?.accessibilityValue, "on")
            let drawn = try XCTUnwrap(open.scheduleView.board)
            let draws = open.scheduleView.redraws
            XCTAssertTrue(wait(12) { find("schedule.days", in: root)?.accessibilityValue == "2026-12-05" },
                          "today's square did not move at midnight: \(find("schedule.days", in: root)?.accessibilityValue ?? "none")")
            XCTAssertTrue(wait(3) { find("schedule.open", in: menuRoot)?.accessibilityValue == "NEXT 8:30 AM" },
                          "the Menu row was not read again at midnight: \(find("schedule.open", in: menuRoot)?.accessibilityValue ?? "none")")
            XCTAssertEqual(open.scheduleView.board, drawn, "the list was made again at midnight")
            XCTAssertEqual(open.scheduleView.redraws, draws, "the list was drawn again at midnight")
            XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · FRI", "the bar's label left the day shown")
            XCTAssertEqual(find("schedule.day.2026-12-04", in: root)?.accessibilityValue, "on", "the day shown changed")
        }
        // A session's end with the Menu open: 210 ends at 4:00 PM, 211 runs on.
        let afternoon = model(live: true, clock: "2026-12-05T15:59:52-08:00")
        afternoon.drawer = .menu
        let (window, root) = try host(afternoon)
        defer { window.isHidden = true }
        XCTAssertLessThan(TalkClock.now(), try XCTUnwrap(Clock.parse("2026-12-05T16:00:00-08:00")), "the set-up ran past 4 PM")
        XCTAssertEqual(find("schedule.open", in: root)?.accessibilityValue, "2 ON NOW")
        XCTAssertTrue(wait(12) { find("schedule.open", in: root)?.accessibilityValue == "1 ON NOW" },
                      "the Menu row was not read again at an end: \(find("schedule.open", in: root)?.accessibilityValue ?? "none")")
    }

    /// The start screen: the Schedule from its Menu, no session. A person's page there has no box and no recording
    /// key, and a person in full there has no SHARE MY CONTACT; `← MENU` comes back to its Menu. At the front an
    /// open Schedule is drawn again by the clock.
    func testFromTheStartScreenAndAtTheFront() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        let m = model(clock: Self.midAfternoon)
        let (window, root) = try host(m, menu: true)
        defer { window.isHidden = true }
        let door = try XCTUnwrap(find("schedule.open", in: root), "no Schedule row on the start screen's Menu")
        XCTAssertEqual(door.accessibilityValue, "2 ON NOW")
        press(door, "schedule.open (start)") { m.openSchedule() }
        settle(0.6)
        try assertRests(root, try XCTUnwrap(m.scheduleView.board), "on the start screen")
        m.openProgrammePerson("ravi-solberg")
        settle(0.5)
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.ravi-solberg")
        XCTAssertEqual(label("full.kind", in: root), "PERSON")
        XCTAssertNil(find("chat.send", in: root), "start screen: a box with no session")
        XCTAssertNil(find("record.toggle", in: root), "start screen: a recording key with no session")
        m.scheduleView.page = nil
        settle(0.3)
        // His key (SHARE MY CONTACT) among a person's keys only with a session (CardPage gives `myCard` false on the
        // start screen).
        let card = try XCTUnwrap(m.programmeCard("ravi-solberg"))
        for mine in [false, true] {
            let (bodyWindow, body) = try hostView(CardBody(card: card, model: m, key: card.id, myCard: mine))
            XCTAssertEqual(find("full.leave", in: body) != nil, mine, "SHARE MY CONTACT with myCard \(mine)")
            XCTAssertNotNil(find("full.name", in: body))
            bodyWindow.isHidden = true
        }

        // Back from inactive alone (Control Center, an alert over the app): nothing is drawn again, nothing moves.
        TalkClock.set(Clock.parse("2026-12-05T16:31:00-08:00"))
        let draws = m.scheduleView.redraws
        m.foregrounded()
        settle(0.4)
        XCTAssertEqual(m.scheduleView.redraws, draws, "back from inactive alone drew the list again")
        // At the front after the background (and the clock moved on): drawn again.
        m.backgrounded()
        m.foregrounded()
        settle(0.6)
        XCTAssertEqual(m.scheduleView.redraws, draws + 1)
        let board = try XCTUnwrap(m.scheduleView.board)
        XCTAssertEqual(board.zones.first { $0.kind == .now }?.rows.map(\.id), ["212", "213"])
        XCTAssertEqual(board.state(of: board.rows.first { $0.id == "211" }!, in: board.zones[0]), "ended")
        try assertRests(root, board, "at the front")

        // A newer programme held: `↑ UPDATED` in the bar's label place here too; a tap draws it and the label is back.
        let v2 = try Self.programme(try Self.fixture("programme"), version: "feedfacecafe0002", adding: Self.lateAddition)
        try v2.write(to: try XCTUnwrap(ScheduleStore.file))
        m.schedule.load()
        settle(0.4)
        try assertUpdatedInTheBar(root, "on the start screen")
        press(try XCTUnwrap(find("schedule.updated", in: root)), "schedule.updated (start)") {
            m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now())
        }
        settle(0.4)
        XCTAssertNil(find("schedule.updated", in: root))
        XCTAssertEqual(m.scheduleView.board?.version, "feedfacecafe0002")
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · SAT", "the bar's label is not back after ↑ UPDATED")

        press(try XCTUnwrap(find("menu.back", in: root)), "menu.back (start)") { m.drawer = nil }
        settle(0.4)
        XCTAssertNil(m.drawer)
        XCTAssertNotNil(find("menu.view", in: root), "← MENU did not come back to the start screen's Menu")
    }

    /// While open the order is frozen: the countdowns are read again on the minute by the clock alone and change in
    /// place, a start or an end shows only in its countdown, and a new programme is not drawn in: `↑ UPDATED` says so,
    /// in the bar's label place (over no row, the list at rest or scrolled), and a tap draws it from the resting place
    /// and the label is back.
    func testTheOrderHoldsWhileOpenAndUpdatedDrawsTheNewProgramme() throws {
        let v1 = try Self.fixture("programme")
        try v1.write(to: try XCTUnwrap(ScheduleStore.file))
        let v2 = try Self.programme(v1, version: "feedfacecafe0002", adding: Self.lateAddition)
        let server = try ScheduleServer(.programme(v2, "feedfacecafe0002"))
        defer { server.close() }
        let m = model(server.url, live: true, clock: "2026-12-05T15:40:57-08:00")
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openSchedule()
        settle(0.6)
        let drawn = try XCTUnwrap(m.scheduleView.board)
        let place = try XCTUnwrap(offset(root), "no list")
        // The minute's tick (15:41:00), by the clock alone.
        let minute = try XCTUnwrap(Clock.parse("2026-12-05T15:41:00-08:00"))
        XCTAssertTrue(wait(6) { m.scheduleView.counted >= minute }, "the countdowns were not read again on the minute")
        let (firstWindow, first) = try hostList(m)
        defer { firstWindow.isHidden = true }
        XCTAssertEqual(label("schedule.row.212.countdown", in: first), "IN 49 MIN")
        XCTAssertEqual(label("schedule.zone.next", in: first), "B · NEXT · IN 49 MIN")
        let order = rows(in: first)
        let frames = Dictionary(uniqueKeysWithValues: order.map { ($0, frame("schedule.row.\($0)", in: first)) })

        // A new programme arrives (status names it): held, not drawn in.
        m.received(Data(#"{"type":"status","session_id":"s1","schedule":"feedfacecafe0002"}"#.utf8))
        XCTAssertTrue(wait(5) { m.schedule.version == "feedfacecafe0002" }, "v2 never arrived: \(m.schedule.last)")
        settle(0.4)
        let key = try XCTUnwrap(find("schedule.updated", in: root), "no ↑ UPDATED")
        XCTAssertEqual(m.scheduleView.board, drawn, "the new programme was drawn in while open")
        XCTAssertEqual(try XCTUnwrap(offset(root)), place, accuracy: 0.5, "the list moved when a programme arrived")
        try assertUpdatedInTheBar(root, "while open")

        // 50 minutes on: starts and ends show in the countdowns, in place; nothing moves.
        TalkClock.set(Clock.parse("2026-12-05T16:30:30-08:00"))
        m.scheduleView.tick()
        settle(0.4)
        XCTAssertEqual(m.scheduleView.board, drawn, "a row changed zone with the clock")
        XCTAssertEqual(try XCTUnwrap(offset(root)), place, accuracy: 0.5, "the list moved with the clock")
        let (laterWindow, later) = try hostList(m)
        defer { laterWindow.isHidden = true }
        XCTAssertEqual(label("schedule.row.212.countdown", in: later), "NOW")
        XCTAssertEqual(label("schedule.row.210.countdown", in: later), "ENDED")
        XCTAssertEqual(label("schedule.row.211.countdown", in: later), "ENDED")
        XCTAssertEqual(rows(in: later), order, "the order moved with the clock")
        XCTAssertEqual(find("schedule.row.212", in: later)?.accessibilityValue, "next", "a row changed zone while open")
        XCTAssertEqual(find("schedule.row.210", in: later)?.accessibilityValue, "now")
        for (id, was) in frames {
            XCTAssertEqual(frame("schedule.row.\(id)", in: later)?.minY ?? -1, was?.minY ?? -2, accuracy: 0.5,
                           "\(id) moved as its countdown changed")
        }
        XCTAssertEqual(label("schedule.asof", in: later), "AS OF WED 10:57 PM · 30 SESSIONS")

        // Scrolled so a row lies at the list's top (EARLIER's last, 209: its countdown where the key lay over the list
        // before): the key stays in the bar, where it was.
        let keyAt = key.accessibilityFrame
        let scroll = try XCTUnwrap(listScroll(root), "no list")
        let rowAtTop = ScheduleList.restOffset(drawn) - ScheduleList.rowHeight
        scroll.contentOffset.y = rowAtTop - scroll.adjustedContentInset.top
        settle(0.4)
        XCTAssertEqual(try XCTUnwrap(offset(root)), rowAtTop, accuracy: 1, "the list did not scroll")
        let scrolledKey = try XCTUnwrap(find("schedule.updated", in: root), "↑ UPDATED went with a scroll")
        XCTAssertEqual(scrolledKey.accessibilityFrame, keyAt, "↑ UPDATED moved with the list")
        try assertUpdatedInTheBar(root, "scrolled")

        press(scrolledKey, "schedule.updated") { m.scheduleView.redraw(m.schedule.programme, now: TalkClock.now()) }
        settle(0.6)
        XCTAssertNil(find("schedule.updated", in: root))
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · SAT", "the bar's label is not back after ↑ UPDATED")
        let fresh = try XCTUnwrap(m.scheduleView.board)
        XCTAssertEqual(fresh.version, "feedfacecafe0002")
        try assertRests(root, fresh, "after ↑ UPDATED")
        let (freshWindow, redrawn) = try hostList(m)
        defer { freshWindow.isHidden = true }
        XCTAssertEqual(find("schedule.row.218", in: redrawn)?.accessibilityValue, "next")
        XCTAssertEqual(find("schedule.row.212", in: redrawn)?.accessibilityValue, "now")
        XCTAssertEqual(find("schedule.row.213", in: redrawn)?.accessibilityValue, "now")
        XCTAssertEqual(find("schedule.row.211", in: redrawn)?.accessibilityValue, "ended")
        XCTAssertEqual(label("schedule.zone.next", in: redrawn), "B · NEXT · IN 30 MIN")
        XCTAssertEqual(label("schedule.asof", in: redrawn), "AS OF WED 10:57 PM · 31 SESSIONS")
    }

    /// No programme on the phone: no days, the two lines; the link down changes nothing. When one arrives while it is
    /// open, it is drawn (there is nothing to hold).
    func testTheEmptyStateAndAFirstProgrammeArriving() throws {
        let server = try ScheduleServer(.missing)
        defer { server.close() }
        let m = model(server.url)
        m.fetchSchedule("probe")
        XCTAssertTrue(wait(5) { m.schedule.last == "none" }, "no 404: \(m.schedule.last)")
        let (window, root) = try host(m, menu: true)
        defer { window.isHidden = true }
        XCTAssertEqual(find("schedule.open", in: root)?.accessibilityValue, "NOT ON THIS PHONE")
        m.openSchedule()
        settle(0.5)
        let empty = try XCTUnwrap(find("schedule.empty", in: root), "no empty state")
        XCTAssertTrue(empty.accessibilityLabel?.contains("NO SCHEDULE ON THIS PHONE YET") == true, empty.accessibilityLabel ?? "")
        XCTAssertTrue(empty.accessibilityLabel?.contains("It arrives the next time the phone reaches Atlas.") == true)
        XCTAssertNil(ids(in: root).first { $0.hasPrefix("schedule.day.") }, "days with no programme")
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE")

        server.set(.programme(try Self.fixture("programme"), Self.v1))
        m.fetchSchedule("probe")
        XCTAssertTrue(wait(5) { m.schedule.version == Self.v1 }, "the first programme never came: \(m.schedule.last)")
        settle(0.6)
        XCTAssertNil(find("schedule.empty", in: root), "the first programme was not drawn")
        XCTAssertNotNil(find("schedule.day.2026-12-04", in: root))
    }

    // MARK: the review of f1b11ca (Fable's five)

    /// ASK FAMILIAR on a named work, on a person's page from the Schedule (Fable 1): the page has no card in the feed to
    /// file the question under, so it goes as the page's box sends a line: CHAT's own, the newest card, nothing counted
    /// on LATEST, and the page and the Schedule give way to its conversation. CHAT's empty page opened and closed with
    /// nothing sent, cards since, leaves no mark on where it lands.
    func testANamedWorkAskedFromAPersonsPageIsTheNewestCard() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = try liveSession(server)
        defer { endRecorders() }
        m.openPage(nil)                                     // CHAT's empty page, closed with nothing sent
        m.closePage()
        for id in ["c1", "c2"] {
            m.received(try JSONSerialization.data(withJSONObject: [
                "type": "card", "id": id, "kind": "fact", "text": "The first cut is at noon.", "emitted_at": Clock.stamp()]))
        }
        XCTAssertEqual(m.cards.suffix(2).map(\.id), ["c1", "c2"], "the cards did not come")

        m.openSchedule()
        m.openProgrammePerson("june-abernathy-qi")
        XCTAssertEqual(m.scheduleView.page, "june-abernathy-qi")
        let name = try XCTUnwrap(m.programmeCard("june-abernathy-qi")?.person?.name)
        let question = CardBody.question("Spore Prints", person: name)
        // What the work panel's ASK FAMILIAR sends, on the page's key.
        XCTAssertTrue(m.ask(question, on: "schedule.june-abernathy-qi"))
        let key = try XCTUnwrap(m.page, "its conversation's page did not open")
        XCTAssertEqual(m.cards.last?.id, key, "the question was filed under cards that came before it: \(m.cards.map(\.id))")
        XCTAssertEqual(m.missed, 0, "LATEST counts cards older than the question")
        XCTAssertEqual(m.threads[key]?.messages.map(\.text), [question])
        XCTAssertNil(m.scheduleView.page, "the person's page is still over the conversation")
        XCTAssertNil(m.drawer, "the Schedule is still over the conversation")
        let ref = try XCTUnwrap(m.threads[key]?.messages.first?.id)
        XCTAssertTrue(wait(10) { !server.says(ref).isEmpty }, "the question never reached the server")
        XCTAssertNil(server.says(ref).first?.message["about"], "a question from a person's page belongs to no card")
    }

    /// A session that ends by itself with the Schedule open (Fable 2: `familiar stop` on Atlas, the engine's own end):
    /// the start screen shows, the Schedule and the person's page on it gone with the session; its Menu opens the
    /// Schedule again on a list, no page over it. Both ways a session leaves the screen: the engine's end
    /// (`sessionEnded`) and the start screen at End or at the front (`leaveForStart`, here a screen found at the
    /// front with no engine).
    func testASessionThatEndsUnderTheScheduleLeavesTheStartScreen() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        for how in ["the engine's end", "the start screen at the front"] {
            let m = model(live: true, clock: Self.midAfternoon)
            let (window, root) = try host(m)
            defer { window.isHidden = true }
            m.openSchedule()
            settle(0.5)
            m.openProgrammePerson("june-abernathy-qi")
            settle(0.5)
            XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.june-abernathy-qi", how)
            if how == "the engine's end" { m.sessionEnded() } else { m.foregrounded() }
            settle(0.6)
            XCTAssertEqual(m.screen, .start, "\(how): no start screen")
            XCTAssertNil(m.drawer, "\(how): the Schedule outlived the session")
            XCTAssertNil(m.scheduleView.page, "\(how): the person's page outlived the session")
            XCTAssertNil(find("full.card", in: root), "\(how): a person's page is over the start screen")
            XCTAssertNil(find("schedule.view", in: root), "\(how): the Schedule is over the start screen")
            m.openSchedule()
            settle(0.5)
            XCTAssertNotNil(find("schedule.view", in: root), "\(how): the start screen's Schedule does not open on its list")
            XCTAssertNil(find("full.card", in: root), "\(how): the Schedule opened under the old page")
        }
    }

    /// A person's page from the start screen's Schedule reads PERSON (Fable 3): there is no session, so nothing one
    /// left behind (off the record at its End, an ask still waiting) is said in its bar.
    func testAPersonsPageFromTheStartScreenReadsPerson() throws {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        let m = model(clock: Self.midAfternoon)
        m.toggleRecord()                                    // off the record at End: only a Start puts it back
        XCTAssertFalse(m.onRecord)
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openSchedule()
        settle(0.5)
        m.openProgrammePerson("ravi-solberg")
        settle(0.5)
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.ravi-solberg")
        XCTAssertEqual(label("full.kind", in: root), "PERSON", "off the record before End: the page's bar")
        m.toggleRecord()
        m.proposals = [Proposal(id: "p-left", agent: "gregorovich", text: "Say hello to Ravi?", emittedAt: Date(),
                                expiresAt: Date().addingTimeInterval(120))]
        settle(0.4)
        XCTAssertNil(find("full.asks", in: root), "an ask left from the session is said with no session")
        XCTAssertEqual(label("full.kind", in: root), "PERSON", "an ask left waiting at End: the page's bar")
    }

    /// SEND on a person's page from the Schedule puts the keyboard down so the answer has room, and the conversation's
    /// page it opens keeps it down (Fable 4), as CHAT's own SEND does. The control: CHAT's empty page opens with the
    /// keyboard up. *(D2)* That conversation's page, opened again, keeps it down too: a card's page opens to be read.
    func testTheConversationASendFromAPersonsPageOpensKeepsTheKeyboardDown() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = try liveSession(server)
        defer { endRecorders() }
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openPage(nil)
        XCTAssertTrue(wait(2) { typing(in: window) }, "the control: CHAT's empty page opened with the keyboard down")
        m.closePage()
        XCTAssertTrue(wait(2) { !typing(in: window) }, "the keyboard stayed up with CHAT's page closed")

        m.openSchedule()
        settle(0.5)
        m.openProgrammePerson("june-abernathy-qi")
        settle(0.5)
        XCTAssertEqual(find("full.card", in: root)?.accessibilityValue, "schedule.june-abernathy-qi")
        XCTAssertFalse(typing(in: window), "a person's page from the Schedule opened with the keyboard up")
        let name = try XCTUnwrap(m.programmeCard("june-abernathy-qi")?.person?.name)
        XCTAssertTrue(m.askAbout(name, "What should I ask her?"))     // what its SEND does
        let key = try XCTUnwrap(m.page)
        XCTAssertTrue(wait(2) { find("full.card", in: root)?.accessibilityValue == key }, "its conversation's page is not shown")
        settle(0.6)
        XCTAssertFalse(typing(in: window), "the keyboard came back up on the conversation's page")

        m.closePage()
        XCTAssertTrue(wait(2) { find("full.card", in: root) == nil }, "the conversation's page did not close")
        m.openPage(key)
        XCTAssertTrue(wait(2) { find("full.card", in: root)?.accessibilityValue == key }, "the conversation's page did not open again")
        settle(0.6)
        XCTAssertFalse(typing(in: window), "(D2) opened again, the conversation's page put the keyboard up by itself")
    }

    /// "To be announced" slots are never on and never next in the Menu row's value, as the server's own `on` and
    /// `next` leave them out (Fable 5); each is still drawn in its place in the list.
    func testATBASlotIsNeverOnOrNextInTheMenuRow() throws {
        let v1 = try Self.fixture("programme")
        let p = try XCTUnwrap(Programme.decode(v1))
        func at(_ text: String) -> Date { Clock.parse(text)! }
        XCTAssertEqual(p.sessions.first { $0.id == "207" }?.kind, "tba")
        // Saturday 1:10 PM: 207 (to be announced, Stage 1) and 208 (a workshop, Stage 2) both run.
        let onePM = at("2026-12-05T13:10:00-08:00")
        XCTAssertEqual(ScheduleBoard.door(p, now: onePM), "1 ON NOW", "the slot held on Stage 1 counts as on")
        let board = ScheduleBoard.make(p, day: "2026-12-05", now: onePM)
        XCTAssertEqual(board.zones.first { $0.kind == .now }?.rows.map(\.id), ["207", "208"], "the slot is not in its place")

        // A slot held at 11:30 on Stage 2, nothing on from 11:15: the next is lunch at noon, before it and while it runs.
        let held: [String: Any] = [
            "id": "219", "date": "2026-12-05", "start": "11:30", "end": "11:50", "starts_at": "2026-12-05T11:30:00-08:00",
            "ends_at": "2026-12-05T11:50:00-08:00", "stage": "Stage 2", "kind": "tba", "title": "To be announced",
            "label": "To be announced", "topic": "", "speakers": [], "description": "", "url": NSNull(), "tags": [],
            "going": NSNull()]
        let q = try XCTUnwrap(Programme.decode(try Self.programme(v1, version: "feedfacecafe0004", adding: held)))
        XCTAssertEqual(ScheduleBoard.door(q, now: at("2026-12-05T11:20:00-08:00")), "NEXT 12:00 PM", "the slot is next")
        XCTAssertEqual(ScheduleBoard.door(q, now: at("2026-12-05T11:40:00-08:00")), "NEXT 12:00 PM", "the slot is on")
        let morning = ScheduleBoard.make(q, day: "2026-12-05", now: at("2026-12-05T11:40:00-08:00"))
        XCTAssertEqual(morning.zones.first { $0.kind == .now }?.rows.map(\.id), ["219"], "the slot is not in its place")
        // The rest as it was.
        XCTAssertEqual(ScheduleBoard.door(p, now: at(Self.midAfternoon)), "2 ON NOW")
        XCTAssertEqual(ScheduleBoard.door(p, now: at("2026-12-05T16:20:00-08:00")), "NEXT 4:30 PM")
    }

    // MARK: the coordinator's four, Dec 3 (the design keeper's 3:12 PM, Merge's verifier notes 15 and 16)

    /// LEAVE? · CLOSE on the Schedule's bar in a live session (the design keeper, Dec 3, 3:12 PM): while an ask for no
    /// AIs waits it takes the bar's label's place, before `↑ UPDATED` and `SCHEDULE · SAT`, as on the Transcript's and
    /// Tech's bars (`AskWaiting`, `menu.leave_ask`); never on the start screen's Schedule, which has no session.
    func testTheSchedulesBarSaysLeaveCloseInALiveSession() throws {
        let v1 = try Self.fixture("programme")
        try v1.write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        let m = model(live: true, clock: Self.midAfternoon)
        let (window, root) = try host(m)
        defer { window.isHidden = true }
        m.openSchedule()
        settle(0.5)
        XCTAssertEqual(label("schedule.label", in: root), "SCHEDULE · SAT")
        XCTAssertNil(find("menu.leave_ask", in: root))
        m.received(Self.askEvent)
        XCTAssertTrue(wait(3) { m.askWaiting }, "the ask showed no card")
        settle(0.4)
        XCTAssertEqual(label("menu.leave_ask", in: root), "LEAVE? · CLOSE", "the Schedule's bar does not say an ask waits")
        XCTAssertNil(find("schedule.label", in: root), "the bar's label shows beside LEAVE? · CLOSE")
        // Before `↑ UPDATED` too.
        try Self.programme(v1, version: "feedfacecafe0002", adding: Self.lateAddition).write(to: try XCTUnwrap(ScheduleStore.file))
        m.schedule.load()
        settle(0.4)
        XCTAssertTrue(m.scheduleView.updated(m.schedule.programme), "no newer programme held")
        XCTAssertNotNil(find("menu.leave_ask", in: root), "↑ UPDATED took LEAVE? · CLOSE's place")
        XCTAssertNil(find("schedule.updated", in: root), "↑ UPDATED shows beside LEAVE? · CLOSE")

        // The start screen's Schedule (an ask still in the model): never.
        m.screen = .start
        settle(0.6)
        XCTAssertTrue(m.askWaiting)
        XCTAssertEqual(m.drawer, .schedule)
        XCTAssertNotNil(find("menu.back", in: root), "the start screen's Schedule is not open")
        XCTAssertNil(find("menu.leave_ask", in: root), "the start screen's Schedule says an ask waits")
    }

    /// Opening the Schedule with no programme held asks for one (Merge's verifier, note 16), so the empty state does
    /// not wait for the next front or link; what comes is drawn. With one held, opening asks nothing.
    func testOpeningTheScheduleWithNoProgrammeAsksForOne() throws {
        let server = try ScheduleServer(.programme(try Self.fixture("programme"), Self.v1))
        defer { server.close() }
        let m = model(server.url, clock: Self.midAfternoon)
        XCTAssertNil(m.schedule.programme)
        let (window, root) = try host(m, menu: true)
        defer { window.isHidden = true }
        m.openSchedule()
        XCTAssertTrue(wait(5) { m.schedule.version == Self.v1 },
                      "opening with no programme asked for none: \(server.schedules.count) asked, \(m.schedule.last)")
        XCTAssertEqual(server.schedules.count, 1)
        settle(0.6)
        XCTAssertNil(find("schedule.empty", in: root), "the programme that came was not drawn")
        XCTAssertEqual(m.scheduleView.board?.rows.count, 17)
        m.drawer = nil
        settle(0.3)
        m.openSchedule()
        settle(0.6)
        XCTAssertEqual(server.schedules.count, 1, "opening with a programme held fetched")
    }

    /// A link that flaps (Merge's verifier, note 15): the fetches links coming up start are 5 s apart at least, so a
    /// flapping link cannot drive back-to-back fetches; those that came up inside the floor are not lost but fetch once,
    /// at its end. The front is not held by it.
    func testALinkThatFlapsFetchesAtMostOnceInFiveSeconds() throws {
        let server = try ScheduleServer(.programme(try Self.fixture("programme"), Self.v1))
        defer { server.close() }
        let m = model(server.url, clock: Self.midAfternoon)
        let start = Date()
        m.linkChanged(.live)
        XCTAssertTrue(wait(3) { server.schedules.count == 1 && m.schedule.version == Self.v1 }, "a link up never fetched")
        for _ in 0..<4 {
            m.linkChanged(.reconnecting)
            m.linkChanged(.live)
            settle(0.2)
        }
        settle(max(0, 3.5 - Date().timeIntervalSince(start)))
        XCTAssertEqual(server.schedules.count, 1, "a flapping link fetched inside 5 s")
        m.backgrounded()
        m.foregrounded()
        XCTAssertTrue(wait(1.2) { server.schedules.count == 2 }, "the front was held by the link's floor")
        XCTAssertTrue(wait(4) { server.schedules.count == 3 }, "the links up inside the floor never fetched at its end")
        XCTAssertGreaterThan(Date().timeIntervalSince(start), 4.8, "the links up inside the floor fetched before its end")
        settle(1.5)
        XCTAssertEqual(server.schedules.count, 3, "more than one fetch at the floor's end")
        m.linkChanged(.offline)
    }

    // MARK: screens for the design keeper

    /// (a) the Menu with the Schedule row (live, and the start screen's), (b) today mid-afternoon, (c) the same
    /// at its top, EARLIER in view, (d) another day, (e) the panel of three with its long title as NEXT, (f) a
    /// person's page opened from a row, (g) no programme yet; (h) `↑ UPDATED` held, in the bar, with the list at rest,
    /// (h2) scrolled to its top and (h3) scrolled so a row's countdown lies where the key lay before; (i) the lightning
    /// talks' count tapped, its line turned to the last names and the count reading `←`; (k1) LEAVE? · CLOSE in the
    /// bar, an ask for no AIs waiting in a live session. 1206 x 2334 each.
    func testScreensForTheKeeper() throws {
        let v1 = try Self.fixture("programme")
        try v1.write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        try? FileManager.default.removeItem(at: Self.shots)
        try FileManager.default.createDirectory(at: Self.shots, withIntermediateDirectories: true)

        let menu = model(live: true, clock: Self.midAfternoon)
        menu.drawer = .menu
        try shoot("a-menu-live", menu)
        try shoot("a2-menu-start", model(clock: Self.midAfternoon), menu: true)
        try shoot("b-today", model(live: true, clock: Self.midAfternoon)) { $0.openSchedule() }
        try shoot("c-earlier", model(live: true, clock: Self.midAfternoon), then: { $0.scheduleView.showTop() }) {
            $0.openSchedule()
        }
        try shoot("d-sunday", model(live: true, clock: Self.midAfternoon)) {
            $0.openSchedule()
            $0.scheduleView.pick("2026-12-06", $0.schedule.programme, now: TalkClock.now())
        }
        try shoot("e-three-people", model(live: true, clock: "2026-12-05T15:10:00-08:00")) { $0.openSchedule() }
        try shoot("f-person-page", model(live: true, clock: Self.midAfternoon)) { m in
            m.openSchedule()
            m.photos["schedule.june-abernathy-qi"] = .drawn(ScheduleProbes.portrait())
            m.dossiers["june-abernathy-qi"] = DossierState.none
            m.openProgrammePerson("june-abernathy-qi")
        }
        // A newer programme held, `↑ UPDATED` in the bar: the list at rest; scrolled to its top; scrolled so NOW's first
        // row (211) lies at the list's top, its countdown clear under where the key lay over the list before.
        let saturday = ScheduleBoard.make(try XCTUnwrap(Programme.decode(v1)), day: "2026-12-05",
                                          now: try XCTUnwrap(Clock.parse(Self.midAfternoon)))
        let held: [(String, CGFloat?)] = [("h-updated", nil), ("h2-updated-top", 0),
                                          ("h3-updated-row-clear", ScheduleList.restOffset(saturday) + ScheduleList.captionHeight)]
        for (name, scroll) in held {
            try v1.write(to: try XCTUnwrap(ScheduleStore.file))
            try shoot(name, model(live: true, clock: Self.midAfternoon), scroll: scroll) { m in
                m.openSchedule()
                let v2 = try? ScheduleProbes.programme(v1, version: "feedfacecafe0002", adding: ScheduleProbes.lateAddition)
                try? v2?.write(to: ScheduleStore.file!)
                m.schedule.load()
            }
        }
        let five = ["Tamsin Rook ›", "Yusuf Brandt ›", "Oleander Pike", "Halvard Eng", "Noor Castellane"]
        try v1.write(to: try XCTUnwrap(ScheduleStore.file))
        try shoot("i-count-turned", model(live: true, clock: Self.midAfternoon), then: { m in
            m.scheduleView.turn("214", to: ScheduleRow.fit(five, width: 378))
        }) { $0.openSchedule() }
        // (k1) LEAVE? · CLOSE in the Schedule's bar: an ask for no AIs waits in a live session.
        try shoot("k1-leave-close", model(live: true, clock: Self.midAfternoon), then: { m in
            m.received(ScheduleProbes.askEvent)
        }) { $0.openSchedule() }
        try? FileManager.default.removeItem(at: try XCTUnwrap(ScheduleStore.file))
        try shoot("g-empty", model(clock: Self.midAfternoon)) { $0.openSchedule() }
        let names = try FileManager.default.contentsOfDirectory(atPath: Self.shots.path).sorted()
        note("screens in \(Self.shots.path): \(names.joined(separator: ", "))")
        XCTAssertEqual(names.count, 13)
    }

    // MARK: helpers

    /// What a probe says beyond pass and fail (how an element was pressed, what the tree held): kept in order and
    /// appended to `/tmp/familiar-w16-schedule-notes.txt` on the machine running the simulator.
    private var notes: [String] = []
    private static let notesFile = URL(fileURLWithPath: "/tmp/familiar-w16-schedule-notes.txt")

    private func note(_ line: String) {
        notes.append(line)
        let stamped = "\(name): \(line)\n"
        if let handle = try? FileHandle(forWritingTo: Self.notesFile) {
            handle.seekToEndOfFile()
            handle.write(Data(stamped.utf8))
            try? handle.close()
        } else {
            try? Data(stamped.utf8).write(to: Self.notesFile)
        }
    }

    /// Saturday at mid-afternoon, in the order drawn: EARLIER, NOW (latest start first), NEXT, LATER.
    private static let saturday = ["201", "202", "203", "204", "205", "206", "207", "208", "209",
                                   "211", "210", "212", "213", "214", "215", "216", "217"]

    private static let orchard = "What the Orchard Remembers: Grafting, Patience and the Long Arithmetic of Trees That "
        + "Outlive Their Planters"

    /// The server heard a request for no AIs (w15's `no_ais_ask` event): a card asks LEAVE or STAY.
    private static var askEvent: Data {
        try! JSONSerialization.data(withJSONObject: [
            "type": "event", "id": "e-w16-ask", "kind": "no_ais_ask", "at": Clock.stamp(), "by": "server",
            "talk": NSNull(), "heard": "no ais in this session please", "requested_at": Clock.stamp()])
    }

    /// A session added on Atlas while the Schedule is open: Saturday 5:00 PM on Stage 3.
    private static var lateAddition: [String: Any] {
        ["id": "218", "date": "2026-12-05", "start": "17:00", "end": "17:20",
         "starts_at": "2026-12-05T17:00:00-08:00", "ends_at": "2026-12-05T17:20:00-08:00", "stage": "Stage 3",
         "kind": "talk", "title": "A Late Addition", "label": "A Late Addition", "topic": "", "speakers": [],
         "description": "", "url": NSNull(), "tags": [], "going": NSNull()]
    }

    private static func fixture(_ name: String) throws -> Data {
        if let url = Bundle(for: ScheduleProbes.self).url(forResource: name, withExtension: "json") {
            return try Data(contentsOf: url)
        }
        let here = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        return try Data(contentsOf: here.appendingPathComponent("Fixtures/w16-schedule/\(name).json"))
    }

    /// The programme with another version and one more session on its day.
    private static func programme(_ data: Data, version: String, adding session: [String: Any]) throws -> Data {
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        json["version"] = version
        var days = try XCTUnwrap(json["days"] as? [[String: Any]])
        let i = try XCTUnwrap(days.firstIndex { $0["date"] as? String == session["date"] as? String })
        days[i]["sessions"] = (days[i]["sessions"] as? [Any] ?? []) + [session]
        json["days"] = days
        return try JSONSerialization.data(withJSONObject: json)
    }

    /// The programme with another version and without one speaker's page (their sessions keep the name).
    private static func programme(_ data: Data, version: String, without slug: String) throws -> Data {
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        json["version"] = version
        let speakers = try XCTUnwrap(json["speakers"] as? [[String: Any]])
        json["speakers"] = speakers.filter { $0["slug"] as? String != slug }
        return try JSONSerialization.data(withJSONObject: json)
    }

    /// A 440 Hz tone, 16 kHz mono, as a WAV file (W10Probes' room), for a session that records from a file.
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
        for i in 0..<Int(frames) { samples[i] = 0.2 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }

    private static func portrait() -> UIImage {
        UIGraphicsImageRenderer(size: CGSize(width: 96, height: 96)).image { ctx in
            UIColor(white: 0.32, alpha: 1).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 96, height: 96))
            UIColor(white: 0.55, alpha: 1).setFill()
            ctx.cgContext.fillEllipse(in: CGRect(x: 30, y: 16, width: 36, height: 40))
            ctx.cgContext.fillEllipse(in: CGRect(x: 14, y: 62, width: 68, height: 60))
        }
    }

    /// A model on `server` (the unroutable default otherwise); `live`: on the live screen with its link up, no
    /// engine. `clock`: FAMILIAR_CLOCK. `waitForCopy`: wait for the launch's read of the copy on disk (off the main
    /// thread) to land, as it has long before a hand can open the Schedule; false to see the launch's order.
    private func model(_ server: URL? = nil, live: Bool = false, clock: String? = nil,
                       waitForCopy: Bool = true) -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        if let server { config.server = server }
        config.clock = clock.flatMap(Clock.parse)
        let m = AppModel(config: config)
        if waitForCopy { XCTAssertTrue(wait(5) { m.schedule.loaded }, "the copy on disk was never read") }
        if live {
            m.screen = .live
            m.link = .live
            m.capturing = true
            m.startedAt = TalkClock.now().addingTimeInterval(-600)
            m.sessionID = "s-w16-schedule"
        }
        return m
    }

    /// A live session against the chat probes' server, recording a tone, at mid-afternoon, with the synthetic programme
    /// read (as `testALineFromAPersonsPageSaysWhoseItIsAndOpensItsConversation` starts one). `endRecorders` after.
    private func liveSession(_ server: ChatServer) throws -> AppModel {
        try Self.fixture("programme").write(to: try XCTUnwrap(ScheduleStore.file))
        ScheduleStore.fetching = false
        endRecorders()
        let tone = room.appendingPathComponent("room.wav")
        try Self.writeTone(tone, seconds: 30)
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.server = server.url
        config.input = .file(tone)
        config.clock = Clock.parse(Self.midAfternoon)
        let m = AppModel(config: config)
        XCTAssertTrue(wait(5) { m.schedule.loaded }, "the copy on disk was never read")
        m.startSession()
        XCTAssertTrue(wait(10) { m.link == .live }, "the session never went live")
        return m
    }

    /// Recorders are one list for the whole process (W13ChatProbes' set-up): none left for another probe.
    private func endRecorders() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    /// Whether a field in `window` holds the keyboard (the box's field is a text view the hostless tree does not name).
    private func typing(in window: UIWindow) -> Bool {
        func holds(_ view: UIView) -> Bool { view.isFirstResponder || view.subviews.contains(where: holds) }
        return holds(window)
    }

    /// The app's root as FamiliarApp.swift draws it, in a window of 402 x 874.
    private func host(_ m: AppModel, menu: Bool = false) throws -> (UIWindow, UIView) {
        try Self.enableAccessibility()
        let controller = UIHostingController(rootView: AnyView(ScheduleProbeRoot(model: m, menu: menu)
            .preferredColorScheme(.dark)))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.6)
        controller.view.layoutIfNeeded()
        return (window, controller.view)
    }

    /// One screen at 402 x 778 pt (an iPhone 17 Pro's safe area) at 3x, as ScreenProbes draws them. `before` runs
    /// before the first frame, `then` once it has been drawn; `scroll`: then the Schedule's list is scrolled to that
    /// offset from its top, as a thumb leaves it.
    private func shoot(_ name: String, _ m: AppModel, menu: Bool = false, then: ((AppModel) -> Void)? = nil,
                       scroll: CGFloat? = nil, _ before: ((AppModel) -> Void)? = nil) throws {
        if scroll != nil { try Self.enableAccessibility() }      // the list is found by the days above it
        before?(m)
        let size = CGSize(width: 402, height: 778)
        let controller = UIHostingController(rootView: AnyView(ScheduleProbeRoot(model: m, menu: menu)
            .preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.8)
        if let then {
            then(m)
            settle(0.6)
        }
        if let scroll {
            let list = try XCTUnwrap(listScroll(controller.view), "\(name): no list")
            list.contentOffset.y = scroll - list.adjustedContentInset.top
            settle(0.4)
            XCTAssertEqual(try XCTUnwrap(offset(controller.view)), scroll, accuracy: 1, "\(name): the list did not scroll")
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

    /// Activates an element as VoiceOver would; when the hostless tree will not, does what its tap does, and says so.
    private func press(_ element: NSObject, _ name: String, otherwise: () -> Void) {
        if element.accessibilityActivate() {
            note("\(name) activated")
        } else {
            note("\(name) did not activate; its action called directly")
            otherwise()
        }
        settle(0.2)
    }

    /// The list rests with its zone's caption at its top: the scroll view's offset is the height of what lies above
    /// that caption (none on another day).
    private func assertRests(_ root: UIView, _ board: ScheduleBoard, _ when: String) throws {
        let at = try XCTUnwrap(offset(root), "\(when): no list")
        XCTAssertEqual(at, ScheduleList.restOffset(board), accuracy: 1.5,
                       "\(when): the list rests at \(at), its zone's caption at \(ScheduleList.restOffset(board))")
    }

    /// `↑ UPDATED` in the sheet's bar, in its right label's place (the design keeper, Thu Dec 3, 2:03 PM): on the bar's
    /// line (`← MENU`'s centre), its right end at the label's (12 pt from the edge), the bar's whole height (56) to
    /// touch, above the days and so over no row however far the list is scrolled, and the label gone while it shows.
    private func assertUpdatedInTheBar(_ root: UIView, _ when: String) throws {
        let key = try XCTUnwrap(frame("schedule.updated", in: root), "\(when): no ↑ UPDATED")
        let back = try XCTUnwrap(frame("menu.back", in: root), "\(when): no ← MENU")
        let day = try XCTUnwrap(ids(in: root).first(where: { $0.hasPrefix("schedule.day.") }).flatMap({ frame($0, in: root) }),
                                "\(when): no days")
        XCTAssertEqual(key.midY, back.midY, accuracy: 1, "\(when): ↑ UPDATED is not on the bar's line: \(key)")
        XCTAssertEqual(key.height, 56, accuracy: 1, "\(when): ↑ UPDATED does not take the bar's height to touch: \(key)")
        XCTAssertEqual(key.maxX, root.bounds.width - 12, accuracy: 1, "\(when): ↑ UPDATED does not end where the label does")
        XCTAssertLessThanOrEqual(key.maxY, day.minY, "\(when): ↑ UPDATED lies under the bar: \(key), the days at \(day)")
        XCTAssertNil(find("schedule.label", in: root), "\(when): the bar's label shows beside ↑ UPDATED")
    }

    /// The list's scroll view: the one whose top is just under the days' band (cells 44 in a band of 52).
    private func listScroll(_ root: UIView) -> UIScrollView? {
        guard let day = ids(in: root).first(where: { $0.hasPrefix("schedule.day.") }).flatMap({ frame($0, in: root) })
        else { return nil }
        func scrolls(_ view: UIView) -> [UIScrollView] {
            ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrolls)
        }
        let all = scrolls(root)
        let found = all.first { abs($0.convert($0.bounds, to: nil).minY - (day.maxY + 4)) <= 4 }
        if found == nil {
            note("no list under the days at \(day.maxY + 4): \(all.map { $0.convert($0.bounds, to: nil).minY })")
        }
        return found
    }

    /// How far the list is scrolled from its top.
    private func offset(_ root: UIView) -> CGFloat? {
        listScroll(root).map { $0.contentOffset.y + $0.adjustedContentInset.top }
    }

    /// The list's content as the Schedule draws it now (its board, its programme, the clock), on the same model, in a
    /// window of its own tall enough for any day: what a scroll view keeps out of the tree.
    private func hostList(_ m: AppModel, width: CGFloat = 378) throws -> (UIWindow, UIView) {
        let programme = try XCTUnwrap(m.scheduleView.drawn, "nothing drawn")
        let board = try XCTUnwrap(m.scheduleView.board, "no board")
        return try hostView(ScheduleListBody(model: m, programme: programme, board: board, now: TalkClock.now(),
                                             width: width)
            .frame(width: width)
            .padding(.horizontal, 12), height: 2000)
    }

    private func hostView(_ view: some View, height: CGFloat = 1400) throws -> (UIWindow, UIView) {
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
        let pattern = /^schedule\.row\.([^.]+)$/
        return all(in: root)
            .compactMap { id, element in id.wholeMatch(of: pattern).map { (String($0.1), element.accessibilityFrame.minY) } }
            .sorted { $0.1 < $1.1 }
            .map(\.0)
    }

    private func ids(in root: UIView) -> [String] { all(in: root).map(\.0) }

    private func find(_ id: String, in root: UIView) -> NSObject? { Self.element(id, in: root) }

    private func label(_ id: String, in root: UIView) -> String? { find(id, in: root)?.accessibilityLabel }

    private func frame(_ id: String, in root: UIView) -> CGRect? { find(id, in: root)?.accessibilityFrame }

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

    /// A node's children as VoiceOver and XCTest reach them: its accessibility elements (the array, else the container
    /// protocol's count and index), its automation elements (how SwiftUI hands a scroll view's content to XCTest),
    /// and a view's subviews.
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
}

/// The app's root as FamiliarApp.swift draws it (that file is not in the probes), read on each change of screen.
private struct ScheduleProbeRoot: View {
    let model: AppModel
    var menu = false

    var body: some View {
        ZStack {
            Theme.surface.ignoresSafeArea()
            switch model.screen {
            case .start: StartView(model: model, menu: menu)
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

/// (w16) An HTTP server on 127.0.0.1 (port 0) answering `GET /schedule` as Familiar's does: the programme with its
/// `ETag` and a 304 when `If-None-Match` names it; a 404 (no programme, or FAMILIAR_SCHEDULE_PHONE off); a 200 that is
/// not JSON; or no answer at all. Every other path is a 404. Each request is kept with its `If-None-Match`.
final class ScheduleServer: @unchecked Sendable {
    enum Mode {
        case programme(Data, String)
        case missing, garbage, hang
    }

    struct Failed: Error {}
    struct Asked {
        let path: String
        let ifNoneMatch: String?
    }

    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.schedule-server")
    private let lock = NSLock()
    private var mode: Mode
    private var log: [Asked] = []
    private var open: [NWConnection] = []
    private let listener: NWListener
    private(set) var port: UInt16 = 0

    init(_ mode: Mode) throws {
        self.mode = mode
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

    /// The session's server: the schedule is at its origin.
    var url: URL { URL(string: "ws://127.0.0.1:\(port)/ws")! }

    /// Every `GET /schedule`, in order.
    var schedules: [Asked] { lock.withLock { log.filter { $0.path == "/schedule" } } }

    func set(_ mode: Mode) { lock.withLock { self.mode = mode } }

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
            guard let end = got.range(of: Data("\r\n\r\n".utf8)) else {
                if error == nil, !done { self.read(connection, got) } else { connection.cancel() }
                return
            }
            self.answer(String(decoding: got[..<end.lowerBound], as: UTF8.self), on: connection)
        }
    }

    private func answer(_ head: String, on connection: NWConnection) {
        let lines = head.components(separatedBy: "\r\n")
        let parts = (lines.first ?? "").split(separator: " ")
        let path = parts.count > 1 ? String(parts[1]) : ""
        let tag = lines.dropFirst().first { $0.lowercased().hasPrefix("if-none-match:") }
            .map { String($0.dropFirst("if-none-match:".count)).trimmingCharacters(in: .whitespaces) }
        let mode = lock.withLock { () -> Mode in
            log.append(Asked(path: path, ifNoneMatch: tag))
            return self.mode
        }
        guard path == "/schedule" else { return reply(connection, 404, body: Data(#"{"error":"not found"}"#.utf8)) }
        switch mode {
        case .programme(let body, let version):
            if tag == "\"\(version)\"" {
                reply(connection, 304, headers: ["ETag": "\"\(version)\""])
            } else {
                reply(connection, 200, headers: ["ETag": "\"\(version)\"", "Content-Type": "application/json"], body: body)
            }
        case .missing:
            reply(connection, 404, body: Data(#"{"error":"no schedule"}"#.utf8))
        case .garbage:
            reply(connection, 200, headers: ["Content-Type": "application/json"], body: Data(#"{"version": "x", "days": ["#.utf8))
        case .hang:
            break
        }
    }

    private func reply(_ connection: NWConnection, _ code: Int, headers: [String: String] = [:], body: Data = Data()) {
        let reason = [200: "OK", 304: "Not Modified", 404: "Not Found"][code] ?? "Status"
        var head = "HTTP/1.1 \(code) \(reason)\r\nContent-Length: \(code == 304 ? 0 : body.count)\r\nConnection: close\r\n"
        for (name, value) in headers { head += "\(name): \(value)\r\n" }
        head += "\r\n"
        var out = Data(head.utf8)
        if code != 304 { out.append(body) }
        connection.send(content: out, completion: .contentProcessed { _ in connection.cancel() })
    }
}
