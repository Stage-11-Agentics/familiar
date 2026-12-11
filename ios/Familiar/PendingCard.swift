import SwiftUI

/// (w13, F60) The card that waits in the feed while a gate request is written (Atin, Thu Dec 3, 10:03 AM: "when jev
/// flags, we need to clearly visually indicate that ... maybe we show the jev question and probabilities while we wait
/// for it to resolve?"). The keeper's spec: `docs/research/w12-settings.md`, *A card that waits: when Jev flags*.
///
/// Exactly a one-line card's height, so the quick card of one line that takes its place moves nothing: the same head,
/// the question in the card text's face on one line, and Jev's three likeliest choices in the 82 pt the rating keys
/// and their line take. The thinking mark moves in the ✕ cell; the head's right end stays empty. No ✕, no keys, no
/// page: a tap does nothing.
struct PendingCard: View {
    let card: Card
    let jev: JevMoment
    @Environment(\.still) private var still

    static let rowHeight: CGFloat = 20
    /// The rating keys' height on a feed card (two rows of keys and the line under them, 4 pt apart).
    static let keysHeight = FeedbackKeys.sideHeight + FeedbackKeys.reasonHeight + FeedbackKeys.lineHeight + 8

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            head
            VStack(alignment: .leading, spacing: 0) {
                question
                choices.padding(.top, 12)
            }
            .padding(.horizontal, 16)
            .padding(.top, 10)
            .padding(.bottom, 14)
        }
        .background(Theme.chip)
        .overlay(Rectangle().stroke(card.read ? Theme.edge : Theme.accent, lineWidth: 1))
        .contentShape(Rectangle())
        .onTapGesture {}
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Self.label(jev))
        .accessibilityIdentifier("pending.\(card.id)")
    }

    /// `Jev flagged a moment. A question nobody answered, 62 percent.` (Jev picks the moment, another model writes the
    /// card; "flags" is Atin's word for it.)
    static func label(_ jev: JevMoment) -> String {
        guard let top = jev.likeliest.first else { return "Jev flagged a moment." }
        return "Jev flagged a moment. \(JevMoment.words(top.name)), \(percent(top.p)) percent."
    }

    static func percent(_ p: Double) -> Int { Int((p * 100).rounded()) }

    private var head: some View {
        HStack(spacing: 10) {
            cells
                .frame(width: 40, height: 32)
                .overlay(alignment: .trailing) { Rectangle().fill(Theme.ruleSoft).frame(width: 1) }
                .accessibilityHidden(true)
            Text("Jev · flagged · \(Clock.hm(card.emittedAt))".uppercased())
                .font(Theme.mono(10.5))
                .tracking(0.63)
                .foregroundStyle(Theme.accent)
                .lineLimit(1)
                .accessibilityIdentifier("pending.\(card.id).head")
            Spacer(minLength: 0)
        }
        .frame(height: 32)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    /// The top line's thinking mark: three cells, one filled in turn.
    @ViewBuilder
    private var cells: some View {
        if still {
            mark(step: 0)
        } else {
            TimelineView(.periodic(from: .now, by: 0.35)) { context in
                mark(step: Int(context.date.timeIntervalSinceReferenceDate / 0.35) % 3)
            }
        }
    }

    private func mark(step: Int) -> some View {
        HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { (i: Int) in
                Rectangle()
                    .fill(i == step ? Theme.ink : Color.clear)
                    .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
                    .frame(width: 6, height: 6)
            }
        }
    }

    /// One line in the card text's face, in exactly a one-line card's height.
    private var question: some View {
        Text("Ag")
            .font(Theme.sans(24, .medium))
            .hidden()
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay(alignment: .leading) {
                Text(AppModel.jevQuestion)
                    .font(Theme.sans(24, .medium))
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .accessibilityIdentifier("pending.\(card.id).text")
            }
    }

    private var choices: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(jev.likeliest.enumerated()), id: \.element.name) { index, choice in
                row(choice.name, choice.p, first: index == 0)
            }
            Text("Worth a glance \(Self.percent(jev.worthAGlance))%".uppercased())
                .font(Theme.mono(10.5))
                .tracking(0.63)
                .monospacedDigit()
                .foregroundStyle(Theme.dim)
                .frame(height: FeedbackKeys.lineHeight, alignment: .leading)
                .padding(.top, 4 + Self.rowHeight * CGFloat(3 - jev.likeliest.count))
                .accessibilityIdentifier("pending.\(card.id).glance")
        }
        .frame(maxWidth: .infinity, minHeight: Self.keysHeight, maxHeight: Self.keysHeight, alignment: .topLeading)
    }

    private func row(_ name: String, _ p: Double, first: Bool) -> some View {
        let ink = first ? Theme.text : Theme.text2
        return HStack(spacing: 0) {
            Text(JevMoment.words(name).uppercased())
                .font(Theme.mono(12, .bold))
                .foregroundStyle(ink)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .frame(width: 208, alignment: .leading)
            ZStack(alignment: .leading) {
                Rectangle().fill(Theme.edge)
                Rectangle().fill(ink).frame(width: 88 * p)
            }
            .frame(width: 88, height: 6)
            Spacer(minLength: 0)
            Text("\(Self.percent(p))%")
                .font(Theme.mono(12, .bold))
                .monospacedDigit()
                .foregroundStyle(ink)
                .frame(width: 34, alignment: .trailing)
        }
        .frame(height: Self.rowHeight)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(JevMoment.words(name))
        .accessibilityValue("\(Self.percent(p)) percent")
        .accessibilityIdentifier("pending.\(card.id).choice.\(name)")
    }
}
