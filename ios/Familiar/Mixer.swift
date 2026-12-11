import SwiftUI

// *(w20)* The Mixer (Atin, Fri Dec 4, 9:16 AM: "during a boring part of the talk, I wanted to dial up the amount of
// conversation that I had from the agents. And during a conversation, I want to dial it down"; 1:01 PM, of the three
// directions in the levers prototype: "Mixer, definitely mixer"). One screen from the Menu: a lever set for talk mode
// and one for conversation (casual mode), four presets, seven levers, and what the mode costs an hour. The live mode's
// set is the session's: the phone sends it whole as `prefs` and `decide` when the mode changes and on every change to
// it (PROTOCOL.md, `prefs` *(w20)*; "The iPhone app", the Mixer). The cost model is `MixerRates` below, as the levers
// prototype's `rates()` had it.

/// *(w20)* One mode's levers, kept on the phone (`Settings.conversation`, `Settings.talk`).
struct Levers: Codable, Equatable, Sendable {
    /// The gate of Jev, an optional external model not included in this release: `decide` `both` on, `model` off.
    /// Without it the server decides alone and the gate does nothing.
    enum Gate: String, CaseIterable, Codable, Sendable { case on, off }
    /// The model that writes at the gate, spoken lines and typed answers (`prefs` `writer`).
    enum Writer: String, CaseIterable, Codable, Sendable { case opus, haiku }
    /// What talk mode's guidance asks for, in percent (`prefs` `angle`): three parts that make 100.
    struct Angle: Codable, Equatable, Sendable {
        var facts: Int
        var insight: Int
        var disagree: Int

        var parts: [Int] { [facts, insight, disagree] }
        var valid: Bool { parts.allSatisfy { (0...100).contains($0) } && parts.reduce(0, +) == 100 }
        /// What the bar shows before he sets one: the server's guidance as train 54 wrote it (insight and
        /// counterpoints over background facts), roughly.
        static let shown = Angle(facts: 20, insight: 50, disagree: 30)
    }

    /// Card spacing's three gaps, in seconds, and the one How many gives each (as the server has it without one).
    static let spacings = [240, 90, 40]
    static func follows(_ cards: Settings.Volume) -> Int {
        switch cards {
        case .fewer: 240
        case .normal: 90
        case .more: 40
        }
    }

    var cards: Settings.Volume
    var deep: Settings.Deep
    /// Nil until he sets it (the lever or a preset): the server's own (FAMILIAR_DECIDE_BY) stays in force.
    var gate: Gate?
    /// The least time between two room cards; nil follows How many (`follows`), as the server does without one.
    var spacing: Int?
    /// Nil until he sets it: the server's own (FAMILIAR_COMPOSE_MODEL) stays in force.
    var writer: Writer?
    /// Nil until he moves it: the server's talk guidance as it is.
    var angle: Angle?
    var spoken: Settings.Spoken

    init(cards: Settings.Volume, deep: Settings.Deep, gate: Gate? = nil, spacing: Int? = nil, writer: Writer? = nil,
         angle: Angle? = nil, spoken: Settings.Spoken) {
        self.cards = cards
        self.deep = deep
        self.gate = gate
        self.spacing = spacing
        self.writer = writer
        self.angle = angle
        self.spoken = spoken
    }

    /// Card spacing in force: his, or How many's.
    var gap: Int { spacing.flatMap { Self.spacings.contains($0) ? $0 : nil } ?? Self.follows(cards) }

    /// The gate and the writer as the Mixer shows them: his, else the deploy's own (on, Opus).
    var gateShown: Gate { gate ?? .on }
    var writerShown: Writer { writer ?? .opus }

    /// The `prefs` this set sends (the message whole, its keys sorted so the same set is the same text), and the
    /// `decide` `by` its gate asks for. `angle` only once he has set one; `writer` only when `writing` (`Settings.sent`
    /// says when); `spacing` always as in force.
    func prefs(writing: Bool) -> String {
        var message: [String: Any] = ["type": "prefs", "cards": cards.rawValue, "deep": deep.rawValue, "spacing": gap,
                                      "spoken": spoken.rawValue]
        if writing { message["writer"] = writerShown.rawValue }
        if let angle, angle.valid {
            message["angle"] = ["facts": angle.facts, "insight": angle.insight, "disagree": angle.disagree]
        }
        guard let data = try? JSONSerialization.data(withJSONObject: message, options: [.sortedKeys]) else { return "{}" }
        return String(decoding: data, as: UTF8.self)
    }

