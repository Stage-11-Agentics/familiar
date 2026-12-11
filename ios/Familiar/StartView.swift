import SwiftUI

/// "01 / New session": the agent, what it knows of you, the live input, and one large Start. There is no realm or mode
/// choice (Atin, Nov 30): a session is personal and casual unless FAMILIAR_REALM or FAMILIAR_MODE says otherwise at
/// launch, which keeps the company consent flow reachable for the checks.
struct StartView: View {
    @Bindable var model: AppModel
    /// (w13) The Menu's settings and its last line, in the Menu's sheet over the whole screen (spec 731fcb0).
    @State private var menu: Bool

    /// `menu`: the Menu's sheet open from the first frame (the probes' screens).
    init(model: AppModel, menu: Bool = false) {
        self.model = model
        _menu = State(initialValue: menu)
    }

    private var day: String {
        Date().formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day()).uppercased()
    }

    /// What the start screen says of ended sessions still sending their end (nothing when there are none).
    private var finishingLine: String {
        switch model.finishing.count {
        case 0: " "
        case 1: "Sending the last session's end"
        case let n: "Sending the end of \(n) sessions"
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 10) {
                            MenuKey(model: model, open: menu) { menu.toggle() }
                            Caption("01 / New session · \(day)")
                        }
                        .frame(height: 28)
                        Text("Start a session")
                            .font(Theme.sans(28, .semibold))
                            .foregroundStyle(Theme.text)
                        Text(lede)
                            .font(Theme.sans(15))
                            .foregroundStyle(Theme.text2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.bottom, 14)
                    .overlay(alignment: .bottom) { Rectangle().fill(Theme.ink).frame(height: 1) }

                    Zone(letter: "A", title: "Agent")
                    Segment(options: [(Agent.gregorovich, "GregorOvich", "agent.gregorovich"),
                                      (Agent.phosphor, "Phosphor", "agent.phosphor")],
                            selected: model.agent) { model.setAgent($0) }

                    Zone(letter: "B", title: "What it knows of you")
                    // A fact, not a control: plain text with no fill or edge, so it never looks tappable.
                    Text("Knows you")
                        .font(Theme.sans(19, .medium))
                        .foregroundStyle(Theme.text)
                        .accessibilityIdentifier("canon.knows")
                    Text("The whole canon: cards can draw on your life. Only for when you alone read the screen.")
                        .font(Theme.sans(14))
                        .foregroundStyle(Theme.text2)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.top, 4)

                    Zone(letter: "C", title: "Live input")
                    HStack {
                        Text(model.inputName.uppercased())
                            .font(Theme.mono(13, .semibold))
                        Spacer()
                        Square(fill: .on)
                        Caption("Ready", size: 11, color: Theme.text)
                    }
                    .frame(minHeight: 54)
                    .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
                    .accessibilityElement(children: .combine)

                    // (w10) An ended session still sending its end, in a line of its own that is always there.
                    Text(finishingLine.uppercased())
                        .font(Theme.mono(11))
                        .tracking(0.66)
                        .foregroundStyle(Theme.text2)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity, minHeight: 28, maxHeight: 28, alignment: .leading)
                        .accessibilityElement()
                        .accessibilityLabel(model.finishing.isEmpty ? "No ended session waiting" : finishingLine)
                        .accessibilityValue("\(model.finishing.count)")
                        .accessibilityIdentifier("session.finishing")

                    // (w12) A recorder this screen does not show, still taking audio: said plainly, with its End. The
                    // band's place is kept when there is none, so nothing moves when one is found.
                    UnseenStrip(model: model)
                }
                .padding(.horizontal, 18)
                .padding(.top, 18)
                .padding(.bottom, 8)
            }

            // (w12) Held for a second after a session leaves the screen (`AppModel.startGuard`): dimmed, and a tap then
            // does nothing. `session.start`'s value: `armed` or `waiting`, and how many taps the guard ignored.
            Button { model.tapStart() } label: {
                Text(model.realm == .company ? "Start · consent next" : "Start listening")
                    .font(Theme.mono(18, .bold))
                    .tracking(18 * 0.08)
                    .textCase(.uppercase)
                    .frame(maxWidth: .infinity, minHeight: 76, maxHeight: 76)
                    .foregroundStyle(Theme.invFg)
                    .background(Theme.invBg)
                    .opacity(model.startArmed ? 1 : 0.45)
            }
            .buttonStyle(PressDim())
            .accessibilityIdentifier("session.start")
            .accessibilityValue("\(model.startArmed ? "armed" : "waiting"), \(model.startIgnored) ignored")
            .padding(.horizontal, 18)
            .padding(.vertical, 14)
            .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
        }
        // (w13) The same sheet as the live screen's, START under it too: no recording key, links or End here.
        // *(w16)* The Schedule needs no session: it opens from this Menu into the same sheet, and `← MENU` comes back
        // to it (the Menu stays open under it).
        .overlay {
            // Its ✕ CLOSE and drag start the menu key's guard inside `MenuSheet`, as on the live screen.
            // (w21) People too, as the Schedule. (w22 D3) And FEEDBACK. (w22 CH) And the free chat.
            let view: AppModel.Drawer? = [.schedule, .people, .feedback, .chat].first { $0 == model.drawer }
            MenuSheet(model: model, open: view ?? (menu ? .menu : nil), start: true,
                      close: {
                          // A drag up on the Schedule closes the sheet whole, as on the live screen: with the
                          // Schedule left open the sheet stayed where the finger let it go.
                          menu = false
                          if view != nil { model.drawer = nil }
                      }, rest: .constant(false))
        }
    }
}

