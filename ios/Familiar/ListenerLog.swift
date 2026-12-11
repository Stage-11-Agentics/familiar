import Foundation

/// One model call a listener request made, as its `listener` `done` reports it.
struct ListenerCall: Equatable, Sendable {
    let model: String
    let usd: Double
    let latency: TimeInterval
    /// (w6) The composer's tool uses in this call, each as one line: `search "<query>"`, `dossier <slug>`.
    var tools: [String] = []

    /// One tool use from a call's `tools` list, as a line of text.
    static func tool(_ use: [String: Any]) -> String {
        let name = use["tool"] as? String ?? "?"
        switch name {
        case "web_search":
            let query = use["query"] as? String ?? ""
            if let error = use["error"] as? String { return "search \"\(query)\" \(error)" }
            return "search \"\(query)\""
        case "read_dossier":
            let slug = use["slug"] as? String ?? "?"
            return (use["found"] as? Bool ?? false) ? "dossier \(slug)" : "dossier \(slug) missing"
        default:
            return name
        }
    }
}

/// One listener request (PROTOCOL.md `listener`): a `thinking` message when it starts, a `done` with its outcome.
struct ListenerRequest: Identifiable, Equatable, Sendable {
    let id: String
    /// The server's `at` on its `thinking`; nil when the phone saw only the `done`.
    var startedAt: Date?
    var trigger = ""
    var finishedAt: Date?
    /// The outcome as the server named it (`pass`, `card`, `proposal`, `held`, `error`); nil while thinking.
    var outcome: String?
    /// Why it was held, or what failed.
    var reason: String?
    /// The card or proposal it made.
    var made: String?
    var calls: [ListenerCall] = []

    /// A request whose `done` has not come after this long is no longer shown as thinking on the live screen.
    static let abandonAfter: TimeInterval = 120

    var thinking: Bool { outcome == nil }

    func inFlight(at now: Date) -> Bool {
        guard thinking, let startedAt else { return false }
        return now.timeIntervalSince(startedAt) < Self.abandonAfter
    }

    var duration: TimeInterval? {
        guard let startedAt, let finishedAt else { return nil }
        return finishedAt.timeIntervalSince(startedAt)
    }

    /// `tech.request.<id>`'s accessibility label: id, start, outcome with its reason or what it made, then each call.
    var summary: String {
        var head = "\(id) · \(startedAt.map(Clock.hms) ?? "—") · \(outcome ?? "thinking")"
        if let reason { head += " \(reason)" }
        if let made { head += " \(made)" }
        let parts = [head] + calls.map(Self.describe)
        return parts.joined(separator: " · ")
    }

    static func describe(_ call: ListenerCall) -> String {
        let head = "\(call.model) \(String(format: "%.2f", call.latency)) s $\(String(format: "%.4f", call.usd))"
        return ([head] + call.tools).joined(separator: " ")
    }

    /// A `done` message's fields; unknown ones are ignored.
    mutating func finish(_ msg: [String: Any], at: Date) {
        outcome = (msg["outcome"] as? String) ?? "done"
        finishedAt = at
        reason = (msg["held"] as? String) ?? (msg["error"] as? String) ?? (msg["reason"] as? String)
        made = (msg["card_id"] as? String) ?? (msg["proposal_id"] as? String)
        let rows: [[String: Any]] = msg["calls"] as? [[String: Any]] ?? []
        calls = rows.map { (row: [String: Any]) -> ListenerCall in
            ListenerCall(model: row["model"] as? String ?? "?",
                         usd: (row["usd"] as? NSNumber)?.doubleValue ?? 0,
                         latency: (row["latency_s"] as? NSNumber)?.doubleValue ?? 0,
                         tools: (row["tools"] as? [[String: Any]] ?? []).map(ListenerCall.tool))
        }
    }

    /// A trigger as one line of text, whatever shape the server gives it.
    static func trigger(_ value: Any?) -> String {
        switch value {
        case let text as String:
            return text
        case let number as NSNumber:
            return number.stringValue
        case let some? where JSONSerialization.isValidJSONObject(some):
            let data = (try? JSONSerialization.data(withJSONObject: some, options: [.sortedKeys])) ?? Data()
            return String(decoding: data, as: UTF8.self)
        default:
            return ""
        }
    }
}

/// One message from the server as it arrived, for the technical view. A run of `status` messages is one row.
struct RawEvent: Identifiable, Equatable, Sendable {
    let id: Int
    let type: String
    var text: String
    var at: Date
    var count = 1
}