    var decide: String { gateShown == .on ? "both" : "model" }

    // A kept set reads every key on its own: one missing or unknown is its default, the rest as kept.
    private enum Key: String, CodingKey { case cards, deep, gate, spacing, writer, angle, spoken }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: Key.self)
        cards = (try? c.decode(Settings.Volume.self, forKey: .cards)) ?? .normal
        deep = (try? c.decode(Settings.Deep.self, forKey: .deep)) ?? .normal
        gate = try? c.decode(Gate.self, forKey: .gate)
        spacing = (try? c.decode(Int.self, forKey: .spacing)).flatMap { Self.spacings.contains($0) ? $0 : nil }
        writer = try? c.decode(Writer.self, forKey: .writer)
        angle = (try? c.decode(Angle.self, forKey: .angle)).flatMap { $0.valid ? $0 : nil }
        spoken = (try? c.decode(Settings.Spoken.self, forKey: .spoken)) ?? .ask
    }

    func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: Key.self)
        try c.encode(cards, forKey: .cards)
        try c.encode(deep, forKey: .deep)
        try c.encodeIfPresent(gate, forKey: .gate)
        try c.encodeIfPresent(spacing, forKey: .spacing)
        try c.encodeIfPresent(writer, forKey: .writer)
        try c.encodeIfPresent(angle, forKey: .angle)
        try c.encode(spoken, forKey: .spoken)
    }
}

/// *(w20)* The Mixer's presets, the prototype's `LEVELS`: each sets How many, Deeper cards and the gate together, and
/// Card spacing back to following How many (each preset's gap is the one its How many gives).
enum MixerLevel: String, CaseIterable, Sendable {
    case hush, quiet, normal, more

    var cards: Settings.Volume {
        switch self {
        case .hush, .quiet: .fewer
        case .normal: .normal
        case .more: .more
        }
    }

    var deep: Settings.Deep {
        switch self {
        case .hush, .quiet: .off
        case .normal: .normal
        case .more: .more
        }
    }

    var gate: Levers.Gate { self == .hush ? .off : .on }

    func applied(to set: Levers) -> Levers {
        var set = set
        set.cards = cards
        set.deep = deep
        set.gate = gate
        set.spacing = nil
        return set
    }

    /// The preset a set is at (its How many, Deeper cards, gate and gap all the preset's), else nil: CUSTOM.
    static func of(_ set: Levers) -> MixerLevel? {
        allCases.first { $0.cards == set.cards && $0.deep == set.deep && $0.gate == set.gateShown
            && Levers.follows($0.cards) == set.gap }
    }

    static func name(_ set: Levers) -> String { of(set)?.rawValue.uppercased() ?? "CUSTOM" }
}

/// *(w20)* What a set costs an hour and how many cards it makes, by the levers prototype's cost model (measured on one
/// five-hour session; the deeper look and the digest estimated), as the prototype's `rates()`. A guess to steer by,
/// not a bill: the session's own spend comes from the server.
struct MixerRates: Equatable {
    var jev: Double
    var haiku: Double
    var writer: Double
    var composer: Double
    var deep: Double
    var always: Double
    var total: Double
    /// Card spacing's ceiling: at most this many room cards an hour.
    var cap: Double
    var cardsPerHour: Double

