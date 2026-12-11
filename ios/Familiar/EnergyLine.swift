import SwiftUI

/// *(w14)* One reading of the room's energy (Atin's idea 17): a small model on the server reads the last minutes of
/// talk and gives a level from 1 to 10 and one word for its kind. It is never a card: it arrives quietly, with no
/// sound, haptic or motion.
struct EnergyReading: Equatable {
    let id: String
    let level: Int
    let word: String
    /// The model that read it, and what it said before his scale moved it (`raw_level`, `offset`).
    let by: String
    let rawLevel: Double?
    let offset: Double?
    let emittedAt: Date
    let spend: Double?

    /// From an `energy` message; nil when it has no id, no level from 1 to 10 or no word.
    init?(_ msg: [String: Any]) {
        guard let id = msg["id"] as? String, !id.isEmpty,
              let level = (msg["level"] as? NSNumber)?.intValue, (1...10).contains(level),
              let word = msg["word"] as? String, !word.isEmpty else { return nil }
        self.id = id
        self.level = level
        self.word = word
        by = msg["by"] as? String ?? ""
        rawLevel = (msg["raw_level"] as? NSNumber)?.doubleValue
        offset = (msg["offset"] as? NSNumber)?.doubleValue
        // Without a time of its own it counts from its arrival.
        emittedAt = (msg["emitted_at"] as? String).flatMap(Clock.parse) ?? Date()
        spend = (msg["spend_usd"] as? NSNumber)?.doubleValue
    }

    /// The line's words for it: `ENERGY 7 · LIVELY`.
    var shown: String { "ENERGY \(level) · \(word.uppercased())" }

    /// The line's words with no reading to show.
    static let none = "ENERGY · —"

    /// Who read it and how, for the technical view: `by claude-haiku-5-5 · raw 6 · offset +1.0 · $0.0012`.
    var detail: String {
        var parts = ["by " + (by.isEmpty ? "—" : by)]
        if let rawLevel {
            parts.append("raw " + (rawLevel == rawLevel.rounded() ? String(format: "%.0f", rawLevel)
                                                                  : String(format: "%.1f", rawLevel)))
        }
        if let offset { parts.append(String(format: "offset %+.1f", offset)) }
        if let spend { parts.append(String(format: "$%.4f", spend)) }
        return parts.joined(separator: " · ")
    }
}

/// *(w14)* Whether the server reads energy for the session (`status.energy`).
enum EnergyState: String, Sendable {
    case on, off, unavailable
}

/// *(w14)* His answer to a reading: the room had more or less energy than it said.
enum EnergyFeedback: String, CaseIterable, Sendable {
    case less, more

    var key: String { rawValue.uppercased() }

    var words: String { self == .more ? "More energy than it said" : "Less energy than it said" }
}

/// *(w14)* The energy line, built to the Settings Design seat's spec for 0.8 (a line between the hearing band and the
/// stage); on 0.7 it shows at the top of Tech, and the live screen does not change. One line of fixed height: at the
/// left the reading, in a fixed width, dim once it is older than ten minutes; at the right LESS and MORE. A tap on
/// either answers the reading: that key is filled and both are inert until the next reading. With no reading to show
/// (none yet, the server reading none for this session, or off the record) it reads `ENERGY · —` and both keys are
/// off. Nothing moves, sounds or buzzes, and every part keeps its size in every state.
///
/// `energy.reading`: label as shown, value the level (empty with none). `energy.less`, `energy.more`: value `on` for
/// the chosen one, else `off`; not enabled while inert.
struct EnergyLine: View {
    let model: AppModel

    static let height: CGFloat = 28
    /// Wide enough for the longest reading, `ENERGY 10 · ELECTRIC`, in 11 pt mono.
    static let readingWidth: CGFloat = 152
    static let keyWidth: CGFloat = 64
    /// How high a key's touch area reaches, upward only: the line stays 28 pt and nothing under it is covered. (w13) In
    /// Tech the line sits `TechView.energyRoom` under the Menu sheet's 56 pt bar, whose STOP (32 pt, centred) ends 12 pt
    /// above the bar's foot: the 16 pt above the line reach 8 pt into the bar, 4 pt short of STOP.
    static let reach: CGFloat = 44
    /// A reading older than this, by its `emitted_at`, is drawn dim.
    static let stale: TimeInterval = 600

