import UIKit

/// (d3, Feed Speed) A synthetic day of cards shaped like day two's feed at the conference (Sat Dec 5, one session of
/// 10 h 45 min, 400 cards): its kinds in their proportions and text lengths, ten people with a photo, a talk and
/// links, talk notices with START, two conversations, the cards he had read and the three he closed. Every word is
/// made up, from the lists below; the same day every run. `W13CostProbes` draws it, and so may any probe that needs a
/// full day on the screen.
@MainActor
enum DayLoad {
    /// A kind, how many of 400 day two had, and the length range of their text in characters.
    struct Share {
        let kind: String
        let count: Int
        let chars: ClosedRange<Int>
    }

    /// Day two's mix, per 400 cards.
    static let shares: [Share] = [
        Share(kind: "comment", count: 175, chars: 180...548),
        Share(kind: "question", count: 70, chars: 120...370),
        Share(kind: "fact", count: 37, chars: 160...372),
        Share(kind: "notice", count: 36, chars: 40...164),
        Share(kind: "remember", count: 25, chars: 40...235),
        Share(kind: "attended", count: 13, chars: 60...76),
        Share(kind: "page", count: 12, chars: 80...175),
        Share(kind: "person", count: 10, chars: 100...191),
        Share(kind: "afterglow", count: 8, chars: 180...224),
        Share(kind: "mark", count: 7, chars: 38...38),
        Share(kind: "talk", count: 5, chars: 440...532),
        Share(kind: "feedback", count: 1, chars: 163...163),
        Share(kind: "undertow", count: 1, chars: 195...195),
    ]
    /// Of the notices, how many carry a talk's START key (day two: 29 cards named a talk).
    static let signals = 29
    /// Day two: 329 of 400 read, 3 closed, 2 with a conversation.
    static let unread = 71
    static let closed = 3
    static let threads = 2

    /// The day's messages, oldest first, `count` of them (400 is day two), each a `card` message as the server sends
    /// it. Talks start `talks` from now and later (keep it hours away, so no countdown turns while a probe runs).
    static func messages(_ count: Int = 400, talks: Date) -> [[String: Any]] {
        var rng = Seeded(seed: 20261205)
        // The kinds in day two's proportions, spread through the day in a fixed shuffle.
        var kinds: [Share] = shares.flatMap { share in
            Array(repeating: share, count: max(0, Int((Double(share.count) * Double(count) / 400).rounded())))
        }
        while kinds.count < count { kinds.append(shares[0]) }
        kinds = Array(kinds.prefix(count))
        for i in stride(from: kinds.count - 1, to: 0, by: -1) { kinds.swapAt(i, rng.next(i + 1)) }
        var signalsLeft = Int((Double(signals) * Double(count) / 400).rounded())
        let start = Date().addingTimeInterval(-10.75 * 3600)
        return kinds.enumerated().map { n, share in
            var msg: [String: Any] = [
                "type": "card", "id": "d\(n + 1)", "kind": share.kind,
                "emitted_at": Clock.stamp(start.addingTimeInterval(Double(n) * 96)),
                "text": words(rng.length(share.chars), &rng),
            ]
            if share.kind == "person" {
                let slug = "made-up-\(n + 1)"
                let first = firstNames[n % firstNames.count], last = lastNames[(n / 3) % lastNames.count]
                let at = talks.addingTimeInterval(Double(n % 4) * 1800)
                msg["heard"] = "mentioned"
                msg["photo_url"] = "/people/\(slug)/photo"
                msg["person"] = [
                    "slug": slug, "name": "\(first) \(last)",
                    "one_line": words(rng.length(150...227), &rng),
                    "look_for": words(40, &rng),
                    "openers": [words(rng.length(50...90), &rng) + "?", words(rng.length(50...90), &rng) + "?"],
                    "talks": [["starts_at": Clock.stamp(at), "ends_at": Clock.stamp(at.addingTimeInterval(2700)),
                               "stage": "Stage \(1 + n % 3)", "title": words(rng.length(30...60), &rng)]],
                    "links": [["label": "Site", "url": "https://example.org/\(slug)"],
                              ["label": "Writing", "url": "https://example.org/\(slug)/notes"]],
                    "track": "Commons", "listed_as": "Speaker",
                ]
            } else if share.kind == "notice", signalsLeft > 0 {
                signalsLeft -= 1
                let at = talks.addingTimeInterval(Double(n % 5) * 1800)
                msg["signal"] = ["talk": "t\(n + 1)", "title": words(rng.length(30...60), &rng),
                                 "ends_at": Clock.stamp(at.addingTimeInterval(2700))]
            }
            return msg
        }
    }

