import SwiftUI

/// *(w12)* "01 / Session left open": a session the app was closed in while it recorded, as the launch found it (the
/// Captain, Dec 3: "I hear nothing until he presses Start"). Nothing is heard and nothing is sent until one of two
/// keys: RESUME goes on with the same session, input and all; END keeps its End and finishes it in the background
/// with what the phone holds, the input never opened. Every row has a fixed height, so nothing moves.
struct LeftOpenView: View {
    @Bindable var model: AppModel

    private var day: String {
        Date().formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day()).uppercased()
    }

    var body: some View {
        let open = model.leftOpen
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Caption("01 / Session left open · \(day)")
                    HStack(spacing: 10) {
                        Square(fill: .empty, size: 14)
                        Text("NOTHING IS RECORDING").font(Theme.mono(15, .bold)).tracking(0.9)
                    }
                    .padding(.vertical, 18)
                    Text("A session is still open")
                        .font(Theme.sans(28, .semibold))
                        .padding(.bottom, 10)
                    Text("The app closed while it was recording. It hears nothing until you resume. End finishes the session with what this phone holds.")
                        .font(Theme.sans(15))
                        .foregroundStyle(Theme.text2)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, 14)

                    Zone(letter: "A", title: "The session")
                    row("Began", open?.began.map { AppModel.beganAt($0, now: Date()) } ?? "—",
                        value: open?.began.map { Clock.stamp($0) } ?? "", id: "leftopen.since")
                    row("On this phone", Clock.duration(open?.recorded ?? 0),
                        value: "\(Int(open?.recorded ?? 0))", id: "leftopen.recorded")
                    row("Not yet sent", Clock.duration(open?.unsent ?? 0),
                        value: "\(Int(open?.unsent ?? 0))", id: "leftopen.unsent")
                }
                .padding(.horizontal, 18)
                .padding(.top, 18)
                .padding(.bottom, 8)
            }

            HStack(spacing: 8) {
                key("Resume", inverted: true, id: "session.resume") { model.resumeLeftOpen() }
                key("End", inverted: false, id: "session.end") { model.endLeftOpen() }
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 14)
            .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
        }
    }

    private func row(_ label: String, _ text: String, value: String, id: String) -> some View {
        HStack {
            Caption(label)
            Spacer()
            Text(text.uppercased())
                .font(Theme.mono(15, .semibold))
                .tracking(0.9)
                .lineLimit(1)
                .accessibilityValue(value)
                .accessibilityIdentifier(id)
        }
        .frame(minHeight: 48, maxHeight: 48)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    private func key(_ title: String, inverted: Bool, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(Theme.mono(18, .bold))
                .tracking(18 * 0.08)
                .textCase(.uppercase)
                .frame(maxWidth: .infinity, minHeight: 76, maxHeight: 76)
                .foregroundStyle(inverted ? Theme.invFg : Theme.text)
                .background(inverted ? Theme.invBg : Theme.chip)
                .overlay(Rectangle().stroke(inverted ? Theme.invBg : Theme.edge, lineWidth: 1))
        }
        .buttonStyle(PressDim())
        .accessibilityIdentifier(id)
    }
}