    var body: some View {
        let reading = model.energyShown
        let answer = reading.flatMap { model.energyAnswers[$0.id] }
        HStack(spacing: 0) {
            // Each second (once per redraw when still): the reading dims at ten minutes with nothing tapped.
            Ticking { now in readingText(reading, at: now) }
            Spacer(minLength: 8)
            HStack(spacing: 8) {
                ForEach(EnergyFeedback.allCases, id: \.self) { (item: EnergyFeedback) in
                    key(item, chosen: answer == item.rawValue, open: reading != nil && answer == nil)
                }
            }
        }
        .padding(.horizontal, 12)
        .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height)
    }

    private func readingText(_ reading: EnergyReading?, at now: Date) -> some View {
        let shown = reading?.shown ?? EnergyReading.none
        let old = reading.map { now.timeIntervalSince($0.emittedAt) > Self.stale } ?? false
        return Text(shown)
            .font(Theme.mono(11, .semibold))
            .monospacedDigit()
            .lineLimit(1)
            .foregroundStyle(old ? Theme.dim : Theme.text2)
            .frame(width: Self.readingWidth, alignment: .leading)
            .accessibilityLabel(shown)
            .accessibilityValue(reading.map { String($0.level) } ?? "")
            .accessibilityIdentifier("energy.reading")
    }

    /// LESS or MORE: filled once chosen; dimmed while it takes no tap and was not chosen.
    private func key(_ item: EnergyFeedback, chosen: Bool, open: Bool) -> some View {
        Button { model.answerEnergy(item) } label: {
            Text(item.key)
                .font(Theme.mono(11, .semibold))
                .tracking(0.66)
                .lineLimit(1)
                .frame(width: Self.keyWidth, height: Self.height)
                .foregroundStyle(chosen ? Theme.invFg : Theme.text)
                .background(chosen ? Theme.invBg : Theme.chip)
                .overlay(Rectangle().stroke(chosen ? Theme.invBg : Theme.edge, lineWidth: 1))
                .opacity(chosen || open ? 1 : 0.35)
                // The face at the bottom of a taller touch area, which the frame below lets reach above the line.
                .frame(width: Self.keyWidth, height: Self.reach, alignment: .bottom)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .frame(width: Self.keyWidth, height: Self.height, alignment: .bottom)
        .disabled(!open)
        .accessibilityLabel(item.words)
        .accessibilityValue(chosen ? "on" : "off")
        .accessibilityIdentifier("energy.\(item.rawValue)")
    }
}

/// *(w14)* On 0.7 only, under the energy line in Tech: the switch for the readings, ON and OFF with the chosen one
/// filled (kept on the phone for every later session, and sent to the one on screen), and a quiet line on who read the
/// newest reading and how. `setting.energy.on`, `setting.energy.off`: value `on` for the chosen one, else `off`.
/// `tech.energy`: label the line, value whether the server reads energy for the session (`on`, `off`,
/// `unavailable`).
struct EnergySetting: View {
    let model: AppModel

    static let cellWidth: CGFloat = 56
    static let rowHeight: CGFloat = 36

    var body: some View {
        let detail = model.energyDetail
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 0) {
                Caption("Energy")
                Spacer(minLength: 12)
                cell(on: true)
                cell(on: false)
            }
            .frame(height: Self.rowHeight)
            Text(detail)
                .font(Theme.mono(10))
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .truncationMode(.middle)
                .frame(maxWidth: .infinity, minHeight: 16, maxHeight: 16, alignment: .leading)
                .accessibilityLabel(detail)
                .accessibilityValue(model.energyState.rawValue)
                .accessibilityIdentifier("tech.energy")
        }
        .padding(.horizontal, 12)
        .padding(.bottom, 6)
    }

    private func cell(on: Bool) -> some View {
        let chosen = model.energyWanted == on
        return Button { model.setEnergy(on) } label: {
            Text(on ? "ON" : "OFF")
                .font(Theme.mono(11, .semibold))
                .tracking(0.66)
                .frame(width: Self.cellWidth, height: EnergyLine.height)
                .foregroundStyle(chosen ? Theme.invFg : Theme.text)
                .background(chosen ? Theme.invBg : Color.clear)
                .overlay(Rectangle().stroke(chosen ? Theme.invBg : Theme.edge, lineWidth: 1))
                // The whole row's height takes the tap.
                .frame(width: Self.cellWidth, height: Self.rowHeight)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel(on ? "Energy readings on" : "Energy readings off")
        .accessibilityValue(chosen ? "on" : "off")
        .accessibilityAddTraits(chosen ? .isSelected : [])
        .accessibilityIdentifier(on ? "setting.energy.on" : "setting.energy.off")
    }
}
