import Foundation
import Observation

/// (w14) Atin's contact as the server gives it (`GET /leave`): every string trimmed, empty ones left out. *(w13 My
/// Card)* `signal` is his Signal username (what someone types in Signal's search) and `signalLink` the link that opens
/// Signal at him (`https://signal.me/#eu/...`); either may be empty.
struct LeaveContact: Codable, Equatable, Sendable {
    var name: String
    var first = ""
    var last = ""
    var org = ""
    var title = ""
    var phones: [String] = []
    var emails: [String] = []
    var urls: [String] = []
    var signal = ""
    var signalLink = ""

    enum CodingKeys: String, CodingKey {
        case name, first, last, org, title, phones, emails, urls, signal
        case signalLink = "signal_link"
    }
}

extension LeaveContact {
    /// A card kept by an older build has no Signal fields: every field but the name may be missing.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.init(name: try c.decode(String.self, forKey: .name),
                  first: try c.decodeIfPresent(String.self, forKey: .first) ?? "",
                  last: try c.decodeIfPresent(String.self, forKey: .last) ?? "",
                  org: try c.decodeIfPresent(String.self, forKey: .org) ?? "",
                  title: try c.decodeIfPresent(String.self, forKey: .title) ?? "",
                  phones: try c.decodeIfPresent([String].self, forKey: .phones) ?? [],
                  emails: try c.decodeIfPresent([String].self, forKey: .emails) ?? [],
                  urls: try c.decodeIfPresent([String].self, forKey: .urls) ?? [],
                  signal: try c.decodeIfPresent(String.self, forKey: .signal) ?? "",
                  signalLink: try c.decodeIfPresent(String.self, forKey: .signalLink) ?? "")
    }

    /// From the server's `contact`; nil without a name. With neither `first` nor `last`, they are the name split at
    /// its last space (one word is a first name alone), as the server does.
    init?(json: [String: Any]) {
        func text(_ key: String) -> String {
            (json[key] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        }
        func list(_ key: String) -> [String] {
            (json[key] as? [Any] ?? []).compactMap { ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
        }
        let name = text("name")
        guard !name.isEmpty else { return nil }
        self.init(name: name, first: text("first"), last: text("last"), org: text("org"), title: text("title"),
                  phones: list("phones"), emails: list("emails"), urls: list("urls"), signal: text("signal"),
                  signalLink: text("signal_link"))
        if first.isEmpty && last.isEmpty {
            if let space = name.lastIndex(of: " ") {
                first = String(name[..<space]).trimmingCharacters(in: .whitespaces)
                last = String(name[name.index(after: space)...])
            } else {
                first = name
            }
        }
    }
}

/// (w14) What `GET /leave` answers, as the phone keeps it: the contact (the answer's `event` is not used since My
/// Card).
struct LeaveCard: Codable, Equatable, Sendable {
    var contact: LeaveContact
}

extension LeaveCard {
    /// The server's answer, or nil when it holds no contact with a name.
    static func parse(_ data: Data) -> LeaveCard? {
        guard let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let contact = (body["contact"] as? [String: Any]).flatMap(LeaveContact.init(json:)) else { return nil }
        return LeaveCard(contact: contact)
    }
}

/// *(w13 My Card)* One way to reach him under the code: Signal, X or Email.
enum ContactKind: String, CaseIterable, Sendable {
    case signal, x, email

    /// The row's name, in the caption face.
    var title: String {
        switch self {
        case .signal: "Signal"
        case .x: "X"
        case .email: "Email"
        }
    }

    /// The line under the name when this row's code shows, in his voice (they read it too).
    var scan: String {
        switch self {
        case .signal: "Scan to message me on Signal"
        case .x: "Scan to find me on X"
        case .email: "Scan to email me"
        }
    }
}

/// *(w13 My Card)* A row under the code: the handle or address as someone beside him reads and types it, and what the
/// code holds when the row is chosen (nil: nothing to scan, as Signal with a username and no link).
struct ContactRow: Equatable, Sendable {
    let kind: ContactKind
    let handle: String
    let code: String?
}

/// *(w13 My Card)* SHARE MY CONTACT (Atin, Thu Dec 3, 9:55 AM: "shouldn't my card be Just a QR code and an easy way to
/// connect with me on signal and X and email"): one tap shows, at once, his contact card as a QR code and under it a
/// row each for Signal, X and Email. Nothing is written, approved or waited for.
///
/// The card comes from the phone: `refresh` fetches `GET /leave` in the background (at launch, each time the app comes
/// to the front, each time the link comes up) and keeps the last good answer (UserDefaults `familiar.leave.card`). An
/// open waits on no request. A row's tap puts that row's link in the code (`chosen`); a second tap goes back to the
/// contact card. Every open starts on the contact card. With no card ever fetched, the sheet says so (`unavailable`),
/// and shows the card if one arrives while it is open.
///
/// Each open on the record is still recorded, as the old screen's SHOW CODE was (the Captain, Dec 3, 10:10 AM: the
/// digest and the follow-up drafts read it), on the session's own link: `SessionEngine.leave`.
@MainActor @Observable
final class LeaveModel {
    enum State: String {
        case closed, card, unavailable
    }

    var state: State = .closed
    /// The card on screen: the one kept when the sheet opened. A card fetched while it is open waits for the next open,
    /// so nothing moves under his thumb (W12 Settings, Dec 3); only a sheet that had none takes it at once.
    private(set) var shown: LeaveCard?
    /// The row whose link the code holds; nil: the contact card.
    private(set) var chosen: ContactKind?
    /// The last card the server gave, kept on the phone; nil when none was ever fetched.
    private(set) var card: LeaveCard?
    /// Why the server gave no card at the last answer (`off`, `no_contact`), nil after a card or when never answered.
    private(set) var refused: String?

    var isOpen: Bool { state != .closed }

    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private var fetching = false
    /// How the card is fetched; probes replace it, and count.
    @ObservationIgnored var fetch: @Sendable (URL) async -> CardResult = { url in await LeaveModel.get(url) }

    static let cacheKey = "familiar.leave.card"
    /// How long the background fetch may take.
    nonisolated static let cardWait: TimeInterval = 6

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        card = defaults.data(forKey: Self.cacheKey).flatMap { try? JSONDecoder().decode(LeaveCard.self, from: $0) }
    }

    // MARK: what the sheet shows

    /// The rows under the code, in order: Signal, X, Email, each only when it is set.
    var rows: [ContactRow] { shown.map { Self.rows($0.contact) } ?? [] }

    /// What the code holds: the chosen row's link, else the contact card as a vCard; empty with no card.
    var payload: String {
        guard let shown else { return "" }
        if let chosen, let code = rows.first(where: { $0.kind == chosen })?.code { return code }
        return Self.vcard(contact: shown.contact)
    }

    /// The line under his name: what the code does.
    var caption: String {
        guard shown != nil else { return Self.why(refused) }
        return chosen?.scan ?? "Scan to save my contact"
    }

    // MARK: actions

    /// SHARE MY CONTACT (or MY QR on a person's page): the sheet, at once, on the contact card.
    func open() {
        chosen = nil
        shown = card
        state = card == nil ? .unavailable : .card
    }

    /// A row's tap: its link in the code; the chosen row's tap: the contact card again. A row with nothing to scan does
    /// nothing.
    func choose(_ kind: ContactKind) {
        guard state == .card, rows.contains(where: { $0.kind == kind && $0.code != nil }) else { return }
        chosen = chosen == kind ? nil : kind
    }

    /// CLOSE, DONE, an end.
    func close() {
        guard state != .closed else { return }
        state = .closed
        chosen = nil
        shown = nil
    }

    // MARK: the server, in the background

    /// Fetches the card from the server at `origin` and keeps a good one, one fetch at a time. Nothing waits for it.
    func refresh(origin: URL?) {
        guard !fetching, let url = origin.flatMap({ URL(string: "leave", relativeTo: $0)?.absoluteURL }) else { return }
        fetching = true
        let fetch = self.fetch
        Task { [weak self] in
            let result = await fetch(url)
            self?.fetched(result)
        }
    }

    /// The server's answer (probes give it one directly). A good card is kept; a refusal is remembered for the sheet's
    /// words and never forgets a card already kept; no answer changes nothing.
    func fetched(_ result: CardResult) {
        fetching = false
        switch result {
        case .card(let fetched):
            refused = nil
            if fetched != card {
                card = fetched
                if let data = try? JSONEncoder().encode(fetched) { defaults.set(data, forKey: Self.cacheKey) }
            }
            if state == .unavailable {
                shown = fetched
                state = .card
            }
        case .none(let reason):
            refused = reason
        case .unreachable:
            break
        }
    }

    enum CardResult: Sendable, Equatable {
        case card(LeaveCard)
        /// A 404 and its reason (`off`, `no_contact`).
        case none(String)
        case unreachable
    }

    nonisolated static func get(_ url: URL) async -> CardResult {
        var request = URLRequest(url: url)
        request.timeoutInterval = cardWait
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let http = response as? HTTPURLResponse else { return .unreachable }
        if http.statusCode == 200, let card = LeaveCard.parse(data) { return .card(card) }
        if http.statusCode == 404 {
            let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
            return .none(body?["reason"] as? String ?? "no_contact")
        }
        return .unreachable
    }

    // MARK: pure functions

    /// Why there is no card, in the line under the name's place.
    nonisolated static func why(_ refused: String?) -> String {
        switch refused {
        case "off": "Turned off on the server"
        case "no_contact": "The server has no contact for you"
        default: "It comes the next time the server is reached"
        }
    }

    /// The rows of `contact`: Signal when a username or a link is set (the code: the link); X for the first address on
    /// x.com or twitter.com (shown `@handle`; the code `https://x.com/<handle>`); Email for the first address (the
    /// code `mailto:<address>`).
    nonisolated static func rows(_ contact: LeaveContact) -> [ContactRow] {
        var rows: [ContactRow] = []
        if !contact.signal.isEmpty || !contact.signalLink.isEmpty {
            let handle = contact.signal.isEmpty ? shortLink(contact.signalLink) : contact.signal
            rows.append(ContactRow(kind: .signal, handle: handle,
                                   code: contact.signalLink.isEmpty ? nil : contact.signalLink))
        }
        if let handle = contact.urls.lazy.compactMap(xHandle).first {
            rows.append(ContactRow(kind: .x, handle: "@" + handle, code: "https://x.com/" + handle))
        }
        if let email = contact.emails.first {
            rows.append(ContactRow(kind: .email, handle: email, code: "mailto:" + email))
        }
        return rows
    }

    /// The handle of an address on X (`https://x.com/name`, `twitter.com/name`, with `www.` or `mobile.`), else nil.
    nonisolated static func xHandle(_ address: String) -> String? {
        let text = address.contains("://") ? address : "https://" + address
        guard let url = URL(string: text), var host = url.host()?.lowercased() else { return nil }
        for prefix in ["www.", "mobile."] where host.hasPrefix(prefix) { host.removeFirst(prefix.count) }
        guard host == "x.com" || host == "twitter.com" else { return nil }
        let name = url.pathComponents.first { $0 != "/" } ?? ""
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
        guard !name.isEmpty, name.unicodeScalars.allSatisfy(allowed.contains) else { return nil }
        return name
    }

    /// A link as words: without its scheme, cut to 28 characters.
    nonisolated static func shortLink(_ link: String) -> String {
        let bare = link.replacingOccurrences(of: #"^[A-Za-z]+://"#, with: "", options: .regularExpression)
        return bare.count > 28 ? String(bare.prefix(27)) + "…" : bare
    }

    /// The contact as a vCard 3.0, each line ending in CRLF: BEGIN, VERSION, N, FN, ORG and TITLE when set, a TEL per
    /// phone, an EMAIL per address, a URL per address, the Signal link as one more URL, NOTE `Signal: <username>` when
    /// there is a username (a vCard has no Signal field), END. Text values escaped (`\\`, `\,`, `\;`, a newline as
    /// `\n`); addresses and numbers as written.
    nonisolated static func vcard(contact: LeaveContact) -> String {
        var rows = ["BEGIN:VCARD", "VERSION:3.0", "N:\(escape(contact.last));\(escape(contact.first));;;",
                    "FN:\(escape(contact.name))"]
        if !contact.org.isEmpty { rows.append("ORG:" + escape(contact.org)) }
        if !contact.title.isEmpty { rows.append("TITLE:" + escape(contact.title)) }
        rows += contact.phones.map { "TEL;TYPE=CELL:" + plain($0) }
        rows += contact.emails.map { "EMAIL;TYPE=INTERNET:" + plain($0) }
        rows += contact.urls.map { "URL:" + plain($0) }
        if !contact.signalLink.isEmpty { rows.append("URL:" + plain(contact.signalLink)) }
        if !contact.signal.isEmpty { rows.append("NOTE:" + escape("Signal: " + contact.signal)) }
        rows.append("END:VCARD")
        return rows.map { $0 + "\r\n" }.joined()
    }

    /// A value that is not text (an address, a number): as written, less any line break, which would end its line.
    nonisolated static func plain(_ value: String) -> String {
        value.components(separatedBy: .newlines).joined()
    }

    /// A vCard 3.0 text value: backslash, comma and semicolon escaped, each line break (CRLF, CR or LF) as `\n`.
    nonisolated static func escape(_ value: String) -> String {
        value.replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: ",", with: "\\,")
            .replacingOccurrences(of: ";", with: "\\;")
            .replacingOccurrences(of: "\r\n", with: "\\n")
            .replacingOccurrences(of: "\r", with: "\\n")
            .replacingOccurrences(of: "\n", with: "\\n")
    }
}
