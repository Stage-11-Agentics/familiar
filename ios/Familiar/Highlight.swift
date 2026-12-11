import SwiftUI
import UIKit

/// *(w22)* HIGHLIGHT (day 2, ticket H2): one press keeps "what just caught my eye". The press is `AppModel.highlight`:
/// `highlight` {`id`, `at`, `sample`, `via`} goes after the audio recorded before it; the server confirms with a `mark`
/// card carrying the `id`, and the deeper look's card about that stretch follows under it in the feed.
enum Highlight {
    /// How the press was made, as `highlight.via` says it.
    enum Via: String {
        case phone, shortcut
    }

    /// A press while the key reads KEPT for it: its id, when, and the session's engine it went to.
    struct Press: Equatable {
        let id: String
        let at: Date
        let session: ObjectIdentifier
    }

    /// How long the key reads KEPT.
    static let keptFor: TimeInterval = 3

    static let key = "Highlight"
    static let hint = "Keeps the last minute of what was said"

    /// A press's id: `h` and 16 hex digits.
    static func newID() -> String {
        "h" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(16).lowercased()
    }

    /// The key's words for a press made at `at`: `Kept 2:14`, the hour on a 12-hour clock.
    static func kept(at date: Date, calendar: Calendar = .current) -> String {
        let time = calendar.dateComponents([.hour, .minute], from: date)
        let hour = (time.hour ?? 0) % 12
        return String(format: "Kept %d:%02d", hour == 0 ? 12 : hour, time.minute ?? 0)
    }

    /// The press's light haptic (the input's audio session allows haptics while it records).
    @MainActor
    static func tapLightly() {
        guard UIApplication.shared.applicationState == .active else { return }
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
    }
}

/// *(w22)* The key in the middle of the band under the feed. It reads HIGHLIGHT, and for 3 s after a press KEPT and the
/// time, inverted, in the same frame. Dim off the record and while the session ends. `highlight.keep`: value `ready`,
/// `kept` or `off`.
struct HighlightKey: View {
    let model: AppModel

    var body: some View {
        let kept = model.keptHighlight()
        let off = !model.onRecord || model.ending
        let words = kept.map { Highlight.kept(at: $0.at) } ?? Highlight.key
        Button { model.highlight() } label: {
            Text(words.uppercased())
                .monospacedDigit()
                .minimumScaleFactor(0.8)
        }
        // Upper-cased here: the style's `textCase` would upper-case the accessibility value too.
        .buttonStyle(FlatButtonStyle(inverted: kept != nil, height: 42, uppercase: false))
        .opacity(off ? 0.45 : 1)
        .disabled(off)
        .accessibilityLabel(words)
        .accessibilityHint(Highlight.hint)
        .accessibilityValue(off ? "off" : kept != nil ? "kept" : "ready")
        .accessibilityIdentifier("highlight.keep")
    }
}