extension StartView {
    /// It ends "it asks before it says anything aloud" or, with Spoken lines NEVER, "it says nothing aloud on its own"
    /// (F63, spec row 107: a card's SAY OUT LOUD still says it on his press).
    var lede: String {
        let tail = model.settings.spoken == .never
            ? "it says nothing aloud on its own." : "it asks before it says anything aloud."
        return "It listens to the room and shows what it hears. A card appears when the agent has something; " + tail
    }
}

/// A press dims the label and moves nothing (Datasheet Mono, press in three beats).
struct PressDim: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.opacity(configuration.isPressed ? 0.55 : 1)
    }
}

/// *(w17)* While a start is refused because another phone records (`phone_busy`): the server's words ("Your Pixel is
/// recording. End it there first."), white, pinned at the live screen's foot as `UnseenStrip` is, so they show whatever
/// card is in view, until a start is answered. `session.phone_busy`: label the words.
struct PhoneBusyStrip: View {
    let words: String

    var body: some View {
        HStack(spacing: 10) {
            Rectangle().fill(Theme.invFg).frame(width: 10, height: 10)
            Text(words.uppercased())
                .font(Theme.mono(13, .bold))
                .tracking(0.78)
                .lineLimit(2)
                .minimumScaleFactor(0.7)
                .foregroundStyle(Theme.invFg)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityElement()
                .accessibilityLabel(words)
                .accessibilityIdentifier("session.phone_busy")
        }
        .padding(.horizontal, 12)
        .frame(maxWidth: .infinity, minHeight: UnseenStrip.height, maxHeight: UnseenStrip.height)
        .background(Theme.invBg)
    }
}

/// *(w12)* "A SESSION IS STILL RECORDING" and an End, while a recorder this screen does not show takes audio
/// (`AppModel.unseenRecorders`); an empty band of the same height otherwise. `session.unseen`: value the count;
/// `session.unseen.end` ends them all.
struct UnseenStrip: View {
    let model: AppModel
    /// *(w13)* On the live screen (0.8): white, pinned at the stage's foot over the feed, naming the others as others;
    /// its END ends them only, never the session on screen (W12 Settings' spec 94c09bd).
    var live = false

    static let height: CGFloat = 56

    var body: some View {
        let count = model.unseenRecorders
        HStack(spacing: 10) {
            if count > 0 {
                Rectangle().fill(Theme.invFg).frame(width: 10, height: 10)
                Text(live ? (count == 1 ? "ANOTHER SESSION IS RECORDING" : "\(count) OTHER SESSIONS ARE RECORDING")
                     : count == 1 ? "A SESSION IS STILL RECORDING" : "\(count) SESSIONS ARE STILL RECORDING")
                    .font(Theme.mono(13, .bold))
                    .tracking(0.78)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .foregroundStyle(Theme.invFg)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityElement()
                    .accessibilityLabel(live ? (count == 1 ? "Another session is recording"
                                                : "\(count) other sessions are recording")
                                        : count == 1 ? "A session is still recording" : "\(count) sessions are still recording")
                    .accessibilityValue("\(count)")
                    .accessibilityIdentifier("session.unseen")
                Button("End") { model.endUnseen() }
                    .buttonStyle(FlatButtonStyle(inverted: !live, height: 40))
                    .frame(width: 84)
                    .accessibilityIdentifier("session.unseen.end")
            } else {
                Color.clear
                    .accessibilityElement()
                    .accessibilityLabel("No other session recording")
                    .accessibilityValue("0")
                    .accessibilityIdentifier("session.unseen")
            }
        }
        .padding(.horizontal, count > 0 ? 12 : 0)
        .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height)
        .background(count > 0 ? (live ? Theme.invBg : Theme.accent) : Color.clear)
    }
}
