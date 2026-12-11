import SwiftUI
import UIKit

/// *(w22 C2)* The guest screen, over whatever screen is up while a conversation is on (RootView's last overlay), so the
/// live screen under it, its recording and its words go on as they are.
struct ConverseOverlay: ViewModifier {
    let model: AppModel

    func body(content: Content) -> some View {
        content.overlay {
            if model.converse.phase != .closed { ConverseView(model: model, converse: model.converse) }
        }
    }
}

/// *(w22 C2)* The guest screen: the one-line notice and END at the top; the conversation, the agent's answers in large
/// type; at the foot, the guest's words as they are heard and a box to type in with SEND. Nothing is spoken. The
/// keyboard never comes up by itself. Its parts keep their heights whatever is said, so nothing under a finger moves.
/// `converse.view` is the screen; `converse.end`, `converse.notice`, `converse.answer` (the newest answer),
/// `converse.heard`, `converse.field`, `converse.send` and `converse.state` (its value: `opening`, `open`, `ended`)
/// its parts.
struct ConverseView: View {
    let model: AppModel
    @Bindable var converse: Converse
    @FocusState private var typing: Bool

    /// The answers' size: large enough to read at arm's length.
    static let answerSize: CGFloat = 28
    static let guestSize: CGFloat = 19
    /// The heard words' line: two lines of this size, always.
    static let heardSize: CGFloat = 20

    var body: some View {
        VStack(spacing: 0) {
            top
            conversation
            foot
        }
        .background(Theme.surface.ignoresSafeArea())
        .foregroundStyle(Theme.text)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("converse.view")
        .onChange(of: typing) { _, now in converse.typing = now }
        // The guest reads: the screen stays awake while it is up, and goes back to his setting after.
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
        .onDisappear { model.updateIdle() }
    }

    // MARK: the top

    private var top: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Caption("Talk with \(converse.agent.displayName)", size: 11, color: Theme.text)
                    Caption(stateWords, size: 10.5, color: stateColor)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(stateWords)
                        .accessibilityValue(stateValue)
                        .accessibilityIdentifier("converse.state")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Button {
                    typing = false
                    converse.end()
                } label: {
                    HStack(spacing: 10) {
                        Rectangle().fill(converse.isEnded ? Theme.ink : Theme.onAccent).frame(width: 14, height: 14)
                        Text(converse.isEnded ? "CLOSE" : "END")
                            .font(Theme.mono(16, .bold))
                            .tracking(1.2)
                    }
                    .foregroundStyle(converse.isEnded ? Theme.ink : Theme.onAccent)
                    .frame(width: 132, height: 56)
                    .background(converse.isEnded ? Theme.chip : Theme.accent)
                    .overlay(Rectangle().stroke(converse.isEnded ? Theme.edge : Theme.accent, lineWidth: 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .accessibilityLabel(converse.isEnded ? "Close" : "End the conversation")
                .accessibilityIdentifier("converse.end")
            }
            Text(Converse.notice(converse.agent))
                .font(Theme.sans(17, .medium))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("converse.notice")
        }
        .padding(.horizontal, 16)
        .padding(.top, 12)
        .padding(.bottom, 14)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }

    private var stateWords: String {
        switch converse.phase {
        case .closed: ""
        case .opening: "Opening…"
        case .open: converse.thinking ? "\(converse.agent.displayName) is thinking…" : "Listening · speak or type"
        case .ended(let why): "Ended · \(why)"
        }
    }

    private var stateValue: String {
        switch converse.phase {
        case .closed: "closed"
        case .opening: "opening"
        case .open: "open"
        case .ended: "ended"
        }
    }

    private var stateColor: Color {
        switch converse.phase {
        case .open: converse.thinking ? Theme.accent : Theme.text2
        case .ended: Theme.accent
        default: Theme.text2
        }
    }

    // MARK: the conversation

