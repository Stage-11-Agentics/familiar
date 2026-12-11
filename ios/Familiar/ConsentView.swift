import SwiftUI

/// "02 / Consent": a company session records nothing until everyone present has agreed.
struct ConsentView: View {
    @Bindable var model: AppModel
    @State private var note = ""

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Caption("Company · Link")
                LinkValue(state: model.link)
                Spacer()
                Caption(model.inputName)
            }
            .padding(.horizontal, 14)
            .frame(height: 40)
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }

            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Caption("02 / Consent · Company")
                    HStack(spacing: 10) {
                        Square(fill: .empty, size: 14)
                        Text("NOTHING IS RECORDING").font(Theme.mono(15, .bold)).tracking(0.9)
                    }
                    .padding(.vertical, 18)
                    Text("Ask the room first.")
                        .font(Theme.sans(30, .semibold))
                        .padding(.bottom, 10)
                    Text("Say that \(model.agent.displayName) will listen and take notes for this meeting, kept in the company's store only, and that anyone can switch it off at any time. Tap when everyone present has agreed.")
                        .font(Theme.sans(16))
                        .padding(.bottom, 14)
                    TextField("", text: $note, prompt: Text("Who agreed (optional)").foregroundStyle(Theme.dim))
                        .font(Theme.sans(16))
                        .padding(.horizontal, 10)
                        .frame(height: 46)
                        .background(Theme.field)
                        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                    Caption("Waiting · no audio taken · no requests", size: 11)
                        .padding(.top, 12)
                }
                .padding(18)
            }

            VStack(spacing: 8) {
                Button { model.confirmConsent(note: note) } label: { Text("They agreed · start recording") }
                    .buttonStyle(FlatButtonStyle(inverted: true, height: 56))
                    .accessibilityIdentifier("consent.confirm")
                Button { model.endSession() } label: { Text("Cancel session") }
                    .buttonStyle(FlatButtonStyle())
                    .accessibilityIdentifier("session.end")
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 12)
            .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
        }
    }
}

/// The link's state in words, carrying `status.connection` (value `live`, `reconnecting` or `offline`).
struct LinkValue: View {
    let state: LinkState

    var body: some View {
        Text(words)
            .font(Theme.mono(11, .semibold))
            .tracking(0.66)
            .foregroundStyle(state == .live ? Theme.text : Theme.accent)
            .accessibilityIdentifier("status.connection")
            .accessibilityValue(state.rawValue)
    }

    private var words: String {
        switch state {
        case .live: "LIVE"
        case .reconnecting: "HOLDING ON PHONE"
        case .offline: "OFFLINE"
        }
    }
}
