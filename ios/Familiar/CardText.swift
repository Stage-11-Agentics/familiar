import SwiftUI

/// *(D2, Sat Dec 5)* A card's words in the feed, held to `lines` lines however long they run (day 2: an answer to what
/// he asks may run to 300 words in the card itself). The text is drawn with `lineLimit(lines)`, so a card that runs
/// past is exactly as high as one whose words fill those lines: the feed keeps its rhythm, and a card never grows in
/// place. Whether the words run past is measured as drawn: the same text, hidden behind it, allowed one line more; if
/// that draws taller, there is more. Then READ ALL · <n> WORDS lies over the end of the last line, on a short fade into
/// the card's ground, and opens the card's page, as a tap on the card does. The key is an overlay: its coming changes
/// no size, so nothing moves when it appears. Words that fit are drawn exactly as before.
///
/// Identifiers: the text's own (`<card>.text`, a line said aloud's `<card>.stop`), value `clamped` or `whole`; the key
/// `<card>.read_all`, label `Read all, <n> words`.
struct CardText: View {
    /// A card of the room's in the feed: eight lines at most (his own words keep their six).
    nonisolated static let feedLines = 8
    /// *(D2)* On a card's page, words past this many are drawn at `pageLongSize` instead of 28 pt, so a long answer
    /// reads as a page and not as a column of a few words a line. A card of a glance's length looks as it always did.
    nonisolated static let pageLongWords = 60
    nonisolated static let pageSize: CGFloat = 28
    nonisolated static let pageLongSize: CGFloat = 21

    let text: String
    let font: Font
    let lines: Int
    /// The text's identifier (and the key's stem).
    let identifier: String
    /// The key's identifier.
    let readAllID: String
    /// The ground the fade runs into: the card's.
    var ground: Color = Theme.chip
    let readAll: () -> Void

    /// The text's height as drawn, and with one line more allowed.
    @State private var shown: CGFloat = 0
    @State private var more: CGFloat = 0

    /// There is more than `lines` lines of it (half a point for rounding).
    private var clamped: Bool { shown > 0 && more > shown + 0.5 }

    var body: some View {
        Text(text)
            .font(font)
            .lineLimit(lines)
            .truncationMode(.tail)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { if shown != $0 { shown = $0 } }
            .background(alignment: .topLeading) {
                // One line more than shown: a bounded layout, whatever the length (never the whole 300 words).
                Text(text)
                    .font(font)
                    .lineLimit(lines + 1)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .hidden()
                    .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { if more != $0 { more = $0 } }
            }
            .accessibilityValue(clamped ? "clamped" : "whole")
            .accessibilityIdentifier(identifier)
            .overlay(alignment: .bottomTrailing) {
                if clamped {
                    // In the last line's band: the clamped text is `lines` lines of one height.
                    ReadAllKey(words: Self.words(text), ground: ground, identifier: readAllID, action: readAll)
                        .frame(height: shown / CGFloat(lines))
                }
            }
    }

    /// The words in a text, as READ ALL counts them: runs between spaces and line ends.
    nonisolated static func words(_ text: String) -> Int {
        text.split(whereSeparator: { $0.isWhitespace }).count
    }

    /// `READ ALL · 180 WORDS` (`READ ALL · 1 WORD`).
    nonisolated static func readAllWords(_ words: Int) -> String {
        "Read all · \(words) \(words == 1 ? "word" : "words")"
    }

    /// *(D2)* The size a card's page draws its words at: `pageSize` (28 pt), or `pageLongSize` past `pageLongWords`
    /// words.
    nonisolated static func pageFont(_ text: String) -> CGFloat {
        words(text) > pageLongWords ? pageLongSize : pageSize
    }
}

/// *(D2)* READ ALL · <n> WORDS: a fade from the text into the card's ground, then the key, mono 10.5 bold capitals on
/// the rating keys' ground and edge, 22 pt high, centred in the last line's band. The whole card opens its page too; the
/// key says that there is more, and how much.
struct ReadAllKey: View {
    static let height: CGFloat = 22
    static let fade: CGFloat = 28

    let words: Int
    let ground: Color
    let identifier: String
    let action: () -> Void

    var body: some View {
        let label = CardText.readAllWords(words)
        HStack(spacing: 0) {
            LinearGradient(colors: [ground.opacity(0), ground], startPoint: .leading, endPoint: .trailing)
                .frame(width: Self.fade)
            Button(action: action) {
                Text(label.uppercased())
                    .font(Theme.mono(10.5, .bold))
                    .tracking(10.5 * 0.06)
                    .lineLimit(1)
                    .fixedSize()
                    .foregroundStyle(Theme.text)
                    .padding(.horizontal, 8)
                    .frame(height: Self.height)
                    .background(Theme.surface)
                    .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                    // 44 pt to the touch, above and below the key.
                    .contentShape(Rectangle().inset(by: -11))
            }
            .buttonStyle(PressDim())
            .padding(.leading, 6)
            .frame(maxHeight: .infinity)
            .background(ground)
            .accessibilityLabel(label)
            .accessibilityIdentifier(identifier)
        }
        .fixedSize(horizontal: true, vertical: false)
    }
}
