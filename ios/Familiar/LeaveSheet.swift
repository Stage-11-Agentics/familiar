import SwiftUI

/// *(w13 My Card)* The sheet behind SHARE MY CONTACT (`LeaveModel`), over the whole screen below the status bar, under
/// the paused state's stripes (W12 Settings' layout, Thu Dec 3, 9:59 AM). From the top:
/// - the bar, 56 pt, as a card's page has it: `✕ CLOSE` at the left, the recording key in the centre (the sheet stays
///   open when it is tapped), MY CONTACT at the right;
/// - the code, a white band the full width (narrower only where the rest would not fit), at full brightness;
/// - his name (46 pt), then one line saying what the code does (24 pt);
/// - a row each for Signal, X and Email (56 pt each, a place for three kept whatever is set): the name of the way, the
///   handle or address large enough to read and type, and SHOW CODE: its tap puts that row's link in the code, a second
///   tap goes back to the contact card;
/// - DONE at the foot.
/// It shows at once from the card the phone keeps; with none, the band is empty and the name's place says so. Every
/// band has a fixed height, so nothing moves as a row is chosen.
///
/// `leave.sheet` (label `My contact`, value the state), and in it `leave.close`, `leave.code` (label `<Way> code`; in
/// Debug builds its value is what it holds), `leave.name`, `leave.note`, `leave.kind.signal`, `leave.kind.x`,
/// `leave.kind.email` (label `<Way>, <handle>`, value `on` or `off`), `leave.done`; the bar carries `record.toggle`.
struct LeaveSheet: View {
    let model: AppModel

    static let barHeight: CGFloat = 56
    /// (w13) The sheet's top line (0.8: LEAVE MY CARD; W12 Settings, row 57).
    static let title = "My contact"
    /// (w13) The key beside CHAT that opens it, and VoiceOver's name for his key on a person's page (0.8: MY CARD;
    /// Atin, Dec 3, 8:33 AM: "My card. ... I'm not sure what that is").
    static let key = "Share my contact"
    /// (w13) What those keys do, for VoiceOver.
    static let hint = "Shows your contact card as a code for the person in front of you to scan"
    static let nameHeight: CGFloat = 46
    static let noteHeight: CGFloat = 24
    static let rowHeight: CGFloat = 56
    static let rowPlaces = 3
    static let doneHeight: CGFloat = 52
    /// DONE's band: 8 above it, 14 below, so off the record the striped frame's foot clears it (W12 Settings, 10:34 AM).
    static let footHeight: CGFloat = doneHeight + 22
    /// Everything but the code, from the bar to the foot.
    static var rest: CGFloat { barHeight + nameHeight + noteHeight + rowHeight * CGFloat(rowPlaces) + footHeight }