    init(_ set: Levers, mode: Mode) {
        let gap = set.gap
        let gate = set.gateShown == .on, opus = set.writerShown == .opus
        let speaks = mode != .talk && set.spoken == .ask
        let looksUSD: [Settings.Volume: Double] = [.fewer: 0.10, .normal: 0.10, .more: 0.15]
        let writerCalls: [Int: Double] = [240: 6, 90: 8, 40: 8.5]
        let writerOpus: [Int: Double] = [240: 1.35, 90: 1.79, 40: 1.90]
        let writerHaiku: [Int: Double] = [240: 0.04, 90: 0.05, 40: 0.05]
        let gateQuick: [Int: Double] = [240: 0.03, 90: 0.05, 40: 0.05]
        let says: [Int: Double] = [240: 0.6, 90: 0.8, 40: 1.0]
        let composerOpus: [Int: Double] = [240: 0.15, 90: 0.20, 40: 0.25]
        let composerHaiku: [Int: Double] = [240: 0.01, 90: 0.01, 40: 0.01]
        let deepLooks: [Settings.Deep: Double] = [.off: 0, .fewer: 7.5, .normal: 15, .more: 30]
        let deepUSD: [Settings.Deep: Double] = [.off: 0, .fewer: 0.25, .normal: 0.50, .more: 1.00]
        let quickCards: [Settings.Volume: Double] = [.fewer: 3, .normal: 5, .more: 8]

        jev = 0                         // Jev is an external model whose client is not included in this release
        let calls = gate ? writerCalls[gap] ?? 0 : 0
        haiku = (looksUSD[set.cards] ?? 0) + (gate ? gateQuick[gap] ?? 0 : 0)
        writer = gate ? (opus ? writerOpus[gap] : writerHaiku[gap]) ?? 0 : 0
        let said = speaks ? says[gap] ?? 0 : 0
        composer = speaks ? (opus ? composerOpus[gap] : composerHaiku[gap]) ?? 0 : 0
        deep = deepUSD[set.deep] ?? 0
        always = 0.21
        total = jev + haiku + writer + composer + deep + always
        cap = 3600 / Double(gap)
        let looks = deepLooks[set.deep] ?? 0
        cardsPerHour = min(cap, (quickCards[set.cards] ?? 0) + calls * 0.3 + looks * 0.15 + said)
    }

    static func usd(_ value: Double) -> String { String(format: "$%.2f", (value * 100).rounded() / 100) }
    static func perHour(_ value: Double) -> String { usd(value) + "/H" }
}

extension Mode {
    /// *(w20)* The Mixer's name for the mode.
    var mixerName: String { self == .talk ? "TALK" : "CONVERSATION" }
}

/// *(w20)* The Mixer, in the Menu's place (its link row `mixer.open`, `← MENU` back; `mixer.view`, bar `MIXER ·
/// $2.95/H`). At the top the two modes' cells (`mixer.mode.casual`, `mixer.mode.talk`): the live one marked `● LIVE`,
/// the one being edited filled; a tap on the other edits that mode's set ahead of time and sends nothing until that mode
/// goes live. Then the presets (`mixer.level.<name>`), the levers (`mixer.<lever>.<value>`; Angle in talks is
/// `mixer.angle`, talk only), and the foot: the mode's estimated cost an hour (`mixer.cost`), against NORMAL
/// (`mixer.delta`), cards an hour (`mixer.rate`), and the session's spend from the server with its time
/// (`mixer.session`, `mixer.actual`). Every number is in a fixed width of a monospaced face: nothing moves when a value
/// changes.
struct MixerView: View {
    let model: AppModel

    /// (Dec 6) The Menu's row: what the live set costs an hour alone, `$2.95/H`.
    static func cost(_ model: AppModel) -> String {
        MixerRates.perHour(MixerRates(model.liveLevers, mode: model.leverMode).total)
    }

    /// The sheet's bar: what the set shown costs an hour, `MIXER · $2.95/H`.
    static func barLabel(_ model: AppModel) -> String {
        "Mixer · " + MixerRates.perHour(MixerRates(model.settings.levers(model.mixerMode), mode: model.mixerMode).total)
    }

