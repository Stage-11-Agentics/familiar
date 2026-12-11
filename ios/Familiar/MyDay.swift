import Foundation
import Observation
import os

/// (w16) His day's picks on the phone, for a check's failed run (`app.log`).
let myDayLog = Logger(subsystem: "com.gregorovich.familiar", category: "myday")

/// (w16) My day on the Schedule: the sessions Atin picked ("a tap marks a talk as his; his picks show first", the
/// Captain, Dec 3), as the server keeps them (`my-day.json`, PROTOCOL.md "His day") and the phone shows them, one box
/// at each row's right end. The phone reads and changes them over HTTP on the Schedule's origin (`GET` and `POST
/// /myday`, with or without a session; PROTOCOL.md "The programme").
///
/// A tap never waits and is never lost: it changes the screen at once, is written to
/// `Application Support/Familiar/myday.json` (atomically; read at launch off the main thread, before any request), and
/// is sent until the server has it: one request at a time, one change per id (the last), in the order made; at the
/// tap, on each link that comes up, at the front, when the Schedule opens, and on a `status` while something waits
/// (at most once in 20 s, the wait doubling to 5 minutes after a failure, as the Schedule's fetches). A pick empties at
/// once every pick of the programme held whose time overlaps it (he is in one place at a time), on the screen only: the
/// phone sends the pick alone, the server's pick drops what it overlaps, and those boxes show empty while the pick
/// waits (its `empties`; a pick refused goes with them, so they show again). A send asked for while a request is out
/// goes when it is done, answered or failed. The server's answer is
/// the truth: after a 200 his picks are its `picks`, with what still waits on top; a 400 for one change drops it (the
/// box goes back, in place) and reads again; a 400 for several sends each again alone, in the order made, dropping only
/// one refused alone (the design keeper, Dec 3, 3:48 PM); a 404 (`FAMILIAR_MYDAY_PHONE` off, or an
/// older server) takes the boxes away (at the list's next draw: an open Schedule keeps its column, the boxes taking no
/// tap) and drops what waits, remembered until a read answers 200; any other answer (a
/// 415, a 5xx) or none is a failure: what waits stays and goes again.
@MainActor @Observable
final class MyDayStore {
    /// Where the phone keeps its copy; probes point it at a folder of their own.
    nonisolated(unsafe) static var file: URL?
    static var defaultFile: URL { file ?? LocalSession.root.appendingPathComponent("myday.json") }
    /// How long a request waits for the server (probes shorten it).
    nonisolated(unsafe) static var timeout: TimeInterval = 10
    /// Whether requests go at all. Off under the probes unless one turns it on (MyDayProbes): their WebSocket servers
    /// answer no HTTP.
    nonisolated(unsafe) static var fetching = !LaunchConfig.underTest
    /// Whether the rows draw their boxes before the server has ever answered: in the app yes, so a first tap offline
    /// counts; under the probes no unless one asks, so the Schedule's probes (written before the box) see the row as
    /// it was.
    nonisolated(unsafe) static var drawsBeforeAnswer = !LaunchConfig.underTest
    /// The least time between two tries a `status` starts (it comes every second); doubled after each failure, to 5
    /// minutes.
    nonisolated(unsafe) static var statusGap: TimeInterval = 20

    /// Whether the server has the route: not yet known, on (an answer came), off (a 404).
    enum Route: String, Sendable { case unknown, on, off }

    /// A change of one box the server has not taken yet: `on` a pick, else a drop; `n` its place in the order made.
    struct Change: Equatable, Sendable {
        let id: String
        let on: Bool
        let n: Int
        /// A pick's: the picks its tap emptied (they overlap it), shown empty while it waits and never sent: the
        /// server's pick drops what it overlaps (`myday.menu`), and its answer is the truth. A pick refused goes with
        /// them, so they show again (Merge's verifier on 6a66d1b0).
        var empties: [String] = []
    }

