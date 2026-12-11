import SwiftUI

/// *(w18)* The talk key (Atin, Dec 3: "I should be able to mark when a talk starts and ends"), at the right end of the
/// hearing band's agent line on the live screen, so one tap from anywhere on it marks a talk: START TALK in casual
/// mode (an outlined key), and in talk mode TALK MODE · END in the accent, so the screen says plainly that he is in
/// talk mode (the Menu's Spoken lines NEVER is talk mode too, and reads the same). A scheduled talk's card keeps its
/// own START and END. The plate is 132 x 24, level with the agent line; it takes taps from the band's top to 4 pt
/// under it (34 pt), clear of the first line's slot. `talk.toggle`: value `casual` or `talk`. *(w22 T2)* A mode the
/// room set reads exactly the same, so its END is the same key; a tap that lands as the room changes it does nothing
/// (`AppModel.tapTalk`).
struct TalkKey: View {
    let model: AppModel

    static let width: CGFloat = 132
    static let plate: CGFloat = 24
    /// The band's top padding, where the agent line begins.
    static let top: CGFloat = 6

    var body: some View {
        let on = model.mode == .talk
        let words = on ? "Talk mode · end" : "Start talk"
        Button { model.tapTalk() } label: {
            Text(words.uppercased())
                .font(Theme.mono(11, .bold))
                .tracking(0.66)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .foregroundStyle(on ? Theme.onAccent : Theme.text)
                .frame(width: Self.width, height: Self.plate)
                .background(on ? Theme.accent : Theme.chip)
                .overlay(Rectangle().stroke(on ? Theme.accent : Theme.edge, lineWidth: 1))
                .padding(.top, Self.top)
                .padding(.bottom, 4)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel(on ? "Talk mode. End the talk" : "Start a talk")
        .accessibilityValue(on ? "talk" : "casual")
        .accessibilityIdentifier("talk.toggle")
    }
}
