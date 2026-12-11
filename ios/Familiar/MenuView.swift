import SwiftUI

/// (w13) The Menu: four settings, the rows that open Transcript and Tech in its place, END SESSION, and a last line of
/// facts (the build, the agent, the server and the link). One page, no scroll. Since Dec 3, 8:35 AM it is drawn in
/// `MenuSheet`, over the whole screen, under the sheet's bar (spec 731fcb0). (Dec 6, Atin's Menu layout) A row of four
/// square tiles (Schedule, People, Transcript, Tech), two settings, the link rows (48 pt each), then the room, then
/// one row of two 64-pt keys just over the last line: TALK WITH on the left half, END SESSION on the right, in the
/// bottom right corner. `atRest`: the sheet has come to rest, and END SESSION takes taps only then.
struct MenuView: View {
    let model: AppModel
    var atRest = true

    var body: some View {
        VStack(spacing: 0) {
            // (Dec 6, Atin's second round) Schedule, People, Transcript and Tech: four square tiles in one row at the
            // top, each an icon, its name and a small value where it earns one. Each keeps its row's identifier.
            HStack(spacing: Self.tileGap) {
                ScheduleDoor(model: model, tile: true)              // (w16)
                PeopleDoor(model: model, tile: true)                // (w21) everyone met and everyone noted
                tile("text.alignleft", "Transcript", shown: model.lines.count == 1 ? "1 line" : "\(model.lines.count) lines",
                     id: "transcript.open") { model.drawer = .transcript }
                tile("wrench.and.screwdriver", "Tech", shown: String(format: "$%.3f", model.spend),
                     value: "\(Self.linkWords(model.link)) · \(String(format: "$%.3f", model.spend))",
                     id: "tech.open") { model.drawer = .tech }
            }
            .padding(.vertical, Self.tileGap)
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
            SettingRows(model: model)
            FeedbackDoor(model: model)                              // (w22 D3) the first link row
            // (w18) A link row. (Dec 6) Named for what it opens, with no value beside it (Atin: "make that be like
            // new card settings and remove normal, deep normal"); the summary stays as its accessibility value.
            link("New card settings", value: NewCardsView.summary(model), shown: "", id: "newcards.open") {
                model.drawer = .newCards
            }
            // (w20) The Mixer: (Dec 6) what the live set costs an hour, without the preset's name.
            link("Mixer", value: MixerView.cost(model), id: "mixer.open") { model.openMixer() }
            // (Dec 6) The room goes here, so TALK WITH and END SESSION sit low, End in the bottom right corner.
            Spacer(minLength: 8)
            HStack(spacing: 8) {
                converseKey
                endKey
            }
            // (w12, w13) The room under END SESSION, so End never moves: what else End ends; *(w16, F65)* else the
            // day's time on the record, named.
            ZStack(alignment: .leading) {
                if model.unseenRecorders > 0 {
                    Text(Self.alsoEnds(model.unseenRecorders))
                        .font(Theme.mono(12, .bold))
                        .tracking(0.72)
                        .foregroundStyle(Theme.accent)
                        .accessibilityIdentifier("menu.also")
                } else {
                    RecordedTodayLine(model: model)
                }
            }
            .frame(maxWidth: .infinity, minHeight: Self.underHeight, maxHeight: Self.underHeight, alignment: .trailing)
            LastLine(model: model, live: true)
        }
        .padding(.horizontal, 12)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    /// The two keys of the Menu's last row, and the line under them.
    static let keyHeight: CGFloat = 64
    static let underHeight: CGFloat = 20
    /// (Dec 6) Between the four tiles, and over and under their row.
    static let tileGap: CGFloat = 8

    /// (w12, w13) The line under END SESSION: blank with no other recorder.
    nonisolated static func alsoEnds(_ others: Int) -> String {
        switch others {
        case ..<1: return " "
        case 1: return "ALSO ENDS THE OTHER SESSION"
        default: return "ALSO ENDS THE \(others) OTHER SESSIONS"
        }
    }

    /// END SESSION, the right half of the Menu's last row (Atin, Dec 6: "End session could probably be half-width in
    /// the bottom right-hand corner. I think it's good for it to be very prominent"): 64 pt, bold, the square stop
    /// glyph, an ink outline. It takes no tap until the sheet is at rest.
    private var endKey: some View {
        Button {
            // The sheet arrives under a finger: End takes no tap until it is at rest (spec 731fcb0).
            guard atRest else {
                feedLog.notice("end session ignored: the Menu is not at rest")
                return
            }
            model.endSession()
        } label: {
            HStack(spacing: 12) {
                Rectangle().fill(Theme.ink).frame(width: 14, height: 14)
                Text("END SESSION")
                    .font(Theme.mono(14, .bold))
                    .tracking(1.1)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
            }
            .foregroundStyle(Theme.ink)
            .padding(.horizontal, 8)
            .frame(maxWidth: .infinity, minHeight: Self.keyHeight, maxHeight: Self.keyHeight)
            .overlay(Rectangle().stroke(Theme.ink, lineWidth: 2))
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel("End session")
        // (w12) How many recorders End ends: this session's and any the screen does not show.
        .accessibilityValue("\((model.ending ? 0 : 1) + model.unseenRecorders)")
        .accessibilityIdentifier("session.end")
    }

    /// *(w22 C2)* TALK WITH GREGOROVICH: the guest screen over everything (`model.openConverse`). (Dec 6) The left half
    /// of the Menu's last row, as tall as END SESSION and quieter (a soft outline, no glyph); `menu.converse`, not
    /// `.open`, as it opens no view in the Menu's place. Small inside it, why it cannot open (`Off the record`,
    /// `No session`), else `For a guest`.
    private var converseKey: some View {
        let blocked = model.converseBlocked
        let value = blocked ?? "For a guest"
        let name = "Talk with \(model.agent.displayName)"
        return Button { model.openConverse() } label: {
            VStack(spacing: 5) {
                Text(name.uppercased())
                    .font(Theme.mono(12, .bold))
                    .tracking(0.72)
                    .foregroundStyle(blocked == nil ? Theme.text : Theme.text2)
                    .lineLimit(1)
                    .allowsTightening(true)
                    .minimumScaleFactor(0.75)
                Text(value.uppercased())
                    .font(Theme.mono(10, .semibold))
                    .tracking(0.6)
                    .foregroundStyle(blocked == nil ? Theme.text2 : Theme.accent)
                    .lineLimit(1)
            }
            .padding(.horizontal, 8)
            .frame(maxWidth: .infinity, minHeight: Self.keyHeight, maxHeight: Self.keyHeight)
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel(name)
        .accessibilityValue(value)
        .accessibilityIdentifier("menu.converse")
    }

    /// (Dec 6) A tile that opens a view in the Menu's place: `shown` under its name, `value` (else `shown`) its
    /// accessibility value.
    private func tile(_ icon: String, _ name: String, shown: String, value: String? = nil, id: String,
                      open: @escaping () -> Void) -> some View {
        Button(action: open) { MenuTile(icon: icon, name: name, value: shown) }
            .buttonStyle(PressDim())
            .accessibilityLabel(name)
            .accessibilityValue(value ?? shown)
            .accessibilityIdentifier(id)
    }

    /// A row that opens a view in the Menu's place: its name, what it holds (`shown`, when the row shows other words
    /// than its accessibility value), `OPEN →`.
    private func link(_ name: String, value: String, shown: String? = nil, id: String,
                      open: @escaping () -> Void) -> some View {
        Button(action: open) {
            HStack(spacing: 12) {
                // The name keeps its width (`New card settings` lost its end at 375 pt); the value gives way.
                Text(name).font(Theme.sans(17, .medium)).foregroundStyle(Theme.text)
                    .lineLimit(1)
                    .fixedSize()
                Text((shown ?? value).uppercased())
                    .font(Theme.mono(11, .semibold))
                    .tracking(0.66)
                    .foregroundStyle(Theme.text2)
                    .monospacedDigit()
                    .lineLimit(1)
                    .allowsTightening(true)
                    .minimumScaleFactor(0.8)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                Text("OPEN →").font(Theme.mono(12, .semibold)).tracking(0.72).foregroundStyle(Theme.text)
            }
            .frame(height: 48)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityLabel(name)
        .accessibilityValue(value)
        .accessibilityIdentifier(id)
    }

    static func linkWords(_ link: LinkState) -> String {
        switch link {
        case .live: "Link live"
        case .reconnecting: "Link holding"
        case .offline: "Link down"
        }
    }
}

/// (w13) How the Menu's sheet moves (spec 731fcb0, "The Menu"): down from the top edge as one piece in 0.25 s on a
/// spring that does not pass its place, up and away in 0.2 s; a 0.15 s fade and no movement under Reduce Motion; at
/// once under FAMILIAR_STILL. Let go after a drag up, it goes past 80 pt or with a flick, and settles back otherwise.
enum SheetMotion: Equatable {
    case atOnce, fade, slide

    static let opening: TimeInterval = 0.25
    static let closing: TimeInterval = 0.2
    static let fading: TimeInterval = 0.15
    /// ✕ CLOSE takes no tap this long after the sheet opens, or after `← MENU` brings the Menu back under the same
    /// place: a double tap on the key must not open and close it.
    static let closeGuard: TimeInterval = 0.3
    static let closeDistance: CGFloat = 80
    /// A flick: the release's projected end lies this far above where the finger let go.
    static let flickDistance: CGFloat = 120

    static func kind(still: Bool, reduceMotion: Bool) -> SheetMotion {
        still ? .atOnce : reduceMotion ? .fade : .slide
    }

    /// How the sheet last opened, as the feed log says it (`menu sheet: menu opens, slide`).
    @MainActor static var lastOpening: SheetMotion?

    /// How the sheet came to rest after it last opened: `.completion` when the slide's or the fade's animation ended
    /// (`settled()`, which notes only a sheet not yet at rest), `.atOnce` with no motion (still, drawn already open, or
    /// settled back with no motion); nil until then, and nil for a rest that came any other way. A probe that sees the
    /// sheet at rest after a slide reads `.completion` here only if no earlier path put it at rest (the Merge Captain's
    /// review of 0.8 (5), finding 1).
    enum Rest { case atOnce, completion }
    @MainActor static var lastRest: Rest?

    /// A drag let go `drag` points from where it began (negative: up), its projected end at `predicted`: it closes
    /// the sheet past 80 pt up, or when flicked up.
    static func closes(drag: CGFloat, predicted: CGFloat) -> Bool {
        -drag > closeDistance || drag - predicted > flickDistance
    }
}

/// (w13) The Menu as a sheet over the whole screen (Atin, Thu Dec 3, 8:35 AM: "The menu should be full screen ... it
/// should slide down quickly and elegantly. it shouldn't have the text showing up on top"; spec 731fcb0). Opaque, it
/// covers the top line, what it hears, the feed and CHAT, as a card's page does, and moves as `SheetMotion` says. Its
/// bar is the page's, 56 pt: ✕ CLOSE at the left where the menu key was (`← MENU` in the same place on the Transcript
/// and Tech), the recording key in the centre (one tap goes off the record and the sheet stays), and at the right a
/// label, or STOP while a line is said. Under it the Menu, or the Transcript or Tech in its place with no motion of
/// the sheet. A drag up closes it: anywhere on the Menu, which does not scroll; on the bar only over the Transcript and
/// Tech, whose lists do. On the start screen (`start`) it holds the settings and the last line only. *(w16)* And the
/// Schedule (`ScheduleSheet`), live and from the start screen's Menu (its one link), whose list scrolls: dragged by its
/// bar; a person's page from it covers the whole sheet (`SchedulePage`), the sheet alive under it and out of reach. Its
/// label is `SCHEDULE · SAT`, or `↑ UPDATED` in that place while a newer programme is held (`ScheduleSheet.label`).
///
/// The sheet carries the identifier of the view it shows: `menu.view`, `transcript.view` or `tech.view`. The label:
/// `menu.since` (`SINCE 11:33 PM`, value the Start time) or, in the page's order, `full.sessions`, `full.kind`
/// (PAUSED) and `full.asks`; `drawer.title` (`TRANSCRIPT · 212`); `tech.spend` (`TECH · $0.412`, value 4 decimals).
///
/// Another view in the sheet: a case of `AppModel.Drawer`, its identifier in `identifier(_:)`, its view in
/// `content(_:)` (it fills the room under the bar; its own list may scroll) and its label in `label(_:)`, and a row in
/// `MenuView` that sets `model.drawer` to it. The bar, `← MENU`, the recording key, STOP and the drag on the bar come
/// with the sheet.
struct MenuSheet: View {
    let model: AppModel
    /// What is open: the model's drawer on the live screen; `.menu` or nil on the start screen.
    let open: AppModel.Drawer?
    var start = false
    /// ✕ CLOSE and a drag up: the host closes what is open.
    let close: () -> Void
    /// The sheet is at rest over the whole screen: the host takes what it covers off the screen, and END SESSION takes
    /// taps.
    @Binding var rest: Bool
    /// *(w13 My Card)* Out of the accessibility tree while MY CARD is over it (its bar's `record.toggle` with it): set
    /// on the sheet drawn, never on this view, so a closed Menu adds no element over the screen.
    var hidden = false

    @Environment(\.still) private var still
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// The view drawn: the one open, or the one going up.
    @State private var drawn: AppModel.Drawer?
    /// How far the sheet is above its place: 0 at rest, its height out of sight.
    @State private var lift: CGFloat = 0
    @State private var fade: Double = 1
    @State private var closing = false
    @State private var height: CGFloat = 0
    /// ✕ CLOSE takes no tap before this.
    @State private var armed = Date.distantPast
    /// A finger is dragging the sheet. SwiftUI resets it when the drag ends and when it is cancelled (a palm, a second
    /// finger, the side button), and a cancelled drag calls no `onEnded`: the reset alone settles the sheet back then.
    @GestureState private var dragging = false
    /// `onEnded` ran for the drag that just went, so its reset has nothing left to do.
    @State private var released = false
    /// (w16) The view the sheet came down with: ✕ CLOSE leads its bar, as on the Menu. The Transcript a tap on what it
    /// hears brings down has it; one opened in the Menu's place has `← MENU`. Nil for a sheet drawn already open.
    @State private var first: AppModel.Drawer?

    var body: some View {
        ZStack(alignment: .top) {
            if let drawn {
                sheet(drawn)
                    .offset(y: -lift)
                    .opacity(fade)
                    .accessibilityHidden(hidden)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .clipped()
        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { height = $0 }
        .onAppear {
            // Drawn with a view already open (a probe's screen): there at once.
            if let open, drawn == nil {
                drawn = open
                restAtOnce()
            }
        }
        .onChange(of: open) { old, new in
            guard let new else { return hide() }
            if old != nil, drawn != nil, !closing { switchTo(new) } else { show(new) }
        }
        .onChange(of: dragging) { _, now in
            if !now { dragGone() }
        }
    }

    private func sheet(_ view: AppModel.Drawer) -> some View {
        let whole = view == .menu
        // Out of reach only under a page that draws: a slug the programme no longer names leaves the Schedule in reach.
        let paged = (view == .schedule && model.scheduleView.page.flatMap { model.programmeCard($0) } != nil)
            || (view == .people && model.peoplePage.flatMap { model.peopleCard($0) } != nil)   // (w21)
        // The drag goes before the keys and rows under it once it has moved 10 pt: a drag up that starts on `← MENU`
        // or a setting row takes the sheet with it, and the key or row takes no tap when it is let go; a tap is theirs.
        return VStack(spacing: 0) {
            bar(view)
                .contentShape(Rectangle())
                .highPriorityGesture(drag, including: whole ? .subviews : .all)
            content(view)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
        .contentShape(Rectangle())
        .highPriorityGesture(drag, including: whole ? .all : .subviews)
        .accessibilityElement(children: .contain)
        // (w16) Under a person's page the Schedule keeps its place (CLOSE comes back to the list where it was) but is
        // out of reach: a hidden container backed by a scroll view still answers to its identifier, so it gives it up.
        .accessibilityIdentifier(paged ? "" : Self.identifier(view))
        .accessibilityValue(view == .schedule ? model.scheduleView.board?.day ?? "" : "")
        .accessibilityHidden(paged)
        .allowsHitTesting(!paged)
        .overlay {
            if view == .schedule { SchedulePage(model: model) }
            if view == .people { PeoplePage(model: model) }   // (w21) a person's page over People
        }
    }

    static func identifier(_ view: AppModel.Drawer) -> String {
        switch view {
        case .menu: "menu.view"
        case .transcript: "transcript.view"
        case .tech: "tech.view"
        case .schedule: "schedule.view"
        case .newCards: "newcards.view"
        case .mixer: "mixer.view"
        case .people: "people.view"
        case .feedback: "feedback.view"
        case .chat: "chat.view"
        }
    }

    @ViewBuilder
    private func content(_ view: AppModel.Drawer) -> some View {
        if view == .schedule {
            ScheduleSheet(model: model)
        } else if view == .people {
            PeopleView(model: model)                                // (w21) live and on the start screen
        } else if view == .feedback {
            FeedbackSheet(model: model)                             // (w22 D3) live and on the start screen
        } else if view == .chat {
            ChatSheet(model: model)                                 // (w22 CH) live and on the start screen
        } else if start {
            VStack(spacing: 0) {
                SettingRows(model: model)
                FeedbackDoor(model: model)                          // (w22 D3) no session needed
                ScheduleDoor(model: model)                          // (w16) nor for the Schedule
                PeopleDoor(model: model)                            // (w21) nor People
                Spacer(minLength: 0)
                LastLine(model: model, live: false)
            }
            .padding(.horizontal, 12)
        } else {
            switch view {
            case .menu: MenuView(model: model, atRest: rest)
            case .transcript: TranscriptDrawer(model: model)
            case .tech: TechView(model: model)
            case .schedule: ScheduleSheet(model: model)
            case .newCards: NewCardsView(model: model)
            case .mixer: MixerView(model: model)
            case .people: PeopleView(model: model)
            case .feedback: FeedbackSheet(model: model)
            case .chat: ChatSheet(model: model)
            }
        }
    }

    // MARK: the bar

    private func bar(_ view: AppModel.Drawer) -> some View {
        HStack(spacing: 12) {
            // (w16) The Schedule's bar leads with `← MENU` however it came (it opens only from a Menu, the start
            // screen's too, which is why `start` alone no longer means ✕ CLOSE); the Transcript that came down by
            // itself leads with ✕ CLOSE.
            if view == .menu || (view == first && view != .schedule && view != .people) {
                Button(action: closeMenu) {
                    key("Close") { Image(systemName: "xmark").font(.system(size: 12, weight: .bold)) }
                }
                .buttonStyle(PressDim())
                .accessibilityLabel("Close")
                .accessibilityIdentifier("drawer.close")
            } else {
                Button {
                    feedLog.notice("menu sheet: back to the Menu from \("\(view)", privacy: .public)")
                    // (w16) On the start screen the Menu is the screen's own, open under the Schedule.
                    model.drawer = start ? nil : .menu
                } label: {
                    key("Menu") { Text("←").font(Theme.mono(13, .bold)) }
                }
                .buttonStyle(PressDim())
                .accessibilityLabel("Back to the Menu")
                .accessibilityIdentifier("menu.back")
            }
            Spacer(minLength: 0)
            // STOP takes the label's place while a line is said, as on a card's page.
            if !start, model.speechOn {
                StopKey(model: model, width: 64, height: 32)
            } else {
                label(view)
                    .lineLimit(1)
                    .frame(maxWidth: BarTag.maxWidth, alignment: .trailing)
            }
        }
        .padding(.horizontal, 12)
        .frame(height: 56)
        // The recording key, centred in the same column as the top line's: the top line is out of the tree under the
        // sheet, so `record.toggle` is this one.
        .overlay { if !start { RecordToggle(model: model, height: 56) } }
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }

    /// ✕ CLOSE, and a tap on a bar tag (w16): inside its guard a tap does nothing; past it, a close by hand.
    private func closeMenu() {
        guard Date() >= armed else {
            feedLog.notice("menu close ignored: inside its guard")
            return
        }
        closeByHand()
    }

    /// The bar's left key, 118 x 40, white, as a card's page has it.
    private func key(_ word: String, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 10) {
            mark()
            Text(word.uppercased()).font(Theme.mono(13, .bold)).tracking(0.78)
        }
        .foregroundStyle(Theme.invFg)
        .frame(width: 118, height: 40)
        .background(Theme.invBg)
        .contentShape(Rectangle())
    }

    @ViewBuilder
    private func label(_ view: AppModel.Drawer) -> some View {
        if view == .schedule {
            // (w16) The design keeper, Dec 3, 3:12 PM: in a live session, after STOP (`bar`), an ask for no AIs
            // waiting, then another session recording, as the other bars say them; then `↑ UPDATED`, then the day.
            // The start screen's Schedule has no session: neither.
            if !start, model.askWaiting {
                AskWaiting(model: model)
            } else if !start, model.unseenRecorders > 0 {
                BarTag(words: "\(model.unseenRecorders + 1) sessions · close", action: closeMenu)
                    .accessibilityValue("\(model.unseenRecorders + 1)")
                    .accessibilityIdentifier("full.sessions")
            } else {
                ScheduleSheet.label(model)
            }
        } else if view == .people, start || !model.askWaiting {
            // (w21) `PEOPLE · 5`, on the start screen too; live, an ask for no AIs waiting is said first (below).
            Caption("People · \(model.notes.people.count)", size: 11, color: Theme.text)
                .accessibilityIdentifier("drawer.title")
        } else if view == .chat, start || !model.askWaiting {
            ChatSheet.barLabel(model)                               // (w22 CH) NEW CHAT, on the start screen too
        } else if start {
            Caption("Menu", size: 11, color: Theme.text)
                .accessibilityIdentifier("drawer.title")
        } else if model.askWaiting {
            // (w15) An ask for no AIs waits in the feed under the sheet: said before every other label, as on a card's
            // page (W12 Settings' check, 10:43 AM, point 8: the Menu sheet's bar carries it).
            AskWaiting(model: model)
        } else {
            switch view {
            case .menu:
                menuLabel
            case .transcript:
                // (w16) Come down by itself, it reads as the Menu does before its own title (spec, "The words open
                // the Transcript").
                if view == first { readings(transcriptTitle) } else { transcriptTitle }
            case .tech:
                Caption(String(format: "Tech · $%.3f", model.spend), size: 11, color: Theme.text)
                    .accessibilityValue(String(format: "%.4f", model.spend))
                    .accessibilityIdentifier("tech.spend")
            case .schedule:
                ScheduleSheet.label(model)
            case .newCards:
                Caption("New cards", size: 11, color: Theme.text)
                    .accessibilityIdentifier("drawer.title")
            case .mixer:
                // (w20) What the set it shows costs an hour, as the prototype's bar.
                Caption(MixerView.barLabel(model), size: 11, color: Theme.text)
                    .monospacedDigit()
                    .accessibilityIdentifier("drawer.title")
            case .people:
                Caption("People · \(model.notes.people.count)", size: 11, color: Theme.text)
                    .accessibilityIdentifier("drawer.title")
            case .feedback:
                Caption("Feedback", size: 11, color: Theme.text)
                    .accessibilityIdentifier("drawer.title")
            case .chat:
                ChatSheet.barLabel(model)
            }
        }
    }

    private var transcriptTitle: some View {
        Caption("Transcript · \(model.lines.count)", size: 11, color: Theme.text)
            .accessibilityIdentifier("drawer.title")
    }

    /// The Menu's label, in a card page's order: another session recording, PAUSED, an ask waiting, then when this
    /// session began (w12: so two sessions never pass as one, where End is; spec 94c09bd).
    private var menuLabel: some View {
        readings(
            Caption(model.began.map { AppModel.since($0, now: Date()) } ?? "Menu", size: 11, color: Theme.text)
                .accessibilityValue(model.began.map { Clock.stamp($0) } ?? "")
                .accessibilityIdentifier("menu.since"))
    }

    /// The readings that come first on the sheet's label, in a card page's order: another session recording, PAUSED,
    /// an ask waiting; else `rest`. (w16) A reading that ends `· CLOSE` is a tag, as on a card's page.
    @ViewBuilder
    private func readings(_ rest: some View) -> some View {
        if model.unseenRecorders > 0 {
            BarTag(words: "\(model.unseenRecorders + 1) sessions · close", action: closeMenu)
                .accessibilityValue("\(model.unseenRecorders + 1)")
                .accessibilityIdentifier("full.sessions")
        } else if !model.onRecord, model.noAIs != nil {
            // (w15, the Merge Captain's verification of ab32a745) Off for a speaker's request, the Menu says why, as a
            // card's page does.
            Caption(RulesText.page, size: 11, color: Theme.accent)
                .accessibilityIdentifier("full.noais")
        } else if !model.onRecord {
            Caption("Paused", size: 11, color: Theme.accent)
                .accessibilityIdentifier("full.kind")
        } else if !model.proposals.isEmpty {
            BarTag(words: "Ask waiting · close", action: closeMenu)
                .accessibilityIdentifier("full.asks")
        } else {
            rest
        }
    }

    // MARK: motion

    /// Down from the top edge, or back from where it is on its way up.
    private func show(_ view: AppModel.Drawer) {
        let returning = drawn != nil
        drawn = view
        first = view
        closing = false
        rest = false
        armed = Date().addingTimeInterval(SheetMotion.closeGuard)
        let kind = SheetMotion.kind(still: still, reduceMotion: reduceMotion)
        SheetMotion.lastOpening = kind
        SheetMotion.lastRest = nil
        let opens = "menu sheet: \(view) opens, \(kind)" + (returning ? " on its way up" : "")
        feedLog.notice("\(opens, privacy: .public)")
        switch kind {
        case .atOnce:
            lift = 0
            fade = 1
            restAtOnce()
        case .fade:
            lift = 0
            if !returning { fade = 0 }
            // A turn later, so the first frame is drawn before it moves.
            Task { @MainActor in
                withAnimation(.easeOut(duration: SheetMotion.fading)) { fade = 1 } completion: { settled() }
            }
        case .slide:
            fade = 1
            if !returning { lift = height }
            Task { @MainActor in
                withAnimation(.spring(duration: SheetMotion.opening, bounce: 0)) { lift = 0 } completion: {
                    settled()
                }
            }
        }
    }

    /// The Transcript or Tech in the Menu's place, or the Menu back, with no motion of the sheet; ✕ CLOSE, back where
    /// `← MENU` was tapped, takes no tap for its guard.
    private func switchTo(_ view: AppModel.Drawer) {
        let place = "menu sheet: \(view) in place of \(drawn.map { "\($0)" } ?? "nothing")"
        feedLog.notice("\(place, privacy: .public)")
        drawn = view
        if view == .menu { armed = Date().addingTimeInterval(SheetMotion.closeGuard) }
    }

    /// Up and away from where it is; at once when a card's page opens over it.
    private func hide() {
        rest = false
        guard drawn != nil else { return }
        closing = true
        let kind = model.page != nil ? SheetMotion.atOnce : SheetMotion.kind(still: still, reduceMotion: reduceMotion)
        let closes = "menu sheet: closes from \(drawn.map { "\($0)" } ?? "nothing"), \(kind)"
        feedLog.notice("\(closes, privacy: .public)")
        switch kind {
        case .atOnce:
            gone()
        case .fade:
            withAnimation(.easeIn(duration: SheetMotion.fading)) { fade = 0 } completion: { gone() }
        case .slide:
            withAnimation(.spring(duration: SheetMotion.closing, bounce: 0)) { lift = height } completion: { gone() }
        }
    }

    /// A slide, a fade or a settle back has ended: at rest, and END SESSION takes taps.
    private func settled() {
        guard !closing, drawn != nil, lift == 0, fade == 1, !rest else { return }
        rest = true
        SheetMotion.lastRest = .completion
        feedLog.notice("menu sheet: at rest")
    }

    /// At rest with no motion: still, drawn already open, or settled back where there is no motion.
    private func restAtOnce() {
        rest = true
        SheetMotion.lastRest = .atOnce
    }

    /// ✕ CLOSE or a drag up: the menu key, which takes ✕ CLOSE's place as the sheet goes, takes no tap for its guard
    /// after this (`AppModel.menuClosedAt`), on the live screen and the start screen alike; then the host closes the
    /// sheet.
    private func closeByHand() {
        model.menuClosedAt = Date()
        close()
    }

    private func gone() {
        guard closing else { return }
        closing = false
        drawn = nil
        lift = 0
        fade = 1
    }

    /// The sheet follows the finger up (never down past its place); let go, it closes or settles back, and so it
    /// settles back when the system cancels the drag (`dragGone`).
    private var drag: some Gesture {
        DragGesture(minimumDistance: 10, coordinateSpace: .global)
            .updating($dragging) { _, state, _ in state = true }
            .onChanged { value in
                if released { released = false }
                guard !closing else { return }
                if rest { rest = false }
                lift = max(0, -value.translation.height)
            }
            .onEnded { value in
                released = true
                guard !closing else { return }
                let goes = SheetMotion.closes(drag: value.translation.height,
                                              predicted: value.predictedEndTranslation.height)
                let release = "menu sheet: let go \(Int(value.translation.height)) pt, projected "
                    + "\(Int(value.predictedEndTranslation.height)): \(goes ? "closes" : "settles")"
                feedLog.notice("\(release, privacy: .public)")
                if goes { closeByHand() } else { settleBack() }
            }
    }

    /// The drag's state was reset: after `onEnded`, nothing more; with no `onEnded` the drag was cancelled, and the
    /// sheet goes back to its place, where END SESSION takes taps again.
    private func dragGone() {
        if released {
            released = false
            return
        }
        guard !closing, drawn != nil else { return }
        feedLog.notice("menu sheet: drag cancelled at \(Int(lift)) pt: settles")
        settleBack()
    }

    /// Back to its place from where the finger left it: on the spring, or at once with no motion.
    private func settleBack() {
        if SheetMotion.kind(still: still, reduceMotion: reduceMotion) == .slide {
            withAnimation(.spring(duration: SheetMotion.opening, bounce: 0)) { lift = 0 } completion: { settled() }
        } else {
            lift = 0
            restAtOnce()
        }
    }
}

/// (w13) The settings on the Menu and on the start screen's (four until Dec 6; Screen and Spoken lines since): each a row of 58 pt, its name and one line
/// that says what the chosen cell does, then two cells of 88 x 44. A tap takes effect at once and is kept on the
/// phone. `setting.<row>.<value>`: value `on` for the chosen cell.
struct SettingRows: View {
    let model: AppModel

    var body: some View {
        let settings = model.settings
        // (w20) Spoken lines is the conversation's lever (the Mixer's too), never the mode: in talk mode it says the
        // talk speaks no lines, and a tap sets what the conversation does after END (the levers prototype's Menu).
        let inTalk = model.screen != .start && model.leverMode == .talk
        // (Dec 6, Atin) Cards (Vertical or Sideways) is in New card settings (`cardsRow`); Words as you speak is no
        // longer shown: words are always on (`Settings.init`).
        VStack(spacing: 0) {
            Self.row("Screen", id: "screen",
                cells: [("Auto-lock", Settings.Screen.auto, "Locks as the phone is set"),
                        ("Stays on", .on, "Awake while it records")],
                chosen: settings.screen) { model.setScreen($0) }
            Self.row("Spoken lines", id: "spoken",
                cells: [("Ask first", Settings.Spoken.ask, "It asks, you tap Say out loud"),
                        // (F63, spec row 107) A card's SAY OUT LOUD is there at NEVER too: only its own asks stop.
                        ("Never", .never, "It never asks to speak")],
                chosen: settings.spoken, help: inTalk ? "In a talk: never, until END" : nil) { model.setSpoken($0) }
        }
    }

    /// (Dec 6) Cards, Vertical or Sideways: New card settings' first row (it was the Menu's until Atin's second round).
    static func cardsRow(_ settings: Settings) -> some View {
        row("Cards", id: "cards",
            cells: [("Vertical", Settings.Cards.vertical, "Newest on top, earlier below"),
                    ("Sideways", .sideways, "One at a time, newest first")],
            chosen: settings.cards) { settings.cards = $0 }
    }

    /// One setting's row (*(w18)* NEW CARDS' too): `width` is each cell's (88; 72 for a row of three). *(w20)* `help`
    /// in place of the chosen cell's line.
    static func row<Value: RawRepresentable & Equatable>(
        _ name: String, id: String, cells: [(String, Value, String)], chosen: Value, width: CGFloat = 88,
        help: String? = nil, pick: @escaping (Value) -> Void
    ) -> some View where Value.RawValue == String {
        HStack(spacing: 12) {
            label(name, id: id, help: help ?? cells.first { $0.1 == chosen }?.2 ?? "")
                .frame(maxWidth: .infinity, alignment: .leading)
            segments(id: id, cells: cells, chosen: chosen, width: width, pick: pick)
        }
        .frame(height: 58)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    /// *(w19)* A row whose cells go under its name and line, as one strip the row's width in equal shares, 106 pt in
    /// all: four cells of 72 beside a name leave it under 50 pt at 375 pt (NEW CARDS' Deeper cards).
    static func stackedRow<Value: RawRepresentable & Equatable>(
        _ name: String, id: String, cells: [(String, Value, String)], chosen: Value, pick: @escaping (Value) -> Void
    ) -> some View where Value.RawValue == String {
        VStack(alignment: .leading, spacing: 6) {
            label(name, id: id, help: cells.first { $0.1 == chosen }?.2 ?? "")
            segments(id: id, cells: cells, chosen: chosen, width: nil, pick: pick)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .frame(height: 106)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }

    /// A row's name, and the line that says what the chosen cell does.
    private static func label(_ name: String, id: String, help: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(name)
                .font(Theme.sans(17, .medium))
                .foregroundStyle(Theme.text)
                .lineLimit(1)
            Text(help)
                .font(Theme.sans(13))
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .truncationMode(.tail)
                .frame(height: 17)
                .accessibilityIdentifier("setting.\(id).help")
        }
    }

    /// A row's cells, each `width` wide, or *(w19)* (nil) an equal share of the row's width.
    private static func segments<Value: RawRepresentable & Equatable>(
        id: String, cells: [(String, Value, String)], chosen: Value, width: CGFloat?, pick: @escaping (Value) -> Void
    ) -> some View where Value.RawValue == String {
        HStack(spacing: 0) {
            ForEach(Array(cells.enumerated()), id: \.offset) { index, cell in
                let on = cell.1 == chosen
                Button { pick(cell.1) } label: {
                    Group {
                        let text = Text(cell.0.uppercased())
                            .font(Theme.mono(12, .semibold))
                            .tracking(0.72)
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                        if let width {
                            text.frame(width: width, height: 44)
                        } else {
                            text.frame(minWidth: 0, maxWidth: .infinity, minHeight: 44, maxHeight: 44)
                        }
                    }
                    .foregroundStyle(on ? Theme.invFg : Theme.text)
                    .background(on ? Theme.invBg : Color.clear)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .overlay(alignment: .leading) {
                    if index > 0 { Rectangle().fill(Theme.edge).frame(width: 1) }
                }
                .accessibilityLabel(cell.0)
                .accessibilityValue(on ? "on" : "off")
                .accessibilityIdentifier("setting.\(id).\(cell.1.rawValue)")
            }
        }
        .padding(1)
        .frame(height: 46)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
    }
}

/// (Dec 6) A Menu tile's face: a square with a soft outline, an icon, its name in small mono caps and a small value
/// under it (its line is kept when there is none, so the four stand level).
struct MenuTile: View {
    let icon: String
    let name: String
    var value = ""

    var body: some View {
        Color.clear
            .aspectRatio(1, contentMode: .fit)
            .overlay {
                VStack(spacing: 6) {
                    Image(systemName: icon)
                        .font(.system(size: 22, weight: .medium))
                        .foregroundStyle(Theme.text)
                        .frame(height: 26)
                    Text(name.uppercased())
                        .font(Theme.mono(10, .semibold))
                        .tracking(0.6)
                        .foregroundStyle(Theme.text)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                    Text(value.isEmpty ? " " : value.uppercased())
                        .font(Theme.mono(10))
                        .tracking(0.6)
                        .monospacedDigit()
                        .foregroundStyle(Theme.text2)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                }
                .padding(.horizontal, 4)
            }
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .contentShape(Rectangle())
    }
}

/// (w13) The Menu's last line, 24 pt: `FAMILIAR 0.8 (1) · GREGOROVICH` at the left, `ATLAS :8795 · LINK LIVE` at the
/// right (without the link on the start screen: there is no session). `menu.version`: label as shown.
struct LastLine: View {
    let model: AppModel
    let live: Bool

    /// *(w22 C2)* 20 pt for 10-pt words; 24 until the Menu's guest row needed 4 of them.
    static let height: CGFloat = 20

    var body: some View {
        let left = "\(model.build) · \(model.agent.displayName)".uppercased()
        let right = (live ? "\(model.serverShort) · \(MenuView.linkWords(model.link))" : model.serverShort).uppercased()
        HStack {
            Text(left)
                .accessibilityLabel(left)
                .accessibilityIdentifier("menu.version")
            Spacer(minLength: 8)
            Text(right)
                .accessibilityLabel(right)
                .accessibilityIdentifier("menu.server")
        }
        .font(Theme.mono(10))
        .tracking(0.6)
        .foregroundStyle(Theme.text2)
        .lineLimit(1)
        .frame(height: Self.height)
        .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }
}

/// *(w16, F65)* Today's total, named (Atin, Dec 3, 1:53 PM: "I don't know what that time indicates"), in the line under
/// END SESSION while no other session records: `RECORDED TODAY 1:12:48`, every session's time on the record this
/// local day with this one in it, following the count while the Menu is open and drawn again at midnight. Not on the
/// start screen's Menu. `record.today`: label `Recorded today <as shown>`, value the whole seconds.
struct RecordedTodayLine: View {
    let model: AppModel
    /// The moment the day last turned while the line was up (it then reads the new day's).
    @State private var dayTurned = Date()

    var body: some View {
        let seconds = model.recorded.seconds(at: max(dayTurned, Date()))
        let shown = Clock.duration(seconds)
        Text("RECORDED TODAY \(shown)")
            .font(Theme.mono(12, .bold))
            .tracking(0.72)
            .monospacedDigit()
            .lineLimit(1)
            .foregroundStyle(Theme.text2)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Recorded today \(shown)")
            .accessibilityValue(String(Int(max(0, seconds))))
            .accessibilityIdentifier("record.today")
            .task { await followDay() }
    }

    private func followDay() async {
        while !Task.isCancelled {
            let calendar = Calendar.current
            guard let midnight = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: Date())) else {
                return
            }
            try? await Task.sleep(for: .seconds(max(1, midnight.timeIntervalSinceNow + 0.5)))
            if Task.isCancelled { return }
            dayTurned = Date()
        }
    }
}

/// *(w18)* NEW CARDS, in the Menu's place (its link row `newcards.open`, `← MENU` back): three settings kept on the
/// phone, drawn as the Menu's. Vibrate ON or OFF (`setting.buzz.<value>`): a buzz for each new card, at most one every
/// 10 s, the phone locked in his pocket included (`CardBuzz`). How many FEWER, NORMAL or MORE
/// (`setting.volume.<value>`): sent to the session's server at once and on every link (`prefs` `cards`), and the server
/// makes fewer or more cards from it. *(w19)* Deeper cards OFF, FEWER, NORMAL or MORE (`setting.deep.<value>`, its
/// cells under its name: `SettingRows.stackedRow`): how often the deeper look's stronger model looks, sent beside it
/// (`prefs` `deep`). A line under them says so. `newcards.view` is the sheet; its bar reads NEW CARDS. *(w20)* How many
/// and Deeper cards are the live mode's levers, the Mixer's Quick cards and Deeper cards: a tap in either place is the
/// same change.
struct NewCardsView: View {
    let model: AppModel

    var body: some View {
        let settings = model.settings
        let live = model.liveLevers
        VStack(spacing: 0) {
            SettingRows.cardsRow(settings)                          // (Dec 6) from the Menu
            SettingRows.row("Vibrate", id: "buzz",
                            cells: [("On", Settings.Buzz.on, "A buzz for each new card"),
                                    ("Off", .off, "New cards come silently")],
                            chosen: settings.buzz) { model.setBuzz($0) }
            SettingRows.row("How many", id: "volume",
                            cells: [("Fewer", Settings.Volume.fewer, "Only the strongest"),
                                    ("Normal", .normal, "The usual amount"),
                                    ("More", .more, "Anything worth a look")],
                            chosen: live.cards, width: 72) { model.setVolume($0) }
            SettingRows.stackedRow("Deeper cards", id: "deep",
                                   cells: [("Off", Settings.Deep.off, "Only the quick cards"),
                                           ("Fewer", .fewer, "The stronger model, less often"),
                                           ("Normal", .normal, "The stronger model's cards"),
                                           ("More", .more, "The stronger model, more often")],
                                   chosen: live.deep) { model.setDeep($0) }
            Text("At most one buzz every \(Int(CardBuzz.every)) s, with the phone locked too. How many and Deeper "
                 + "cards (how often the stronger model looks) go to the server at once.")
                .font(Theme.sans(13))
                .foregroundStyle(Theme.text2)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.top, 12)
                .accessibilityIdentifier("newcards.note")
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    /// The link row's value: `VIBRATE · NORMAL · DEEP NORMAL`, `SILENT · MORE · DEEP OFF` (*(w20)* the live mode's).
    static func summary(_ model: AppModel) -> String {
        let live = model.liveLevers
        return "\(model.settings.buzz == .on ? "Vibrate" : "Silent") · \(live.cards.rawValue) · deep \(live.deep.rawValue)"
    }
}
