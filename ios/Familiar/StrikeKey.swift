import SwiftUI

/// (d3) The offer a `notice` carries when he asked to strike (`card.strike`, PROTOCOL.md "Strike the last minute"):
/// the offer's id and its span, in seconds of the session's audio. Read leniently: no object, or no id, no offer.
struct StrikeOffer: Codable, Equatable, Sendable {
    let id: String
    let from: Double
    let to: Double

    init(id: String, from: Double, to: Double) {
        self.id = id
        self.from = from
        self.to = to
    }

    init?(_ value: Any?) {
        guard let raw = value as? [String: Any], let id = raw["id"] as? String, !id.isEmpty else { return nil }
        self.id = id
        from = (raw["from"] as? NSNumber)?.doubleValue ?? 0
        to = (raw["to"] as? NSNumber)?.doubleValue ?? 0
    }

    /// The same span as a `strike` event's `from` and `to` (the server rounds both to the millisecond).
    func spans(_ from: Double, _ to: Double) -> Bool {
        abs(self.from - from) < 0.002 && abs(self.to - to) < 0.002
    }

    /// How long the server keeps an offer for his tap (`strike.OFFER_S`).
    static let life: TimeInterval = 600
}

/// (d3) One row under a notice that offers a strike, full width, 44 high, in the same place whatever it reads, so
/// nothing under it moves when it changes (`AppModel.strikeState`). STRIKE is a key in the feed's SAY OUT LOUD look;
/// its tap is `AppModel.strike`, which sends `strike` `{id}` once, on a link that is up, and keeps Rule 8's guards.
/// Every other state is words alone, in the second ink, and takes no tap: STRIKING (sent, until the strike comes),
/// STRUCK, OFFER LAPSED, and NO LINK (nothing is kept to send later: the offer lapses). `strike.offer`, value the state.
struct StrikeKey: View {
    let model: AppModel
    let offer: StrikeOffer
    /// The card's key in the feed, or the page's key the conversation is on.
    let key: String
    /// When the offer was made (the card's or the message's `emitted_at`).
    let emitted: Date
    /// On a page, not in the feed: which of Rule 8's guards holds it.
    let onPage: Bool
    /// What it reads, as the caller drew it.
    let state: AppModel.StrikeState
    static let height: CGFloat = 44

    var body: some View {
        if state == .open {
            Button { model.strike(offer, key: key, emitted: emitted, onPage: onPage, drawn: state) } label: {
                face("STRIKE", ink: Theme.text)
                    .background(Theme.surface)
                    .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Strike it")
            .accessibilityValue(state.rawValue)
            .accessibilityIdentifier("strike.offer")
        } else {
            face(words, ink: Theme.text2)
                .allowsHitTesting(false)
                .accessibilityElement(children: .ignore)
                .contentShape(.accessibility, Rectangle())   // the element is the row's frame, not its words'
                .accessibilityLabel(words.capitalized)
                .accessibilityValue(state.rawValue)
                .accessibilityIdentifier("strike.offer")
        }
    }

    private var words: String {
        switch state {
        case .open: "STRIKE"
        case .sent: "STRIKING"
        case .struck: "STRUCK"
        case .lapsed: "OFFER LAPSED"
        case .offline: "STRIKE · NO LINK"
        }
    }

    private func face(_ words: String, ink: Color) -> some View {
        ZStack {
            Color.clear
            Text(words)
                .font(Theme.mono(12, .bold))
                .tracking(12 * 0.06)
                .lineLimit(1)
                .foregroundStyle(ink)
        }
        .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height)
    }
}

/// (d3) An ask to strike he typed, answered in its conversation with the offer: its words as the agent's (no "No
/// answer", no ASK AGAIN: it answered him), then STRIKE (`strike.offer`) while the offer stands. `chat.message.<n>`:
/// label the offer's words, value `notice`. Its own view, as ThreadPersonRow is, so a probe can host it alone.
struct ThreadStrikeRow: View {
    let message: ChatMessage
    let offer: StrikeOffer
    let index: Int
    let model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 3) {
                Caption(CardPage.head(message, fallback: model.agent), size: 10.5, color: Theme.text2)
                    .frame(height: 18)
                Text(RichText.plain(message.text))
                    .font(Theme.sans(16))
                    .foregroundStyle(Theme.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 12)
            .padding(.top, 7)
            .padding(.bottom, 10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.chip)
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(message.text)
            .accessibilityValue("notice")
            .accessibilityIdentifier("chat.message.\(index)")
            if let state = model.strikeState(offer, key: message.id, emitted: message.at) {
                StrikeKey(model: model, offer: offer, key: message.id, emitted: message.at, onPage: true, state: state)
            }
        }
    }
}