    private var conversation: some View {
        ScrollViewReader { reader in
            ScrollView {
                ConverseLines(converse: converse)
            }
            .scrollDismissesKeyboard(.interactively)
            // A new line comes into view from its start, so a long answer is read from its first word.
            .onChange(of: converse.lines.last?.id) { _, id in
                guard let id else { return }
                withAnimation(.easeOut(duration: 0.2)) { reader.scrollTo(id, anchor: .top) }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    /// Over the words heard: where the phone's own words stand, so a guest knows to type when there are none.
    nonisolated static func heardCaption(_ status: WordsStatus) -> String {
        switch status {
        case .listening: "Heard · a pause sends it"
        case .starting, .preparing: "Starting the words · type below"
        case .off, .offInMenu: "Words as you speak are off · type below"
        case .paused, .unavailable: "No words on this phone · type below"
        }
    }

    // MARK: the foot

    private var foot: some View {
        let on = converse.phase == .open
        let heard = converse.heard
        let canSend = on && (!converse.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                             || !(heard.settled + heard.volatile).trimmingCharacters(in: .whitespaces).isEmpty)
        return VStack(alignment: .leading, spacing: 8) {
            Caption(Self.heardCaption(model.wordsStatus), size: 10.5)
                .accessibilityIdentifier("converse.heard.caption")
            // Two lines, always: the words as they come, the newest kept in view.
            (Text(heard.settled).foregroundStyle(Theme.text) + Text(heard.volatile).foregroundStyle(Theme.text2))
                .font(Theme.sans(Self.heardSize))
                .lineLimit(2)
                .truncationMode(.head)
                .frame(maxWidth: .infinity, minHeight: Self.heardSize * 2.6, maxHeight: Self.heardSize * 2.6,
                       alignment: .topLeading)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(heard.settled + heard.volatile)
                .accessibilityIdentifier("converse.heard")
            HStack(spacing: 10) {
                TextField("", text: $converse.draft,
                          prompt: Text(converse.isEnded ? "Ended" : "Type instead").foregroundStyle(Theme.dim),
                          axis: .vertical)
                    .font(Theme.sans(17))
                    .lineLimit(2, reservesSpace: true)
                    .focused($typing)
                    .disabled(!converse.isOn)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(Theme.field)
                    .overlay(Rectangle().stroke(typing ? Theme.ink : Theme.edge, lineWidth: 1))
                    .accessibilityIdentifier("converse.field")
                Button("Send") {
                    if converse.send() { typing = false }
                }
                .buttonStyle(FlatButtonStyle(inverted: true, height: 56))
                .frame(width: 92)
                .disabled(!canSend)
                .accessibilityIdentifier("converse.send")
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Theme.surface)
        .overlay(alignment: .top) { Rectangle().fill(typing ? Theme.ink : Theme.edge).frame(height: 1) }
    }
}

/// *(w22 C2)* The conversation's lines, oldest first, inside the guest screen's scroll: the guest's turns smaller, the
/// agent's answers in large type, notices in mono, then "thinking" while a turn waits. Its own view so a hostless probe
/// can read it hosted alone (a SwiftUI scroll view vends no children there, as for `ScheduleListBody`).
struct ConverseLines: View {
    let converse: Converse

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            ForEach(converse.lines) { line in
                row(line).id(line.id)
            }
            if converse.thinking {
                Caption("\(converse.agent.displayName) is thinking…", size: 12, color: Theme.accent)
                    .id("thinking")
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 18)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func row(_ line: Converse.Line) -> some View {
        switch line.who {
        case .guest:
            guestRow(line, refused: converse.notSent.contains(line.id))
        case .agent:
            VStack(alignment: .leading, spacing: 8) {
                Caption("\(converse.agent.displayName) · \(Clock.hm(line.at))", size: 10.5, color: Theme.accent)
                Text(RichText.plain(line.text))
                    .font(Theme.sans(ConverseView.answerSize, .medium))
                    .foregroundStyle(Theme.ink)
                    .lineSpacing(4)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier(line.id == converse.answer?.id ? "converse.answer" : "converse.earlier")
        case .notice:
            Text(RichText.plain(line.text))
                .font(Theme.mono(13, .medium))
                .foregroundStyle(Theme.text2)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("converse.notice.line")
        }
    }

    /// The guest's turn: smaller than the answers, with its time, and NOT SENT when the server refused it.
    private func guestRow(_ line: Converse.Line, refused: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Caption(refused ? "You · \(Clock.hm(line.at)) · not sent" : "You · \(Clock.hm(line.at))",
                    size: 10.5, color: refused ? Theme.accent : Theme.text2)
            Text(line.text)
                .font(Theme.sans(ConverseView.guestSize))
                .foregroundStyle(Theme.text2)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("converse.guest")
    }
}
