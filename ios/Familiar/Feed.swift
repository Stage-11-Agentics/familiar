import Foundation

/// (w13) One message of a card's conversation: his question, the agent's answer, or why there was none.
struct ChatMessage: Codable, Equatable, Identifiable {
    enum Role: String, Codable { case you, agent, notice }

    /// His: the `say`'s ref. The agent's: `<session>/<card id>` of the card that answered (cards are numbered per
    /// session, and a conversation on an earlier session's card is answered in this one).
    let id: String
    let role: Role
    let text: String
    let at: Date
    /// The agent's and a notice's: the ref of the question it settles.
    var replyTo: String?
    /// (w13) Who it was asked of, or who answered it (`gregorovich`, `phosphor`), kept with it: the conversation names
    /// that agent whatever agent a later session talks to. Nil in one kept before this was.
    var agent: String? = nil
    /// (w16) The agent's reply that asks to say a line aloud: its proposal's id, in the session that answered. The page
    /// draws SAY IT under it while the proposal waits, and afterwards what became of it. Nil for every other message.
    var offer: String? = nil
    /// (SA4) The agent's reply that is a card: the card's kind (`answer`, `fact`, ...), so a sentence for the room
    /// has SAY OUT LOUD under it on the page. Nil for every other message, and in one kept before this was.
    var kind: String? = nil
    /// *(w21)* The agent's reply that is a person card (a note he typed in CHAT, answered with that person's card): who,
    /// so the conversation draws them with their notes and a NOTE key. Nil for every other message.
    var person: ChatPerson? = nil
    /// *(d3)* The notice that offers to strike what he typed an ask for (`card.strike`): the page draws STRIKE under
    /// it. Nil for every other message, and in one kept before this was.
    var strike: StrikeOffer? = nil

    var author: Agent? { agent.flatMap(Agent.init(rawValue:)) }
}

/// *(w21)* A person answered in a conversation: their slug, name and line.
struct ChatPerson: Codable, Equatable {
    let slug: String
    let name: String
    let oneLine: String
}

/// (w13) A card's conversation on its page: the messages in order, the question still on its way, and whether a reply
/// came that he has not seen.
struct ChatThread: Codable, Equatable {
    var messages: [ChatMessage] = []
    /// The ref of the question waiting for its answer, and when it went.
    var waiting: String?
    var since: Date?
    var fresh = false

    var replies: Int { messages.filter { $0.role == .agent }.count }
}

/// (w13) A question on its way, as the screen holds it: its ref, the card it was asked on (by key), when, and the `say`
/// as it went (JSON); whether it went out on the link there is now, and when its answer's time began (nil while that
/// time does not run: no link, not out yet, or off the record).
struct Asking: Equatable {
    let ref: String
    let key: String
    let at: Date
    let say: String
    var out = false
    var clock: Date?

    var stored: LocalSession.StoredAsk { LocalSession.StoredAsk(ref: ref, key: key, at: at, say: say) }
}

/// (w13) A card of words' MORE: on its way (its ref), here, or why it did not come.
enum MoreState: Equatable {
    case coming(ref: String, since: Date)
    case here(String)
    case failed(String)
}

/// (w13) A card in the feed: this session's (its key is its id) or an earlier session's of the same day (its key is
/// `<session>/<id>`), with the session line over it when it is the newest card of a session that ended.
struct FeedEntry: Identifiable, Equatable {
    let key: String
    let card: Card
    /// The earlier session it belongs to; nil for this session's.
    let session: String?
    var mark: String?

    var id: String { key }
}

/// (w13) An earlier session of the phone's local day, as the feed shows it.
struct EarlierSession: Equatable {
    let id: String
    let startedAt: Date?
    /// When End was tapped (or the server stopped it), when the phone has it.
    let endedAt: Date?
}

/// (w13) The day on the phone: each session's cards, kept beside its lines (`feed.json` in its folder) with what he
/// did to each, so a relaunch draws the feed as he left it and the next session's feed holds the day.
extension LocalSession {
    struct StoredCard: Codable {
        /// The card as the server sent it (a line said aloud and his own conversation as the phone wrote them), JSON.
        var msg: String
        var closed = false
        var read = false
        var verdict: String?
        /// `sending`, `sent` or `failed`, with the ref it went with.
        var sendState: String?
        var sendRef: String?
        var speech: String?
        var thread: ChatThread?
        var more: String?
        /// (w13) Why a rating was not sent, as the server said.
        var sendWhy: String?
        /// (w13) The card id the rating went with, when not this card's: the card this one took the place of.
        var sendTarget: String?
    }

    /// (w13) A question on its way when the feed was kept: its ref, the card it was asked on (its key), when, and the
    /// `say` as it went (JSON), sent again with the same ref on the session's next link, after a relaunch too.
    struct StoredAsk: Codable, Equatable {
        var ref: String
        var key: String
        var at: Date
        var say: String
    }

    struct FeedFile: Codable {
        var cards: [StoredCard] = []
        /// (w13) This session's questions on their way, oldest first (nil in a feed kept before this was).
        var asking: [StoredAsk]? = nil
        /// (w16, CO5) When SAY IT was pressed, by proposal id, in seconds since 1970, so the bound on a late `speak`
        /// outlives a relaunch (nil in a feed kept before this was).
        var pressed: [String: Double]? = nil
        /// *(d3; Astra on a1ea8994, item 1)* The `strike` events this session's copy has taken, by id (nil in a feed
        /// kept before this was, or with none): every resume sends them all again, and one taken already changes nothing.
        var struck: [String]? = nil
    }

    private static func feedFile(_ id: String) -> URL {
        sessionsRoot.appendingPathComponent(id, isDirectory: true).appendingPathComponent("feed.json")
    }