    var body: some View {
        let mode = model.mixerMode
        let set = model.settings.levers(mode)
        let rates = MixerRates(set, mode: mode)
        VStack(spacing: 0) {
            modeCells
                .padding(.top, 8)
            editLine(mode)
            presets(set, mode: mode)
                .padding(.bottom, 8)
            // On Hoplite 17 every lever is in view at once; on a shorter screen they scroll above the foot.
            ViewThatFits(in: .vertical) {
                levers(set, mode: mode, rates: rates)
                ScrollView { levers(set, mode: mode, rates: rates) }
                    .scrollBounceBehavior(.basedOnSize)
            }
            .frame(maxHeight: .infinity, alignment: .top)
            MixerFoot(model: model, set: set, mode: mode, rates: rates)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func levers(_ set: Levers, mode: Mode, rates: MixerRates) -> some View {
        VStack(spacing: 0) {
            faderRow("Quick cards", sub: "Haiku · how many", cost: MixerRates.perHour(rates.haiku), id: "cards",
                     stops: Settings.Volume.allCases.map { ($0.rawValue.capitalized, $0) }, chosen: set.cards) { v in
                model.editLevers(mode) { $0.cards = v; $0.spacing = nil }
            }
            faderRow("Deeper cards", sub: "Opus high · 15 min", cost: MixerRates.perHour(rates.deep), id: "deep",
                     stops: Settings.Deep.allCases.map { ($0.rawValue.capitalized, $0) }, chosen: set.deep) { v in
                model.editLevers(mode) { $0.deep = v }
            }
            angleRow(set, mode: mode)
            faderRow("Card spacing", sub: spacingSub(set), cost: "≤\(Int(rates.cap.rounded()))/H", id: "spacing",
                     stops: Levers.spacings.map { ("\($0) s", $0) }, chosen: set.gap, dashed: true,
                     costDim: true) { v in model.editLevers(mode) { $0.spacing = v } }
            gateRow(set, mode: mode, rates: rates)
            // (D2) Only where the server may speak: its `status.speaker` false (Dec 5, the phone never speaks) leaves
            // no lever for it. A server that does not say keeps it.
            if model.speakerOnServer != false {
                spokenRow(set, mode: mode, rates: rates)
            }
            HStack(spacing: 8) {
                Text("Always on: digest, MORE, energy meter")
                    .font(Theme.sans(13, .medium))
                    .foregroundStyle(Theme.text2)
                    .lineLimit(1)
                    .minimumScaleFactor(0.85)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Text(MixerRates.perHour(rates.always))
                    .font(Theme.mono(13, .semibold))
                    .foregroundStyle(Theme.text2)
                    .frame(width: 84, alignment: .trailing)
            }
            .frame(height: 28)
            .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        }
        .padding(.horizontal, 12)
    }

    // MARK: the modes

    private var modeCells: some View {
        HStack(spacing: 0) {
            modeCell(.casual)
            Rectangle().fill(Theme.edge).frame(width: 1)
            modeCell(.talk)
        }
        .frame(height: 54)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
        .padding(.horizontal, 12)
    }

    private func modeCell(_ mode: Mode) -> some View {
        let edited = model.mixerMode == mode, live = model.leverMode == mode
        let set = model.settings.levers(mode)
        let value = "\(MixerLevel.name(set)) · \(MixerRates.perHour(MixerRates(set, mode: mode).total))"
        return Button { model.editMixer(mode) } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 0) {
                    Text(mode.mixerName).font(Theme.mono(13, .bold)).tracking(0.78)
                        .foregroundStyle(edited ? Theme.invFg : Theme.ink)
                    Spacer(minLength: 4)
                    Text(live ? "● LIVE" : " ").font(Theme.mono(11, .bold)).tracking(0.6)
                        .foregroundStyle(Theme.accent)
                }
                Text(value).font(Theme.mono(12, .medium)).tracking(0.6).lineLimit(1)
                    .foregroundStyle(edited ? Theme.invFg : Theme.text2)
            }
            .padding(.horizontal, 10)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .background(edited ? Theme.invBg : Color.clear)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel("\(mode == .talk ? "Talk" : "Conversation")\(live ? ", live" : ""), \(value)")
        .accessibilityValue(edited ? "on" : "off")
        .accessibilityIdentifier("mixer.mode.\(mode.rawValue)")
    }

    private func editLine(_ mode: Mode) -> some View {
        let other = mode != model.leverMode
        let words = other
            ? "Editing \(mode.mixerName) · not live · \(mode == .talk ? "used at START TALK" : "used after END")"
            : "Editing \(mode.mixerName) · live now"
        return Text(words.uppercased())
            .font(Theme.mono(11, .semibold))
            .tracking(0.66)
            .foregroundStyle(other ? Theme.ink : Theme.text2)
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .frame(maxWidth: .infinity, minHeight: 24, maxHeight: 24, alignment: .leading)
            .padding(.horizontal, 12)
            .accessibilityIdentifier("mixer.editing")
    }

    // MARK: the presets

