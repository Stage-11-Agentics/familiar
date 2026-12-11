import SwiftUI

/// The technical view (Atin, Nov 30: "show me exactly what's going on, and if it's thinking about saying anything"),
/// opened from the Menu (w13), in its sheet under its bar (`MenuSheet`: `← MENU`, `TECH · $0.412` as `tech.spend`; the
/// sheet is `tech.view`): the link, the session's spend,
/// *(w14)* the room's energy and its switch, every listener request newest first with its outcome, calls, latency and
/// cost, and the last messages from the server.
struct TechView: View {
    let model: AppModel
    /// (w13) Between the sheet's bar and the energy line.
    static let energyRoom: CGFloat = 8

    var body: some View {
        VStack(spacing: 0) {
            // (w14) The room's energy: on 0.7 here only, the live screen unchanged. Outside the scroll, and after the
            // sheet's bar so its keys' touch area, which reaches up into the bar, is drawn above it.
            EnergyLine(model: model)
                .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
                // (w13) Room over the line, so its keys' 44 pt touch area stops 4 pt short of the bar's STOP.
                .padding(.top, Self.energyRoom)
            EnergySetting(model: model)
                .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Zone(letter: "A", title: "Listener · newest first")
                    requests
                    Zone(letter: "B", title: "Link")
                    link
                    Zone(letter: "C", title: "From the server · newest first")
                    events
                }
                .padding(.horizontal, 12)
                .padding(.bottom, 16)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
    }

    // MARK: A: the listener's requests

    @ViewBuilder
    private var requests: some View {
        if model.requests.isEmpty {
            Text("No listener reports in this session yet. A server from before wave 5 never sends them.")
                .font(Theme.sans(14))
                .foregroundStyle(Theme.text2)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("tech.none")
        } else {
            VStack(spacing: 0) {
                ForEach(model.requests) { (request: ListenerRequest) in
                    RequestRow(request: request)
                }
            }
        }
    }

    // MARK: B: the link and the session

    private var link: some View {
        VStack(spacing: 0) {
            row("Link") {
                HStack(spacing: 0) {
                    Text(model.link.rawValue.uppercased())
                        .foregroundStyle(model.link == .live ? Theme.text : Theme.accent)
                        .accessibilityIdentifier("tech.connection")
                        .accessibilityValue(model.link.rawValue)
                    // (w16) As the state line: how far the server is behind, while it says so.
                    if let behind = StateBand.behindShown(model) {
                        Text(" · " + StateBand.behindWord(behind)).foregroundStyle(Theme.accent)
                            .accessibilityIdentifier("tech.behind")
                    }
                }
            }
            row("Server") { Text(model.serverName) }
            row("Session") { Text(model.sessionID ?? "—") }
            row("Agent · mode · realm") {
                Text("\(model.agent.displayName) · \(model.mode.rawValue) · \(model.realm.rawValue)".uppercased())
            }
            row("Input") { Text(model.inputName.uppercased()) }
            words
            // (w13) What the Menu sets that the rows above do not show.
            row("Cards") { Text(model.settings.cards.rawValue.uppercased()).accessibilityIdentifier("tech.cards") }
            row("Screen") {
                Text(model.settings.screen == .on ? "STAYS ON" : "AUTO-LOCK").accessibilityIdentifier("tech.screen")
            }
            row("Record") { Text(model.onRecord ? "ON" : "OFF").foregroundStyle(model.onRecord ? Theme.text : Theme.accent) }
            row("Heard") {
                Text("\(model.lines.count) LINES · \(model.cardCount) CARDS · \(model.proposals.count) ASKS")
            }
        }
    }