    /// Writes a session's feed whole, atomically, off the main thread and in order. (w13) A session the server has not
    /// named yet keeps its feed from the first question, even before its recording's folder is made; once it is named
    /// (its folder moved), a write that crossed the rename is dropped, and the screen keeps the feed under the name.
    /// The rename runs on this queue too (`renaming`), so no write falls between the move and its metadata.
    static func keepFeed(_ file: FeedFile, in id: String) {
        guard let data = try? JSONEncoder().encode(file) else { return }
        let url = feedFile(id)
        feedQueue.async {
            let dir = url.deletingLastPathComponent()
            if !FileManager.default.fileExists(atPath: dir.path) {
                guard id.hasPrefix(pendingPrefix), !named(startID: String(id.dropFirst(pendingPrefix.count))) else { return }
                try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            }
            try? data.write(to: url, options: .atomic)
        }
    }

    /// (w13) Whether the recording begun with this `start_id` has been named: its folder is under another name, whatever
    /// its metadata says yet (a kill between `adopt`'s move and its save leaves the old name in it).
    private static func named(startID: String) -> Bool {
        sessionDirs.contains { dir in
            guard !dir.lastPathComponent.hasPrefix(pendingPrefix), let meta = readMeta(dir) else { return false }
            return meta.start_id == startID
        }
    }

    /// (w13) `adopt`'s move and save, on the feed's queue: a feed write runs wholly before them or wholly after.
    /// Nothing on this queue waits for another, so the engine's queue may wait for it.
    static func renaming<T>(_ body: () throws -> T) rethrows -> T {
        try feedQueue.sync(execute: body)
    }

    /// (w13) A pending folder with no `session.json` is a feed write's alone (an older build made one in the naming's
    /// gap): no session, never left open, never in the day. Removed at launch, but one whose recording an engine in
    /// this process holds.
    static func dropOrphans() {
        feedQueue.sync {
            for dir in sessionDirs where dir.lastPathComponent.hasPrefix(pendingPrefix) {
                let startID = String(dir.lastPathComponent.dropFirst(pendingPrefix.count))
                guard !FileManager.default.fileExists(atPath: dir.appendingPathComponent("session.json").path),
                      samples(in: dir.appendingPathComponent("audio.pcm")) == 0,    // never a folder holding audio
                      Recorders.shared.holder(of: startID) == nil else { continue }
                try? FileManager.default.removeItem(at: dir)
            }
        }
    }

    /// (w13) Posted on the main queue when a rating's answer is kept in its session's feed: `session`, `ref`, `sent`
    /// and, when not sent, `why`.
    static let ratingSettled = Notification.Name("com.gregorovich.familiar.rating-settled")

    /// (w13) A rating's answer, heard by its own session's engine (after End and a relaunch too), kept with its card in
    /// that session's feed; then told to the screen (`ratingSettled`), which shows it on the card wherever it is.
    static func settleRating(_ ref: String, in id: String, sent: Bool, why: String?) {
        let url = feedFile(id)
        feedQueue.async {
            var file = feed(of: id)
            if let i = file.cards.firstIndex(where: { $0.sendRef == ref && $0.sendState == "sending" }) {
                file.cards[i].sendState = sent ? "sent" : "failed"
                file.cards[i].sendWhy = sent ? nil : why
                if let data = try? JSONEncoder().encode(file) { try? data.write(to: url, options: .atomic) }
            }
            DispatchQueue.main.async {
                var info: [String: Any] = ["session": id, "ref": ref, "sent": sent]
                if let why { info["why"] = why }
                NotificationCenter.default.post(name: ratingSettled, object: nil, userInfo: info)
            }
        }
    }

    /// (w13) The ratings a session's feed still has on their way, as `react`s with their refs and the card ids they
    /// went with: they go with that session's own engine (an ended one finishing after a relaunch), never with another.
    static func ratingsOnTheirWay(in id: String) -> [[String: String]] {
        feedQueue.sync { feed(of: id) }.cards.compactMap { stored in
            guard stored.sendState == "sending", let ref = stored.sendRef, !ref.isEmpty, let verdict = stored.verdict,
                  let msg = (try? JSONSerialization.jsonObject(with: Data(stored.msg.utf8))) as? [String: Any],
                  let card = msg["id"] as? String else { return nil }
            return ["type": "react", "id": stored.sendTarget ?? card, "verdict": verdict, "via": "phone", "ref": ref]
        }
    }

    /// Waits for every feed write asked for so far (an End, before the next session reads the day).
    static func flushFeeds() {
        feedQueue.sync {}
    }

    static func feed(of id: String) -> FeedFile {
        guard let data = try? Data(contentsOf: feedFile(id)) else { return FeedFile() }
        return (try? JSONDecoder().decode(FeedFile.self, from: data)) ?? FeedFile()
    }

    private static let feedQueue = DispatchQueue(label: "com.gregorovich.familiar.feed")

    /// Every stored session that began on the phone's local day `day`, oldest first, but `except`: metadata only,
    /// nothing opened or repaired.
    static func sessions(on day: DateInterval, except: String?) -> [EarlierSession] {
        sessionDirs.compactMap { (dir: URL) -> (Date, EarlierSession)? in
            guard let meta = readMeta(dir), meta.session_id != except, !meta.session_id.hasPrefix(pendingPrefix),
                  let started = Clock.parse(meta.started_at), day.contains(started) else { return nil }
            let ended = (meta.ended_at ?? meta.stopped_at).flatMap(Clock.parse)
            return (started, EarlierSession(id: meta.session_id, startedAt: started, endedAt: ended))
        }
        .sorted { $0.0 < $1.0 }
        .map(\.1)
    }
}