    private func presets(_ set: Levers, mode: Mode) -> some View {
        let at = MixerLevel.of(set)
        return HStack(spacing: 6) {
            ForEach(MixerLevel.allCases, id: \.self) { level in
                let on = level == at
                let cost = MixerRates.usd(MixerRates(level.applied(to: set), mode: mode).total)
                Button { model.editLevers(mode) { $0 = level.applied(to: $0) } } label: {
                    VStack(spacing: 5) {
                        Text(level.rawValue.uppercased()).font(Theme.mono(13, .bold)).tracking(0.65)
                        Text(cost).font(Theme.mono(12, .medium))
                            .foregroundStyle(on ? Theme.invFg : Theme.text2)
                    }
                    .foregroundStyle(on ? Theme.invFg : Theme.ink)
                    .frame(maxWidth: .infinity, minHeight: 52, maxHeight: 52)
                    .background(on ? Theme.invBg : Theme.chip)
                    .overlay(Rectangle().stroke(on ? Theme.invBg : Theme.edge, lineWidth: 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .accessibilityLabel("\(level.rawValue.capitalized), \(cost) an hour")
                .accessibilityValue(on ? "on" : "off")
                .accessibilityIdentifier("mixer.level.\(level.rawValue)")
            }
        }
        .padding(.horizontal, 12)
    }

    // MARK: the levers

    /// A lever's head: its name, what it is (or its state), and its dollars an hour in a fixed width.
    private func head(_ name: String, sub: String, cost: String, id: String, costDim: Bool = false) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(name).font(Theme.sans(17, .medium)).foregroundStyle(Theme.ink).lineLimit(1).fixedSize()
            Text(sub.uppercased())
                .font(Theme.mono(10, .semibold))
                .tracking(0.5)
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("mixer.\(id).sub")
            Text(cost)
                .font(Theme.mono(costDim ? 12 : 15, .bold))
                .foregroundStyle(costDim ? Theme.text2 : Theme.ink)
                .frame(width: 84, alignment: .trailing)
                .accessibilityIdentifier("mixer.\(id).cost")
        }
        .frame(height: 22)
    }

    private func faderRow<V: Hashable>(_ name: String, sub: String, cost: String, id: String, stops: [(String, V)],
                                       chosen: V, dashed: Bool = false, costDim: Bool = false,
                                       pick: @escaping (V) -> Void) -> some View {
        VStack(spacing: 2) {
            head(name, sub: sub, cost: cost, id: id, costDim: costDim)
            MixerFader(id: id, stops: stops, chosen: chosen, dashed: dashed, pick: pick)
        }
        .padding(.top, 5)
        .padding(.bottom, 3)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    private func spacingSub(_ set: Levers) -> String {
        if model.mixerOnServer == false { return "Needs server update" }
        return set.spacing == nil ? "Follows quick cards" : "At most one per gap"
    }

    private func angleRow(_ set: Levers, mode: Mode) -> some View {
        let talk = mode == .talk
        let sub = !talk ? "Talk mode only"
            : model.mixerOnServer == false ? "Needs server update"
            : set.angle == nil ? "As today · drag" : "What talks aim for"
        let shown = set.angle ?? .shown
        return VStack(alignment: .leading, spacing: 4) {
            head("Angle in talks", sub: sub, cost: MixerRates.usd(0), id: "angle")
            AngleBar(angle: shown, enabled: talk) { angle in model.editLevers(mode) { $0.angle = angle } }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Angle in talks")
                .accessibilityValue(set.angle.map { $0.parts.map(String.init).joined(separator: " ") } ?? "today")
                .accessibilityIdentifier("mixer.angle")
            HStack(spacing: 0) {
                legend("Facts", shown.facts, Color(hex: 0xD9D9D9), .leading)
                legend("Insight", shown.insight, Theme.accent, .center)
                legend("Disagree", shown.disagree, Theme.chip, .trailing)
            }
            .opacity(talk ? 1 : 0.4)
            .frame(height: 15)
        }
        .padding(.top, 6)
        .padding(.bottom, 4)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    private func legend(_ name: String, _ value: Int, _ color: Color, _ alignment: Alignment) -> some View {
        HStack(spacing: 6) {
            Rectangle().fill(color).frame(width: 9, height: 9).overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
            Text("\(name.uppercased()) \(value)%").font(Theme.mono(11, .semibold)).tracking(0.5)
                .foregroundStyle(Theme.text2)
        }
        .frame(maxWidth: .infinity, alignment: alignment)
    }

    private func gateRow(_ set: Levers, mode: Mode, rates: MixerRates) -> some View {
        // Jev is an optional external model, not included in this release: the row says so unless a server that has
        // it reports it on (`decide` `both`).
        var sub = model.decideBy == "both" ? "Gate · its writer" : "Optional · not included"
        if mode == model.leverMode, set.gateShown == .on, model.decideBy == "model" { sub = "Jev off on the server" }
        if model.mixerOnServer == false { sub = "Writer needs server update" }
        return VStack(spacing: 4) {
            head("Jev gate", sub: sub, cost: MixerRates.perHour(rates.jev + rates.writer), id: "gate")
            HStack(spacing: 8) {
                MixerSegments(id: "gate", cells: [("Gate on", Levers.Gate.on), ("Off", .off)], chosen: set.gateShown) {
                    v in model.editLevers(mode) { $0.gate = v }
                }
                MixerSegments(id: "writer", cells: [("Opus", Levers.Writer.opus), ("Haiku", .haiku)],
                              chosen: set.writerShown) { v in model.editLevers(mode) { $0.writer = v } }
            }
        }
        .padding(.top, 6)
        .padding(.bottom, 4)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    private func spokenRow(_ set: Levers, mode: Mode, rates: MixerRates) -> some View {
        let talk = mode == .talk
        return HStack(spacing: 8) {
            Text("Spoken lines").font(Theme.sans(17, .medium)).foregroundStyle(Theme.ink).lineLimit(1)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, alignment: .leading)
            // Talk mode speaks no lines: NEVER, and no tap changes it.
            MixerSegments(id: "spoken", cells: [("Ask first", Settings.Spoken.ask), ("Never", .never)],
                          chosen: talk ? .never : set.spoken, enabled: !talk) { v in
                model.editLevers(mode) { $0.spoken = v }
            }
            .frame(width: 160)
            Text(MixerRates.perHour(rates.composer))
                .font(Theme.mono(15, .bold))
                .foregroundStyle(Theme.ink)
                .frame(width: 70, alignment: .trailing)
                .accessibilityIdentifier("mixer.spoken.cost")
        }
        .frame(height: 50)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }
}

/// *(w20)* A lever of three or four stops: a track with a tick at each, filled to the thumb, and each stop's name under
/// its tick (`mixer.<id>.<value>`, value `on` for the chosen). A tap on a name, or a touch or drag on the track, picks
/// the nearest stop. `dashed`: a lever the server took on with w20 (the prototype's dashed track).
struct MixerFader<V: Hashable>: View {
    let id: String
    let stops: [(String, V)]
    let chosen: V
    var dashed = false
    let pick: (V) -> Void

    @Environment(\.still) private var still
    private static var inset: CGFloat { 14 }

    var body: some View {
        let index = stops.firstIndex { $0.1 == chosen } ?? 0
        let last = CGFloat(max(1, stops.count - 1))
        VStack(spacing: 0) {
            GeometryReader { geo in
                let width = geo.size.width
                let x = width * CGFloat(index) / last
                ZStack(alignment: .topLeading) {
                    track(width)
                        .offset(y: 11)
                    Rectangle().fill(Theme.ink).frame(width: x, height: 4).offset(y: 11)
                    ForEach(0..<stops.count, id: \.self) { k in
                        Rectangle().fill(Color(hex: 0x5A5D64)).frame(width: 1, height: 16)
                            .offset(x: width * CGFloat(k) / last, y: 5)
                    }
                    Rectangle().fill(Theme.ink).frame(width: 22, height: 26)
                        .overlay(Rectangle().fill(Theme.invFg).frame(width: 10, height: 2))
                        .offset(x: x - 11)
                }
                .animation(still ? nil : .easeOut(duration: 0.12), value: index)
                .frame(width: width, height: 26, alignment: .topLeading)
                .contentShape(Rectangle().inset(by: -Self.inset))
                .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                    let k = Int((min(1, max(0, value.location.x / max(1, width))) * last).rounded())
                    if stops[k].1 != chosen { pick(stops[k].1) }
                })
                .accessibilityHidden(true)
            }
            .frame(height: 26)
            .padding(.horizontal, Self.inset)
            GeometryReader { geo in
                let width = geo.size.width - 2 * Self.inset
                ForEach(Array(stops.enumerated()), id: \.offset) { k, stop in
                    let on = k == index
                    Button { if !on { pick(stop.1) } } label: {
                        Text(stop.0.uppercased())
                            .font(Theme.mono(11, on ? .bold : .semibold))
                            .tracking(0.55)
                            .foregroundStyle(on ? Theme.ink : Theme.text2)
                            .padding(.horizontal, 6)
                            .frame(height: 20)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(PressDim())
                    .fixedSize()
                    .position(x: Self.inset + width * CGFloat(k) / last, y: 10)
                    .offset(x: k == 0 ? labelShift(stop.0, toward: 1) : k == stops.count - 1
                            ? labelShift(stop.0, toward: -1) : 0)
                    .accessibilityLabel(stop.0)
                    .accessibilityValue(on ? "on" : "off")
                    .accessibilityIdentifier("mixer.\(id).\(Self.key(stop.1))")
                }
            }
            .frame(height: 20)
        }
    }

    /// The end stops' names sit inside the row, their outer edges at the track's ends less the inset.
    private func labelShift(_ text: String, toward sign: CGFloat) -> CGFloat {
        let half = (CGFloat(text.count) * 7.2 + 12) / 2
        return sign * max(0, half - Self.inset)
    }

    @ViewBuilder
    private func track(_ width: CGFloat) -> some View {
        if dashed {
            HStack(spacing: 4) {
                ForEach(0..<Int(max(1, width / 10)), id: \.self) { _ in
                    Rectangle().fill(Color(hex: 0x5A5D64)).frame(width: 6, height: 4)
                }
            }
            .frame(width: width, height: 4, alignment: .leading)
            .clipped()
        } else {
            Rectangle().fill(Theme.edge).frame(width: width, height: 4)
        }
    }

    static func key(_ value: V) -> String {
        if let raw = value as? any RawRepresentable, let text = raw.rawValue as? String { return text }
        return "\(value)"
    }
}

/// *(w20)* Two cells side by side, as the Menu's settings draw them (`mixer.<id>.<value>`, value `on` for the chosen).
/// `enabled` false: dimmed, and a tap does nothing.
struct MixerSegments<V: RawRepresentable & Equatable>: View where V.RawValue == String {
    let id: String
    let cells: [(String, V)]
    let chosen: V
    var enabled = true
    let pick: (V) -> Void

    var body: some View {
        HStack(spacing: 0) {
            ForEach(Array(cells.enumerated()), id: \.offset) { index, cell in
                let on = cell.1 == chosen
                Button { if enabled, !on { pick(cell.1) } } label: {
                    Text(cell.0.uppercased())
                        .font(Theme.mono(12, .semibold))
                        .tracking(0.72)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .frame(minWidth: 0, maxWidth: .infinity, minHeight: 38, maxHeight: 38)
                        .foregroundStyle(on ? Theme.invFg : enabled ? Theme.text : Theme.dim)
                        .background(on ? (enabled ? Theme.invBg : Color(hex: 0x3A3D44)) : Color.clear)
                        .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .overlay(alignment: .leading) {
                    if index > 0 { Rectangle().fill(Theme.edge).frame(width: 1) }
                }
                .accessibilityLabel(cell.0)
                .accessibilityValue(on ? "on" : "off")
                .accessibilityIdentifier("mixer.\(id).\(cell.1.rawValue)")
            }
        }
        .padding(1)
        .frame(height: 40)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
    }
}

/// *(w20)* Angle in talks: one bar in three parts (Facts, Insight, Disagree) with two dividers to drag, in steps of 10
/// percent; dimmed and still outside talk mode's set.
struct AngleBar: View {
    let angle: Levers.Angle
    let enabled: Bool
    let set: (Levers.Angle) -> Void

    private static let space = "mixer.angle.bar"

    var body: some View {
        GeometryReader { geo in
            let width = geo.size.width
            let parts = angle.parts
            let first = width * CGFloat(parts[0]) / 100, second = width * CGFloat(parts[0] + parts[1]) / 100
            ZStack(alignment: .topLeading) {
                HStack(spacing: 0) {
                    part(parts[0], Color(hex: 0xD9D9D9), Theme.invFg).frame(width: first)
                    part(parts[1], Theme.accent, Theme.onAccent).frame(width: second - first)
                    part(parts[2], Theme.chip, Theme.ink).frame(width: width - second)
                }
                .frame(width: width, height: 34)
                .opacity(enabled ? 1 : 0.35)
                handle(1, at: first, width: width)
                handle(2, at: second, width: width)
            }
            .coordinateSpace(.named(Self.space))
        }
        .frame(height: 34)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
    }

    private func part(_ value: Int, _ fill: Color, _ ink: Color) -> some View {
        ZStack {
            fill
            if value >= 10 { Text("\(value)").font(Theme.mono(12, .bold)).foregroundStyle(ink) }
        }
        .clipped()
    }

    private func handle(_ which: Int, at x: CGFloat, width: CGFloat) -> some View {
        Rectangle().fill(Theme.ink)
            .frame(width: 6, height: 46)
            .overlay(Rectangle().stroke(Theme.surface, lineWidth: 2))
            .frame(width: 28, height: 46)
            .contentShape(Rectangle())
            .offset(x: x - 14, y: -6)
            .opacity(enabled ? 1 : 0.35)
            .allowsHitTesting(enabled)
            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .named(Self.space)).onChanged { value in
                let next = Self.dragged(angle, divider: which, to: value.location.x, width: width)
                if next != angle { set(next) }
            })
    }

    /// The angle once divider `which` (1 between Facts and Insight, 2 between Insight and Disagree) is dragged to `x`
    /// on a bar `width` wide: to the nearest 10 percent, kept on the bar, never past the other divider.
    static func dragged(_ angle: Levers.Angle, divider which: Int, to x: CGFloat, width: CGFloat) -> Levers.Angle {
        let v = Int((min(1, max(0, x / max(1, width))) * 10).rounded()) * 10
        var p1 = angle.facts, p2 = angle.facts + angle.insight
        if which == 1 { p1 = min(v, p2) } else { p2 = max(v, p1) }
        return Levers.Angle(facts: p1, insight: p2 - p1, disagree: 100 - p2)
    }
}

/// *(w20)* The Mixer's foot: the mode's estimated cost an hour and its preset, against NORMAL, cards an hour, and the
/// session's spend so far as the server tells it (`status` `spend`; before w20 its `spend_usd`) with its time.
struct MixerFoot: View {
    let model: AppModel
    let set: Levers
    let mode: Mode
    let rates: MixerRates