    var body: some View {
        let leave = model.leave
        GeometryReader { geometry in
            // As wide as the screen, unless that leaves no room for the rest (a small phone).
            let side = max(160, min(geometry.size.width, geometry.size.height - Self.rest))
            VStack(spacing: 0) {
                bar
                CodeBand(leave: leave, side: side, width: geometry.size.width)
                words(leave)
                rows(leave)
                Spacer(minLength: 0)
                Button("Done") { leave.close() }
                    .buttonStyle(FlatButtonStyle(inverted: true, height: Self.doneHeight))
                    .accessibilityIdentifier("leave.done")
                    .padding(.horizontal, 16)
                    .padding(.top, 8)
                    .padding(.bottom, 14)
            }
        }
        .background(Theme.surface)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Self.title)
        .accessibilityValue(leave.state.rawValue)
        .accessibilityIdentifier("leave.sheet")
    }

    /// `✕ CLOSE`, 118 x 40 and white, at the left; the recording key centred on the screen; MY CONTACT at the right.
    private var bar: some View {
        HStack(spacing: 12) {
            Button { model.leave.close() } label: {
                HStack(spacing: 10) {
                    Image(systemName: "xmark").font(.system(size: 12, weight: .bold))
                    Text("CLOSE").font(Theme.mono(13, .bold)).tracking(0.78)
                }
                .foregroundStyle(Theme.invFg)
                .frame(width: 118, height: 40)
                .background(Theme.invBg)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Close")
            .accessibilityIdentifier("leave.close")
            Spacer(minLength: 0)
            Caption(Self.title, size: 11, color: Theme.text)
                .lineLimit(1)
                .frame(maxWidth: 155, alignment: .trailing)
        }
        .padding(.horizontal, 12)
        .frame(height: Self.barHeight)
        // One tap goes off the record from here too, and the sheet stays open: a code is not audio. The top line is
        // out of the tree under the sheet, so `record.toggle` is this one.
        .overlay { RecordToggle(model: model, height: Self.barHeight) }
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }

    /// His name and what the code does; with no card, that there is none and why.
    private func words(_ leave: LeaveModel) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Group {
                if let shown = leave.shown {
                    Text(shown.contact.name)
                        .font(Theme.sans(22, .semibold))
                        .foregroundStyle(Theme.text)
                } else {
                    Text("NO CONTACT ON THIS PHONE YET")
                        .font(Theme.mono(15, .bold))
                        .tracking(15 * 0.06)
                        .foregroundStyle(Theme.text)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.6)
            .frame(maxWidth: .infinity, minHeight: Self.nameHeight, maxHeight: Self.nameHeight, alignment: .leading)
            .accessibilityIdentifier("leave.name")
            Text(leave.caption.uppercased())
                .font(Theme.mono(11, .semibold))
                .tracking(11 * 0.06)
                .foregroundStyle(leave.shown == nil ? Theme.text2 : Theme.text)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .frame(maxWidth: .infinity, minHeight: Self.noteHeight, maxHeight: Self.noteHeight, alignment: .leading)
                .accessibilityLabel(leave.caption)
                .accessibilityIdentifier("leave.note")
        }
        .padding(.horizontal, 16)
    }

    /// Three places from the top, each row in its own; a way not set is not drawn and the rest keep their places.
    private func rows(_ leave: LeaveModel) -> some View {
        VStack(spacing: 0) {
            ForEach(leave.rows, id: \.kind) { row in
                ContactRowView(row: row, chosen: leave.chosen == row.kind) { leave.choose(row.kind) }
            }
        }
        .frame(maxWidth: .infinity, minHeight: Self.rowHeight * CGFloat(Self.rowPlaces),
               maxHeight: Self.rowHeight * CGFloat(Self.rowPlaces), alignment: .top)
        .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }
}

/// The code on white the full width (`side` high), at full brightness while a card shows: back as it was when the
/// sheet goes or the app leaves the front.
private struct CodeBand: View {
    let leave: LeaveModel
    let side: CGFloat
    let width: CGFloat
    @Environment(\.scenePhase) private var phase
    @Environment(\.displayScale) private var scale

    /// The last code drawn and what it was drawn for, so a redraw with the same payload and room does not make it again.
    private static var drawn: (key: String, image: CGImage?)?

    var body: some View {
        ZStack {
            Color.white
            let payload = leave.payload
            let band = min(width, side)
            if !payload.isEmpty, let code = Self.code(payload, band: band, scale: scale) {
                // The element is the square inside the band's margin, the code centred in its white, so a screenshot of
                // it holds the code with white around it.
                Image(uiImage: UIImage(cgImage: code, scale: scale, orientation: .up))
                    .interpolation(.none)
                    .frame(width: side - 2 * ShareCode.margin, height: side - 2 * ShareCode.margin)
                    .background(Color.white)
                    .accessibilityElement(children: .ignore)
                    .accessibilityAddTraits(.isImage)
                    .accessibilityLabel("\(leave.chosen?.title ?? "Contact") code")
                    #if DEBUG
                    .accessibilityValue(payload)
                    #endif
                    .accessibilityIdentifier("leave.code")
                    .onAppear { Brightness.up() }
                    .onDisappear { Brightness.restore() }
                    .onChange(of: phase) {
                        if phase == .active { Brightness.up() } else { Brightness.restore() }
                    }
            }
        }
        .frame(width: width, height: side)
    }