    let path: URL
    private(set) var route: Route = .unknown
    /// His picks as the server last answered them (ids; his own items' too, `own-<n>`, which no row shows).
    private(set) var held: Set<String> = []
    /// The changes not yet on the server, in the order made, one per id.
    private(set) var waiting: [Change] = []
    /// A request on its way.
    private(set) var busy = false
    /// The last request's outcome: `read`, `sent`, `refused: <why>`, `off`, `failed: <why>`; empty before any.
    private(set) var last = ""
    /// Requests begun in this process.
    private(set) var requests = 0
    /// Whether the copy on disk has been read: at launch, off the main thread, so false for the first moments. Until
    /// then the rows draw no box and nothing goes (a request asked for meanwhile goes once it has).
    private(set) var loaded = false
    /// Where the last request went: a send asked for meanwhile, or a change still waiting, goes there.
    @ObservationIgnored private var url: URL?
    /// A request was asked for while one was on its way (a tap, a link up, the front, the Schedule opening; never a
    /// `status`): it goes when that one is done, answered or failed.
    @ObservationIgnored private var again = false
    /// The changes (their `n`) of a request of several that was refused (400), going again one at a time, in the order
    /// made (the design keeper, Dec 3, 3:48 PM): only one refused alone is dropped.
    @ObservationIgnored private var alone: [Int] = []
    @ObservationIgnored private var serial = 0
    /// When a `status` may next start a try, and the tries failed in a row.
    @ObservationIgnored private var statusAfter = Date.distantPast
    @ObservationIgnored private var failures = 0

    /// His picks as the screen shows them: the server's, with what waits on top, in order (a pick also empties the picks
    /// its tap emptied).
    var picked: Set<String> {
        var picks = held
        for change in waiting {
            if change.on {
                picks.insert(change.id)
                picks.subtract(change.empties)
            } else {
                picks.remove(change.id)
            }
        }
        return picks
    }

    /// Whether the rows draw their boxes: the copy on disk is read, and the server has the route or has not said it
    /// has not.
    var boxes: Bool { loaded && (route == .on || (route == .unknown && Self.drawsBeforeAnswer)) }

    init(path: URL = MyDayStore.defaultFile) {
        self.path = path
        // Read off the main thread, as the Schedule's copy is, then held here, on the main actor (`take`).
        Task { [weak self] in
            let copy = await Task.detached(priority: .userInitiated) { MyDayStore.read(path) }.value
            self?.take(copy)
        }
    }

    /// The copy on disk as read: the route as last heard, the server's picks, the changes waiting (in order; numbered
    /// again when taken).
    struct Copy: Sendable {
        var route: Route
        var held: [String]
        var waiting: [Change]
    }

    /// The launch's read has landed: nothing could change before it (no box, no request), so its copy is taken whole,
    /// and a request asked for meanwhile goes.
    private func take(_ copy: Copy?) {
        if let copy {
            route = copy.route
            held = Set(copy.held)
            for change in copy.waiting { self.change(change.id, on: change.on, empties: change.empties) }
            myDayLog.notice("myday: read the copy on disk, \(copy.route.rawValue, privacy: .public), \(copy.waiting.count) waiting")
        }
        loaded = true
        if again {
            again = false
            send(nil, why: "asked before the copy was read")
        }
    }