    /// The phone's own words: how they stand and why, in two lines of fixed height. `tech.words`: value the state
    /// (`starting` `preparing` `listening` `paused` `unavailable` `off`), label the reason.
    private var words: some View {
        let status = model.wordsStatus
        return HStack(alignment: .firstTextBaseline) {
            Caption("Words on phone")
            Spacer(minLength: 12)
            Text("\(status.value.uppercased()) · \(status.reason.uppercased())")
                .font(Theme.mono(11, .semibold))
                .foregroundStyle(status.value == "unavailable" ? Theme.accent : Theme.text)
                .lineLimit(2)
                .truncationMode(.tail)
                .multilineTextAlignment(.trailing)
                .accessibilityLabel(status.reason)
                .accessibilityValue(status.value)
                .accessibilityIdentifier("tech.words")
        }
        .frame(height: 40)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    private func row<Value: View>(_ label: String, @ViewBuilder value: () -> Value) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Caption(label)
            Spacer(minLength: 12)
            value()
                .font(Theme.mono(11, .semibold))
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .frame(height: 28)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    // MARK: C: the last raw messages

    private var events: some View {
        VStack(alignment: .leading, spacing: 0) {
            if model.rawEvents.isEmpty {
                Caption("Nothing yet", size: 11, color: Theme.dim)
            }
            ForEach(model.rawEvents) { (event: RawEvent) in
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 8) {
                        Text(Clock.hms(event.at)).foregroundStyle(Theme.text2)
                        Text(event.type.uppercased() + (event.count > 1 ? " ×\(event.count)" : ""))
                            .fontWeight(.semibold)
                    }
                    .font(Theme.mono(11))
                    Text(event.text)
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.text2)
                        .lineLimit(3)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 6)
                .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("\(event.type) \(event.text)")
                .accessibilityIdentifier("tech.event")
            }
        }
    }
}

/// One listener request: its id, when it started, what came of it, and each model call with its latency and cost.
struct RequestRow: View {
    let request: ListenerRequest

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 10) {
                Text(request.id).font(Theme.mono(12, .bold)).frame(width: 44, alignment: .leading)
                Text(request.startedAt.map(Clock.hms) ?? "—").font(Theme.mono(11)).foregroundStyle(Theme.text2)
                Spacer(minLength: 8)
                outcome
            }
            if !request.trigger.isEmpty || request.duration != nil {
                HStack {
                    Text(request.trigger.isEmpty ? "" : "TRIGGER \(request.trigger.uppercased())")
                        .lineLimit(1)
                        .truncationMode(.tail)
                    Spacer(minLength: 8)
                    if let duration = request.duration {
                        Text(String(format: "%.2f S", duration))
                    }
                }
                .font(Theme.mono(10))
                .foregroundStyle(Theme.text2)
            }
            ForEach(Array(request.calls.enumerated()), id: \.offset) { (_: Int, call: ListenerCall) in
                HStack(spacing: 8) {
                    Text(call.model).lineLimit(1).truncationMode(.middle)
                    Spacer(minLength: 8)
                    Text(String(format: "%.2f S", call.latency)).frame(width: 60, alignment: .trailing)
                    Text(String(format: "$%.4f", call.usd)).frame(width: 70, alignment: .trailing)
                }
                .font(Theme.mono(11))
                ForEach(Array(call.tools.enumerated()), id: \.offset) { (_: Int, use: String) in
                    Text("↳ \(use.uppercased())")
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.text2)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
            }
        }
        .padding(.vertical, 8)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(request.summary)
        .accessibilityValue(request.outcome ?? "thinking")
        .accessibilityIdentifier("tech.request.\(request.id)")
    }

    @ViewBuilder
    private var outcome: some View {
        if request.thinking {
            Ticking { now in
                let since = request.startedAt.map { now.timeIntervalSince($0) } ?? 0
                // Past the limit the live screen gives up on it too: its `done` never came.
                if request.inFlight(at: now) {
                    Text("THINKING \(Int(max(0, since))) S")
                        .font(Theme.mono(11, .bold))
                        .foregroundStyle(Theme.accent)
                } else {
                    Text("NO REPORT")
                        .font(Theme.mono(11, .bold))
                        .foregroundStyle(Theme.text2)
                }
            }
        } else {
            Text(words)
                .font(Theme.mono(11, .bold))
                .foregroundStyle(request.outcome == "error" ? Theme.accent
                                 : request.outcome == "pass" ? Theme.text2 : Theme.text)
                .lineLimit(1)
                .truncationMode(.tail)
        }
    }

    private var words: String {
        var out = (request.outcome ?? "").uppercased()
        if let reason = request.reason { out += " · \(reason.uppercased())" }
        if let made = request.made { out += " \(made)" }
        return out
    }
}