    var body: some View {
        let normal = MixerRates(MixerLevel.normal.applied(to: set), mode: mode).total
        let delta = rates.total - normal
        let deltaText = abs(delta) < 0.005 ? "= NORMAL"
            : (delta > 0 ? "+" : "−") + MixerRates.usd(abs(delta)) + " VS NORMAL"
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 4) {
                Text("\(mode.mixerName), AN HOUR · \(MixerLevel.name(set))")
                    .font(Theme.mono(11, .semibold)).tracking(0.44).foregroundStyle(Theme.text2)
                    .lineLimit(1).minimumScaleFactor(0.8)
                    .frame(height: 14)
                Text(MixerRates.perHour(rates.total))
                    .font(Theme.mono(28, .bold)).foregroundStyle(Theme.ink)
                    .frame(height: 32)
                    .accessibilityValue(String(format: "%.2f", rates.total))
                    .accessibilityIdentifier("mixer.cost")
                Text(model.serverSpend.map { "ACTUAL \(MixerRates.perHour($0.perHour))" } ?? "ACTUAL —")
                    .font(Theme.mono(11, .semibold)).tracking(0.44).foregroundStyle(Theme.text2)
                    .frame(height: 14)
                    .accessibilityIdentifier("mixer.actual")
            }
            .padding(.leading, 12)
            .frame(maxWidth: .infinity, alignment: .leading)
            Rectangle().fill(Theme.edge).frame(width: 1)
            VStack(alignment: .leading, spacing: 6) {
                Text(deltaText)
                    .font(Theme.mono(12, .bold)).tracking(0.48)
                    .foregroundStyle(delta > 0.005 ? Theme.accent : Theme.text2)
                    .frame(height: 15)
                    .accessibilityIdentifier("mixer.delta")
                Text("≈\(Int(rates.cardsPerHour.rounded())) CARDS/H")
                    .font(Theme.mono(13, .bold)).foregroundStyle(Theme.ink)
                    .frame(height: 16)
                    .accessibilityIdentifier("mixer.rate")
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    let spent = model.serverSpend?.usd ?? model.spend
                    let since = model.began.map { Clock.duration(context.date.timeIntervalSince($0)) } ?? "—"
                    Text("SESSION \(MixerRates.usd(spent)) · \(since)")
                        .font(Theme.mono(11, .semibold)).tracking(0.44).foregroundStyle(Theme.text2)
                        .lineLimit(1).minimumScaleFactor(0.8)
                        .frame(height: 14)
                        .accessibilityIdentifier("mixer.session")
                }
            }
            .padding(.horizontal, 10)
            .frame(width: 168, alignment: .leading)
        }
        .monospacedDigit()
        .frame(height: 84)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ink).frame(height: 1) }
    }
}