    /// The copy at `path`, read on the caller's thread, leniently; nil when there is none or it does not read.
    nonisolated private static func read(_ path: URL) -> Copy? {
        guard let data = try? Data(contentsOf: path) else { return nil }
        guard let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            myDayLog.error("myday: the copy on disk does not read; starting from nothing")
            return nil
        }
        let route = (object["route"] as? String).flatMap(Route.init(rawValue:)) ?? .unknown
        let held = (object["held"] as? [Any] ?? []).compactMap { $0 as? String }.filter { !$0.isEmpty }
        var waiting: [Change] = []
        for item in object["waiting"] as? [Any] ?? [] {
            guard let entry = item as? [String: Any], let id = entry["id"] as? String, !id.isEmpty,
                  let on = entry["on"] as? Bool else { continue }
            // A pick's `empties` (none when missing; an older file's drops of what a pick overlapped stay drops).
            let empties = (entry["empties"] as? [Any] ?? []).compactMap { $0 as? String }.filter { !$0.isEmpty }
            waiting.removeAll { $0.id == id }
            waiting.append(Change(id: id, on: on, n: 0, empties: on ? empties : []))
        }
        return Copy(route: route, held: held, waiting: waiting)
    }

    /// A tap on a row's box: its pick turns at once (a pick emptying the picks it overlaps), is written down, and goes.
    /// Nothing while the rows draw no box, or for a session the server cannot pick. The picks a pick empties are part of
    /// its own change, for the screen only: no drop of them is sent (the server's pick drops them), so a pick refused
    /// leaves them as they were (Merge's verifier on 6a66d1b0).
    func tap(_ id: String, in programme: Programme?, from url: URL?) {
        guard boxes else { return }
        let sessions = programme?.sessions ?? []
        if let session = sessions.first(where: { $0.id == id }), !Self.pickable(session) { return }
        let now = picked
        if now.contains(id) {
            change(id, on: false)
        } else {
            // What it empties: the picks shown, and those the server holds that an earlier waiting pick already hid
            // (were that pick taken back or dropped, they would show again beside this one; Merge's verifier on
            // 37499562).
            let overlaps = Self.overlapping(id, among: now.union(held), in: sessions)
            // A pick of one it overlaps that still waits is taken back, not dropped.
            waiting.removeAll { $0.on && overlaps.contains($0.id) }
            // The pick always goes, one the server held too: a request still out, or one whose answer was lost, may
            // have reached the server and dropped this one there. A pick of one it holds changes nothing.
            change(id, on: true, empties: overlaps)
        }
        save()
        myDayLog.notice("myday: \(id, privacy: .public) \(now.contains(id) ? "dropped" : "picked", privacy: .public)")
        send(url, why: "tap")
    }

    /// What waits is sent, else his day is read: at launch and the front, on each link that comes up, when the
    /// Schedule opens.
    func sync(from url: URL?, why: String) {
        send(url, why: why)
    }

    /// A `status` from the server: a change still waiting goes again, at most once in `statusGap` (longer after a
    /// failure).
    func heard(from url: URL?) {
        guard !waiting.isEmpty, Self.fetching, !busy else { return }
        let now = Date()
        guard now >= statusAfter else { return }
        statusAfter = now.addingTimeInterval(Self.statusGap)
        send(url, why: "status")
    }

    /// The picks among `picked` whose time overlaps session `id`'s: one starts before the other ends and ends after
    /// the other starts (a session with no end runs 30 minutes).
    nonisolated static func overlapping(_ id: String, among picked: Set<String>, in sessions: [ProgrammeSession]) -> [String] {
        guard let session = sessions.first(where: { $0.id == id }) else { return [] }
        return sessions.filter { other in
            other.id != id && picked.contains(other.id) && other.startsAt < session.until && session.startsAt < other.until
        }.map(\.id)
    }

    /// Whether the server can pick a session: a To be announced row (`tba`) is no item of its programme, nor an
    /// umbrella over several stages (`parallel`, which the phone is never sent); the route's `NOT_ITEMS`.
    nonisolated static func pickable(_ session: ProgrammeSession) -> Bool { !notItems.contains(session.kind) }

    /// The kinds the server's programme leaves out (`familiar/programme.py`'s `NOT_ITEMS`).
    nonisolated static let notItems: Set<String> = ["parallel", "tba"]

    // MARK: the requests

    /// The changes one request carries at most (the server's limit on each list).
    private static let most = 50

    private func change(_ id: String, on: Bool, empties: [String] = []) {
        serial += 1
        waiting.removeAll { $0.id == id }
        waiting.append(Change(id: id, on: on, n: serial, empties: empties))
    }

    /// One request at a time: a POST of every change waiting (after a refusal of several, each of those alone), else a
    /// GET. One asked for meanwhile goes when this one is done, answered or failed (Merge's verifier on the box, item 8,
    /// as ScheduleStore's `queued`); after a failure nothing else goes again until the next tap, link, front, opening or
    /// (later) `status`, so nothing here retries by itself.
    private func send(_ url: URL?, why: String) {
        if let url { self.url = url }
        guard Self.fetching, let url = self.url else { return }
        guard loaded, !busy else {
            again = true
            return
        }
        busy = true
        requests += 1
        // The server takes at most 50 ids in each list: the rest go with the next request.
        let batch: [Change]
        if let one = waiting.first(where: { alone.contains($0.n) }) {
            batch = [one]
        } else {
            alone = []
            batch = Array(waiting.prefix(Self.most))
        }
        let request = Self.request(url, batch: batch)
        myDayLog.notice("myday: \(batch.isEmpty ? "read" : "send \(batch.count)", privacy: .public) (\(why, privacy: .public))")
        Task { [weak self] in
            var answer = await Self.exchange(request)
            if batch.isEmpty, case .refused(let words) = answer { answer = .failed("a read refused: \(words)") }
            guard let self else { return }
            self.busy = false
            let reread = self.settle(answer, batch: batch)
            if case .failed = answer {
                self.failures += 1
                self.statusAfter = Date().addingTimeInterval(min(Self.statusGap * pow(2, Double(self.failures)), 300))
                // A send asked for while this one was out (a link that came up meanwhile) goes now, once.
                if self.again {
                    self.again = false
                    self.send(nil, why: "asked meanwhile, after a failure")
                }
                return
            }
            // It ended well: `status` waits the usual gap again, never the long one failures before it set.
            self.statusAfter = min(self.statusAfter, Date().addingTimeInterval(Self.statusGap))
            self.failures = 0
            if self.again || reread || !self.waiting.isEmpty {
                self.again = false
                self.send(nil, why: reread ? "read after a refusal" : self.alone.isEmpty ? "asked meanwhile" : "one at a time")
            }
        }
    }

    /// Applies an answer; true when his day must be read again (a refusal).
    private func settle(_ answer: Answer, batch: [Change]) -> Bool {
        let sent = Set(batch.map(\.n))
        var reread = false
        switch answer {
        case .state(let picks):
            route = .on
            held = Set(picks)
            waiting.removeAll { sent.contains($0.n) }
            last = batch.isEmpty ? "read" : "sent"
        case .refused(let why) where batch.count > 1:
            // Several changes, one of them refused (a pick the server's programme no longer holds): none is dropped
            // yet; each goes again alone, in the order made, and only one refused alone is (the design keeper, Dec 3,
            // 3:48 PM).
            alone = batch.map(\.n)
            last = "refused: \(why); each again alone"
        case .refused(let why):
            waiting.removeAll { sent.contains($0.n) }
            last = "refused: \(why)"
            reread = true
        case .off:
            route = .off
            waiting = []
            alone = []
            last = "off"
        case .failed(let why):
            last = "failed: \(why)"
        }
        if case .failed = answer {} else { save() }
        myDayLog.notice("myday: \(self.last, privacy: .public); \(self.held.count) held, \(self.waiting.count) waiting")
        return reread
    }

    /// The copy on disk, written atomically after every tap and answer.
    private func save() {
        let stamp = ISO8601DateFormatter()
        stamp.timeZone = .current
        let object: [String: Any] = [
            "version": 1,
            "route": route.rawValue,
            "held": held.sorted(),
            "waiting": waiting.map { change -> [String: Any] in
                var entry: [String: Any] = ["id": change.id, "on": change.on]
                if !change.empties.isEmpty { entry["empties"] = change.empties }
                return entry
            },
            "saved_at": stamp.string(from: Date()),
        ]
        do {
            try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
            try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]).write(to: path, options: .atomic)
        } catch {
            myDayLog.error("myday: not written: \(error.localizedDescription, privacy: .public)")
        }
    }

    /// `GET /myday`, or `POST /myday` with `{"pick": [...], "drop": [...]}` (each only when it has ids), in the
    /// order made.
    private static func request(_ url: URL, batch: [Change]) -> URLRequest {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        guard !batch.isEmpty else { return request }
        var body: [String: Any] = [:]
        let pick = batch.filter { $0.on }.map(\.id)
        let drop = batch.filter { !$0.on }.map(\.id)
        if !pick.isEmpty { body["pick"] = pick }
        if !drop.isEmpty { body["drop"] = drop }
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        return request
    }

    enum Answer: Sendable {
        /// His picks' ids, in the order sent.
        case state([String])
        case refused(String)
        case off
        case failed(String)
    }

    nonisolated private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        return URLSession(configuration: configuration)
    }()

    nonisolated private static func exchange(_ request: URLRequest) async -> Answer {
        do {
            let (data, response) = try await session.data(for: request)
            switch (response as? HTTPURLResponse)?.statusCode ?? 0 {
            case 200:
                guard let ids = Self.picks(data) else { return .failed("not his day") }
                return .state(ids)
            case 400: return .refused(reason(data) ?? "HTTP 400")
            case 404: return .off
            case let code: return .failed("HTTP \(code)")
            }
        } catch {
            return .failed(error.localizedDescription)
        }
    }

    /// The ids of an answer's `picks`, read leniently (unknown keys and nulls cost nothing; a pick with no id costs
    /// itself); nil when the body is not his day (no JSON object, or no `picks` list: the server always sends one),
    /// so a stray 200 never empties his boxes.
    nonisolated static func picks(_ data: Data) -> [String]? {
        guard let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let list = object["picks"] as? [Any] else { return nil }
        return list.compactMap { item -> String? in
            guard let pick = item as? [String: Any] else { return nil }
            if let id = pick["id"] as? String, !id.isEmpty { return id }
            if let number = pick["id"] as? Int { return String(number) }
            return nil
        }
    }

    nonisolated private static func reason(_ data: Data) -> String? {
        ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["error"] as? String
    }
}