    private static func code(_ payload: String, band: CGFloat, scale: CGFloat) -> CGImage? {
        let key = "\(band)@\(scale):\(payload)"
        if let drawn, drawn.key == key { return drawn.image }
        let image = ShareCode.bare(payload) { LeaveSheet.modulePixels($0, band: band, scale: scale) }
        drawn = (key, image)
        return image
    }
}

extension LeaveSheet {
    /// The code's nearest approach to the band's edge: ShareCode's margin and quiet zone (12 and 10), as the mock has it.
    nonisolated static let codeInset: CGFloat = 22

    /// Pixels a module for a code `modules` a side in a white band `band` points square (W12 Settings, Dec 3, 10:34 AM:
    /// module size is scanning distance): the largest whole number that keeps the code `codeInset` from each edge and
    /// leaves four modules of white, the quiet zone scanners need, inside the band. At 402 pt and 3x: a contact card of
    /// 65 modules, 16 (347 pt); an X address of 25, 36 (300 pt).
    nonisolated static func modulePixels(_ modules: Int, band: CGFloat, scale: CGFloat) -> Int {
        guard modules > 0 else { return 1 }
        let room = min((band - 2 * codeInset) / CGFloat(modules),
                       band / (CGFloat(modules) + 2 * ShareCode.quietModules))
        return max(1, Int((room * scale).rounded(.down)))
    }
}

/// One way to reach him: its name (`SIGNAL`) and SHOW CODE on the first line, the handle under it. Chosen, it is white
/// with dark words and reads SHOWING · TAP FOR CONTACT. A way with nothing to scan (Signal with a username alone) shows
/// its handle and offers no code.
private struct ContactRowView: View {
    let row: ContactRow
    let chosen: Bool
    let tap: () -> Void

    var body: some View {
        Button(action: tap) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 8) {
                    Caption(row.kind.title, size: 11, color: chosen ? Theme.invFg.opacity(0.7) : Theme.text2)
                    Spacer(minLength: 8)
                    if row.code != nil {
                        Text(chosen ? "SHOWING · TAP FOR CONTACT" : "SHOW CODE →")
                            .font(Theme.mono(12, .semibold))
                            .tracking(12 * 0.06)
                            .foregroundStyle(chosen ? Theme.invFg : Theme.text)
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                    }
                }
                .frame(height: 16)
                Text(row.handle)
                    .font(Theme.sans(19, .medium))
                    .foregroundStyle(chosen ? Theme.invFg : Theme.text)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .frame(height: 24)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .frame(maxWidth: .infinity, minHeight: LeaveSheet.rowHeight, maxHeight: LeaveSheet.rowHeight,
                   alignment: .topLeading)
            .background(chosen ? Theme.invBg : Color.clear)
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .disabled(row.code == nil)
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel("\(row.kind.title), \(row.handle)")
        .accessibilityValue(chosen ? "on" : "off")
        .accessibilityHint(row.code == nil ? "" : chosen ? "Shows your contact card again"
                           : "Shows the code for \(row.kind.title)")
        .accessibilityIdentifier("leave.kind.\(row.kind.rawValue)")
    }
}

/// (w14) His own key, pinned at the right end of a person's link keys in full: the same face as theirs (`LinkKey`), a
/// code for its icon and MY QR under it (0.8: MY CARD; it fits a key of 46 pt), for VoiceOver `Share my contact with
/// <name>`. It opens the same sheet as SHARE MY CONTACT.
struct ShareContactKey: View {
    let name: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(spacing: 6) {
                Image(systemName: "qrcode")
                    .font(.system(size: 19, weight: .medium))
                    .frame(height: 22)
                    .foregroundStyle(Theme.text)
                Text("MY QR")
                    .font(Theme.mono(9, .semibold))
                    .tracking(0.4)
                    .foregroundStyle(Theme.text2)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
            .frame(maxWidth: .infinity, minHeight: 60, maxHeight: 60)
            .background(Theme.field)
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel("\(LeaveSheet.key) with \(name)")
        .accessibilityHint(LeaveSheet.hint)
        .accessibilityIdentifier("full.leave")
    }
}