    /// Draws the day into `model` as the server would send it, then marks it as he left it: read but for the newest
    /// `unread`, three closed, two with a conversation, every person's photo drawn.
    static func load(_ model: AppModel, count: Int = 400, talks: Date) throws {
        for msg in messages(count, talks: talks) {
            model.received(try JSONSerialization.data(withJSONObject: msg))
        }
        let scale = Double(count) / 400
        let unreadFrom = model.cards.count - Int((Double(unread) * scale).rounded())
        var cards = model.cards
        for i in cards.indices where i < unreadFrom { cards[i].read = true }
        model.cards = cards
        let ids = model.cards.map(\.id)
        for i in 0..<Int((Double(closed) * scale).rounded()) {
            model.closed.insert(ids[(i * 97 + 31) % max(1, ids.count - 2)])
        }
        for i in 0..<Int((Double(threads) * scale).rounded()) {
            let key = ids[(i * 131 + 57) % ids.count]
            let at = Date().addingTimeInterval(-3600)
            model.threads[key] = ChatThread(messages: [
                ChatMessage(id: "q\(i)", role: .you, text: "What did they mean by the second point?", at: at),
                ChatMessage(id: "a\(i)", role: .agent, text: "That the gauge reads high when the wind is onshore.",
                            at: at.addingTimeInterval(20), replyTo: "q\(i)"),
            ])
        }
        for card in model.cards where card.person != nil { model.photos[card.id] = .drawn(photo) }
    }

    /// A made-up face's place: a 192 px square of two tones.
    static let photo: UIImage = UIGraphicsImageRenderer(size: CGSize(width: 192, height: 192)).image { ctx in
        UIColor(white: 0.35, alpha: 1).setFill()
        ctx.fill(CGRect(x: 0, y: 0, width: 192, height: 192))
        UIColor(white: 0.6, alpha: 1).setFill()
        ctx.cgContext.fillEllipse(in: CGRect(x: 56, y: 36, width: 80, height: 80))
        ctx.fill(CGRect(x: 36, y: 128, width: 120, height: 64))
    }

    // MARK: made-up words

    private static let firstNames = ["Dana", "Wren", "Ines", "Tomas", "Juno", "Odile", "Kai", "Marisol", "Bram", "Lio"]
    private static let lastNames = ["Reyes", "Ito", "Halloran", "Vesk", "Amadi", "Lindqvist", "Okafor", "Brennan"]
    private static let vocabulary = """
        the tide gauge harbour reads high when wind turns onshore and nobody checked tables against it until late \
        summer board wants a second sensor before spring because readings drift with temperature in the shallow \
        channel a model of the estuary could show where silt gathers after storms and which moorings move first \
        volunteers walk the seawall each morning with a notebook counting cracks gulls and loose stones then send \
        photos to the office where an intern files them by date the question is whether anyone reads them before \
        the next season of repairs begins or the budget closes for the year talk about commons maps open data \
        shared tools and who keeps them running when grant money ends
        """.split(separator: " ").map(String.init)

    /// About `chars` characters of made-up sentences.
    static func words(_ chars: Int, _ rng: inout Seeded) -> String {
        var out = ""
        var sentence = 0
        while out.count < chars {
            var word = vocabulary[rng.next(vocabulary.count)]
            if sentence == 0 { word = word.prefix(1).uppercased() + word.dropFirst() }
            out += (out.isEmpty ? "" : " ") + word
            sentence += 1
            if sentence > 8 + rng.next(8) {
                out += "."
                sentence = 0
            }
        }
        return out.hasSuffix(".") ? out : out + "."
    }

    /// A small fixed-seed generator: the same day every run.
    struct Seeded {
        var state: UInt64

        init(seed: UInt64) { state = seed }

        mutating func next(_ bound: Int) -> Int {
            state = state &* 6364136223846793005 &+ 1442695040888963407
            return Int((state >> 33) % UInt64(max(1, bound)))
        }

        mutating func length(_ range: ClosedRange<Int>) -> Int {
            range.lowerBound + next(range.upperBound - range.lowerBound + 1)
        }
    }
}
