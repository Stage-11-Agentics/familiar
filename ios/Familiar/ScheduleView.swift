import SwiftUI
import UIKit

// (w16) The Schedule (W12 Settings' spec, *Schedule*, rows 70 and 71; the design keeper's layout of Dec 3): the
// programme the phone keeps, from the Menu, live or on the start screen. A view in the Menu's sheet over the whole
// screen (`MenuSheet`): its bar (56: `← MENU`, the recording key, `SCHEDULE · FRI` or `↑ UPDATED` in its place), the
// days (52), one list in zones (the rest). Every height is fixed and every place kept, so nothing moves under his
// thumb; the list is drawn at a moment and held until it is drawn again (`ScheduleScreen`).

/// The Menu's Schedule row, its first link (and the start screen's one): `Schedule`, its value, `OPEN →`. 48 pt, as the
/// Menu's other link rows. `schedule.open`: label `Schedule`, value as shown. While the row is on screen its value is
/// read again by the clock at each moment it can change (a start, an end, midnight on the conference's clock); nothing
/// runs while it is not.
struct ScheduleDoor: View {
    let model: AppModel
    /// (Dec 6) A square tile in the live Menu's first row; false: a link row, as on the start screen's Menu.
    var tile = false

    /// When the clock last read the value again (`follow`).
    @State private var read = Date.distantPast

    var body: some View {
        let _ = read
        let value = model.scheduleDoor
        Button { model.openSchedule() } label: {
            if tile {
                MenuTile(icon: "calendar", name: "Schedule")
            } else {
            HStack(spacing: 12) {
                Text("Schedule").font(Theme.sans(17, .medium)).foregroundStyle(Theme.text)
                // (Dec 6) An icon where `NEXT 10 AM` was (Atin: "There's no value there"); the words stay the row's
                // accessibility value.
                Image(systemName: "calendar")
                    .font(.system(size: 16, weight: .medium))
                    .foregroundStyle(Theme.text2)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                    .accessibilityHidden(true)
                Text("OPEN →").font(Theme.mono(12, .semibold)).tracking(0.72).foregroundStyle(Theme.text)
            }
            .frame(height: 48)
            .contentShape(Rectangle())
            }
        }
        .buttonStyle(PressDim())
        .overlay(alignment: .bottom) { if !tile { Rectangle().fill(Theme.ruleSoft).frame(height: 1) } }
        .accessibilityLabel("Schedule")
        .accessibilityValue(value)
        .accessibilityIdentifier("schedule.open")
        .task(id: model.schedule.version) { await follow() }
    }

    /// Wakes at each moment the value can change (`ScheduleBoard.doorChange`), at most 30 s at a time, and has it
    /// read again. Ends with the row (the Menu closed, the Schedule in its place) and after the last session's end.
    private func follow() async {
        while let next = ScheduleBoard.doorChange(model.schedule.programme, after: TalkClock.now()) {
            let wait = min(30, max(0, next.timeIntervalSince(TalkClock.now())) + 0.05)
            try? await Task.sleep(for: .seconds(wait), tolerance: .milliseconds(50))
            if Task.isCancelled { return }
            if TalkClock.now() >= next { read = TalkClock.now() }
        }
    }
}

/// The Schedule under the Menu's sheet's bar: the days and the list, or the empty state. A speaker's page opens over
/// the whole sheet (`SchedulePage`) and its ✕ CLOSE comes back to the list where it was.
struct ScheduleSheet: View {
    let model: AppModel

    static let daysHeight: CGFloat = 52

    var body: some View {
        let screen = model.scheduleView
        VStack(spacing: 0) {
            if let programme = screen.drawn, let board = screen.board, !programme.isEmpty {
                ScheduleDays(model: model, programme: programme, shown: board.day)
                ScheduleList(model: model, programme: programme, board: board)
            } else {
                empty
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
    }

    /// The sheet's bar's right label: `SCHEDULE · FRI`, the day shown (`schedule.label`). While a newer programme is
    /// held than the one drawn, `↑ UPDATED` takes its place (the design keeper, Dec 3, 2:03 PM), so it lies over no row
    /// however far the list is scrolled: its right end at the label's, centred on the bar, the bar's whole height (56)
    /// to touch, its look as it was over the list (mono 11 bold, ink on the surface, a 1 pt ink stroke, 24 high). A tap
    /// draws the newer programme from the resting place and the label is back. STOP keeps this place while a line is
    /// said (`MenuSheet`); the key waits for it.
    @ViewBuilder
    static func label(_ model: AppModel) -> some View {
        if model.scheduleView.updated(model.schedule.programme) {
            Button {
                model.scheduleView.redraw(model.schedule.programme, now: TalkClock.now())
            } label: {
                Text("↑ UPDATED")
                    .font(Theme.mono(11, .bold))
                    .tracking(0.66)
                    .foregroundStyle(Theme.ink)
                    .padding(.horizontal, 10)
                    .frame(height: 24)
                    .background(Theme.surface)
                    .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
                    .frame(height: 56)                              // the bar's height, to touch
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Updated")
            .accessibilityIdentifier("schedule.updated")
        } else {
            let label = model.scheduleView.board.map { "Schedule · \(ScheduleBoard.dayWords($0.day, "EEE"))" } ?? "Schedule"
            Caption(label, size: 11, color: Theme.text2)
                .accessibilityLabel(label.uppercased())
                .accessibilityIdentifier("schedule.label")
        }
    }

    /// No programme on the phone yet: no days, two lines. The link being down changes nothing here.
    private var empty: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("NO SCHEDULE ON THIS PHONE YET")
                .font(Theme.mono(12, .bold))
                .tracking(0.72)
                .foregroundStyle(Theme.text)
            Text("It arrives the next time the phone reaches Atlas.")
                .font(Theme.sans(13))
                .foregroundStyle(Theme.text2)
        }
        .padding(.horizontal, 12)
        .padding(.top, 18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("schedule.empty")
    }
}

/// A person's page opened from the Schedule, over the whole sheet: label PERSON, no rating keys, the keyboard down;
/// the box in a live session only (a line that belongs to no card, CHAT's path). Nothing when none is open.
struct SchedulePage: View {
    let model: AppModel

    var body: some View {
        let screen = model.scheduleView
        if let slug = screen.page, let card = model.programmeCard(slug) {
            CardPage(key: card.id, model: model, close: { screen.page = nil }, given: card)
        }
    }
}

/// One cell per day of the programme, of equal widths, in the settings' frame (46 high, cells 44, the chosen cell
/// white): `FRI 4`, with the 8 pt accent square before today's. `schedule.day.<date>`: label the day's name, value `on`
/// for the day shown. The square is a fact about the clock, not the list (the design keeper, Dec 3, 2:03 PM): read
/// again at each tick of the list's clock, it moves at midnight on the conference's clock while the day shown and the
/// list stay as drawn. `schedule.days`: the band, value the day whose cell carries the square.
struct ScheduleDays: View {
    let model: AppModel
    let programme: Programme
    let shown: String

    var body: some View {
        // Drawn again at each tick of the list's clock (`ScheduleList.follow`, which wakes at midnight too).
        let _ = model.scheduleView.counted
        let today = ScheduleBoard.date(of: TalkClock.now(), in: programme.timeZone)
        let marked = programme.days.contains(where: { $0.date == today }) ? today : ""
        HStack(spacing: 0) {
            ForEach(Array(programme.days.enumerated()), id: \.element.date) { index, day in
                let on = day.date == shown
                Button {
                    model.scheduleView.pick(day.date, model.schedule.programme, now: TalkClock.now())
                } label: {
                    HStack(spacing: 8) {
                        if day.date == today { Rectangle().fill(Theme.accent).frame(width: 8, height: 8) }
                        Text(ScheduleBoard.dayWords(day.date, "EEE d"))
                            .font(Theme.mono(12, .semibold))
                            .tracking(0.72)
                            .lineLimit(1)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, maxHeight: 44)
                    .foregroundStyle(on ? Theme.invFg : Theme.text)
                    .background(on ? Theme.invBg : Color.clear)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .overlay(alignment: .leading) {
                    if index > 0 { Rectangle().fill(Theme.edge).frame(width: 1) }
                }
                .accessibilityLabel(day.name.isEmpty ? day.date : day.name)
                .accessibilityValue(on ? "on" : "off")
                .accessibilityIdentifier("schedule.day.\(day.date)")
            }
        }
        // The band: value the day whose cell carries today's square (empty when today is none of them).
        .accessibilityElement(children: .contain)
        .accessibilityValue(marked)
        .accessibilityIdentifier("schedule.days")
        .padding(1)
        .frame(height: 46)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
        .padding(.horizontal, 12)
        .frame(height: ScheduleSheet.daysHeight)
    }
}

/// The day's list, in zones, scrolling. It rests with NOW at the top (NEXT when nothing is on; another day from the
/// top); EARLIER is one drag above. Countdowns tick on the minute in place; a programme that arrives while it is open is
/// not drawn in: `↑ UPDATED`, in the bar's label place (`ScheduleSheet.label`), draws it again. Its last line says how
/// old the copy is.
struct ScheduleList: View {
    let model: AppModel
    let programme: Programme
    let board: ScheduleBoard

    @State private var width: CGFloat = 378
    @State private var height: CGFloat = 670

    static let captionHeight: CGFloat = 30
    static let rowHeight: CGFloat = 76
    static let footerHeight: CGFloat = 32

    var body: some View {
        let screen = model.scheduleView
        // Drawn again at each tick of the minute (`follow`), and read by the clock then: countdowns change in place.
        let _ = screen.counted
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    ScheduleListBody(model: model, programme: programme, board: board, now: TalkClock.now(),
                                     width: width - 24)
                    // Room under a short list, so it can rest with its zone at the top.
                    Color.clear.frame(height: filler)
                }
                .padding(.horizontal, 12)
            }
            .onGeometryChange(for: CGSize.self) { $0.size } action: {
                width = $0.width
                height = $0.height
            }
            .onAppear { rest(reader) }
            .onChange(of: screen.redraws) { rest(reader) }
            .onChange(of: screen.tops) { reader.scrollTo("schedule.top", anchor: .top) }
        }
        .task(id: "\(board.version)/\(board.day)/\(screen.redraws)") { await follow() }
    }

    /// The zone the list rests on, at its top (the list's top on another day).
    private func rest(_ reader: ScrollViewProxy) {
        let target = board.rest.map { "zone." + $0.rawValue } ?? "schedule.top"
        reader.scrollTo(target, anchor: .top)
        // Once more after the first layout: a list drawn this frame may not have its rows measured yet.
        Task { @MainActor in
            await Task.yield()
            reader.scrollTo(target, anchor: .top)
        }
    }

    /// Where the resting zone's caption lies in the list, from its top: the probes' measure of the resting place.
    static func restOffset(_ board: ScheduleBoard) -> CGFloat {
        guard let rest = board.rest, let at = board.zones.firstIndex(where: { $0.kind == rest }) else { return 0 }
        return board.zones[..<at].reduce(0) { $0 + captionHeight + CGFloat($1.rows.count) * rowHeight }
    }

    /// What lies from the resting zone to the end of the list is at least the list's height.
    private var filler: CGFloat {
        guard let rest = board.rest, let at = board.zones.firstIndex(where: { $0.kind == rest }) else { return 0 }
        let below = board.zones[at...].reduce(Self.footerHeight) {
            $0 + Self.captionHeight + CGFloat($1.rows.count) * Self.rowHeight
        }
        return max(0, height - below)
    }

    /// Wakes at each moment a countdown, a start or an end changes (`TalkTime.nextChange`) and at midnight, both on the
    /// conference's clock (today's square moves then), at most 30 s at a time.
    private func follow() async {
        let talks = board.rows.map(\.talk)
        let zone = programme.timeZone
        while let next = TalkTime.nextChange(talks, after: TalkClock.now(), zone: zone)
                ?? ScheduleBoard.midnight(after: TalkClock.now(), in: zone) {
            let wait = min(30, max(0, next.timeIntervalSince(TalkClock.now())) + 0.05)
            try? await Task.sleep(for: .seconds(wait), tolerance: .milliseconds(50))
            if Task.isCancelled { return }
            if TalkClock.now() >= next { model.scheduleView.tick() }
        }
    }
}

/// The list's content at one moment: the top's mark, each zone's caption and rows, the last line. Every height fixed:
/// a caption 30, a row 76, the last line 32. (Its own view so a probe can read its rows: a scroll view's content is
/// out of a hostless bundle's accessibility tree.)
struct ScheduleListBody: View {
    let model: AppModel
    let programme: Programme
    let board: ScheduleBoard
    let now: Date
    /// A row's width, for how many names fit on its third line.
    let width: CGFloat

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Color.clear.frame(height: 0).id("schedule.top")
            ForEach(board.zones) { zone in
                caption(zone).id("zone." + zone.kind.rawValue)
                ForEach(zone.rows) { session in
                    ScheduleRow(model: model, programme: programme, session: session,
                                state: board.state(of: session, in: zone), now: now, width: width)
                }
            }
            footer
        }
    }

    /// The zone's caption (30 pt): a lettered box, its words, a rule to the edge. EARLIER has no letter and is dim.
    private func caption(_ zone: ScheduleBoard.Zone) -> some View {
        let words = board.caption(zone, now: now)
        let dim = zone.kind == .earlier
        return HStack(spacing: 8) {
            if let letter = zone.letter {
                Text(letter)
                    .font(Theme.mono(10, .semibold))
                    .foregroundStyle(Theme.text)
                    .frame(width: 16, height: 16)
                    .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
            }
            Caption(words, color: dim ? Theme.dim : Theme.text2)
                .lineLimit(1)
                .fixedSize()
            Rectangle().fill(Theme.edge).frame(height: 1)
        }
        .frame(height: ScheduleList.captionHeight)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(([zone.letter].compactMap { $0 } + [words]).joined(separator: " · "))
        .accessibilityValue("\(zone.rows.count)")
        .accessibilityIdentifier("schedule.zone.\(zone.kind.rawValue)")
    }

    /// `AS OF WED 10:57 PM · 57 SESSIONS`, 32 pt, mono 10.5, dim.
    private var footer: some View {
        let words = ScheduleBoard.asOf(programme, storedAt: model.schedule.storedAt, zone: programme.timeZone)
        return Text(words)
            .font(Theme.mono(10.5))
            .tracking(0.63)
            .foregroundStyle(Theme.dim)
            .lineLimit(1)
            .frame(maxWidth: .infinity, minHeight: ScheduleList.footerHeight, maxHeight: ScheduleList.footerHeight,
                   alignment: .leading)
            .accessibilityLabel(words)
            .accessibilityIdentifier("schedule.asof")
    }
}

/// A row, 76 pt, three lines (the Voices row's measure). When and where, in mono capitals: the time on the
/// conference's clock in its space of 154 (it holds `11:30 AM–12:30 PM`), so the stage starts at one x on every row; the countdown
/// at the right in its space of 100, mono 11: `NOW` in the accent and bold, `ENDED` dim, the others in the second
/// colour (the keeper's second mail, Dec 3, 10:46 AM: no square before a row that is on). The title (the topic when
/// there is one), with `›` when it is only the one speaker's name and opens their page. Who: whole names only, each
/// with `›` when it opens a page, 16 pt apart, and the count of those that do not fit at the right end, `+2` (the
/// simpler form the keeper named: no sideways move). A tap on the count shows the names that did not fit, in the
/// same line; on the last of them the count reads `←`, and a tap there shows the first again. Ended: dim. A row with
/// exactly one person opens their page from anywhere on it; with several, only from a name (the name's width, 44 pt
/// high); with nobody, nothing.
///
/// `schedule.row.<id>`: label the title, value the zone it was drawn in (`now`, `next`, `later`, `ended`);
/// `schedule.row.<id>.countdown`: label as shown; `schedule.row.<id>.person.<slug>`: what opens that person's page;
/// `schedule.row.<id>.more`: the count, label `2 more`, or `first names` where it reads `←`.
///
/// *(w16)* My day (the design keeper, Dec 3, 2:08 PM): while the rows draw boxes (`MyDayStore.boxes` at the list's
/// last draw, `ScheduleScreen.boxed`: held while it is open, the keeper's 3:12 PM), the right 44 pt
/// of the row is the box's column, its touch the row's whole height, over the row's own; line 1 is as it was (the
/// countdown's right end at the row's), and the title and the names end 8 pt before the column. The box: a 24 pt
/// square centred on lines 2 and 3, a 1 pt line in the second colour, filled white with a check when picked; it turns
/// at the tap. Ended: dim with the row, and no tap. A row the server cannot pick (To be announced): the column empty.
/// `schedule.row.<id>.pick`: a button, label `My day, <title>`, value `picked` or `not picked`.
struct ScheduleRow: View {
    let model: AppModel
    let programme: Programme
    let session: ProgrammeSession
    let state: String
    let now: Date
    /// The row's width, for how many names fit on its third line.
    let width: CGFloat

    /// The time's column: `11:30 AM–12:30 PM` (a span across noon, the longest) ends two characters short of the
    /// stage, which starts 166 pt in on every row (the design keeper, Thu Dec 3).
    static let timeSpace: CGFloat = 154
    static let countdownSpace: CGFloat = 100
    static let nameFont = UIFont.systemFont(ofSize: 15)
    static let countFont = UIFont.monospacedSystemFont(ofSize: 12, weight: .medium)
    static let nameGap: CGFloat = 16
    /// (w16) My day: the box's column, the gap the title and the names keep before it, the box's side, and its top
    /// (centred on lines 2 and 3, which lie from 28 to 72).
    static let boxColumn: CGFloat = 44
    static let boxGap: CGFloat = 8
    static let boxSide: CGFloat = 24
    static let boxTop: CGFloat = 38

    var body: some View {
        let on = session.isOn(at: now)
        let over = session.isOver(at: now)
        let ink = over ? Theme.dim : Theme.ink
        let names = session.named
        let pages = session.speakers.filter { opens($0) }
        // Exactly one person on the session, with a page: the whole row is the way to it.
        let whole: ProgrammeName? = session.speakers.count == 1 ? pages.first : nil
        let countdown = TalkTime.countdown(session.talk, now: now).uppercased()
        // (w16) My day: the box's column while the rows draw boxes; line 1 as it was, the title and the names end
        // 8 pt before the column. Whether they do is the list's as drawn, held while it is open.
        let boxes = model.scheduleView.boxed
        let column = boxes ? Self.boxColumn + Self.boxGap : 0
        ZStack(alignment: .topLeading) {
            if let whole, let slug = whole.slug {
                Button { model.openProgrammePerson(slug) } label: {
                    Color.clear.frame(maxWidth: .infinity, maxHeight: .infinity).contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .padding(.trailing, boxes ? Self.boxColumn : 0)        // the box's column is its own
                .accessibilityLabel(whole.name)
                .accessibilityIdentifier("schedule.row.\(session.id).person.\(slug)")
            }
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 0) {
                    Text(ScheduleBoard.span(session, zone: programme.timeZone))
                        .lineLimit(1)
                        .frame(width: Self.timeSpace, alignment: .leading)
                    Text(session.stageWords)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text(countdown)
                        .font(Theme.mono(11, on && !over ? .bold : .medium))
                        .tracking(0.66)
                        .foregroundStyle(over ? Theme.dim : on ? Theme.accent : Theme.text2)
                        .lineLimit(1)
                        .frame(width: Self.countdownSpace, alignment: .trailing)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(countdown)
                    .accessibilityValue(over ? "ended" : on ? "now" : "upcoming")
                    .accessibilityIdentifier("schedule.row.\(session.id).countdown")
                }
                .font(Theme.mono(12, .bold))
                .tracking(0.72)
                .foregroundStyle(ink)
                .frame(height: 18)
                Text(names.isEmpty && whole != nil ? "\(session.headline) ›" : session.headline)
                    .font(Theme.sans(17, .medium))
                    .foregroundStyle(ink)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(maxWidth: .infinity, minHeight: 22, maxHeight: 22, alignment: .leading)
                    .padding(.trailing, column)
                // The third line's place, kept when it is empty.
                Color.clear.frame(height: 20)
            }
            .padding(.top, 8)
            .allowsHitTesting(false)
            who(names, whole: whole != nil, dim: over, column: column)
            if boxes { box(over: over) }
        }
        .frame(maxWidth: .infinity, minHeight: 76, maxHeight: 76, alignment: .topLeading)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(session.title)
        .accessibilityValue(state)
        .accessibilityIdentifier("schedule.row.\(session.id)")
    }

    /// Whether a name opens a page: the people file has them and the programme carries their person.
    private func opens(_ name: ProgrammeName) -> Bool {
        name.slug.map { programme.speaker($0) != nil } ?? false
    }

    /// The third line, at the row's foot: each name a key 44 pt high (the row's lower part), or plain text where the
    /// whole row opens the one page or the name opens none; the names that do not fit counted. *(w16)* With the box's
    /// column, it ends `column` short of the row's right end, the count's key included.
    private func who(_ names: [ProgrammeName], whole: Bool, dim: Bool, column: CGFloat) -> some View {
        // The count is a key (the design keeper's item 13): `+2` turns the line to the names that did not fit, and
        // on the last of them it reads `←`, back to the first. The row keeps its height and its place.
        let from = min(model.scheduleView.turned[session.id] ?? 0, max(names.count - 1, 0))
        let rest = Array(names.dropFirst(from))
        let shown = Self.fit(rest.map { label($0) }, width: width - column, back: from > 0)
        let left = rest.count - shown
        let count: String = left > 0 ? "+\(left)" : "←"
        let says: String = left > 0 ? "\(left) more" : "first names"
        // The gaps are each view's own (no spacing around the spacer), so the line is as wide as `fit` counted.
        return HStack(alignment: .bottom, spacing: 0) {
            ForEach(Array(rest.prefix(shown).enumerated()), id: \.offset) { index, name in
                Group {
                    if !whole, opens(name), let slug = name.slug {
                        Button { model.openProgrammePerson(slug) } label: {
                            nameText(name, dim: dim)
                                .padding(.bottom, 5)
                                .frame(height: 44, alignment: .bottom)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(PressDim())
                        .accessibilityLabel(name.name)
                        .accessibilityIdentifier("schedule.row.\(session.id).person.\(slug)")
                    } else {
                        nameText(name, dim: dim)
                            .padding(.bottom, 5)
                            .allowsHitTesting(false)
                            .accessibilityHidden(whole)
                    }
                }
                .padding(.leading, index == 0 ? 0 : Self.nameGap)
            }
            if left > 0 || from > 0 {
                Spacer(minLength: 0)
                Button { model.scheduleView.turn(session.id, to: left > 0 ? from + shown : 0) } label: {
                    Text(count)
                        .font(Theme.mono(12))
                        .foregroundStyle(dim ? Theme.dim : Theme.text2)
                        .padding(.bottom, 6)
                        .padding(.leading, Self.nameGap)
                        .frame(height: 44, alignment: .bottom)
                        // Its touch reaches the list's margin, or with the box's column only to the column's edge.
                        .contentShape(CountKey(reach: column > 0 ? Self.boxGap : 12))
                }
                .buttonStyle(PressDim())
                .accessibilityLabel(says)
                .accessibilityIdentifier("schedule.row.\(session.id).more")
            }
        }
        .padding(.trailing, column)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
    }

    /// *(w16)* The My day box in the row's right 44 pt, the row's whole height to touch, over the row's own key: a 24
    /// pt square centred on lines 2 and 3, a 1 pt line in the second colour, filled white (a chosen key's white) with
    /// a check in the surface's colour when picked; no accent anywhere. It turns at the tap. On an ended row it shows
    /// as it stands, dim, and takes no tap. A row the server cannot pick (To be announced) has the column empty.
    @ViewBuilder
    private func box(over: Bool) -> some View {
        if MyDayStore.pickable(session) {
            let picked = model.myDay.picked.contains(session.id)
            Button { model.tapMyDay(session.id) } label: {
                ZStack {
                    if picked {
                        Rectangle().fill(over ? Theme.dim : Theme.invBg)
                        Image(systemName: "checkmark")
                            .font(.system(size: 13, weight: .bold))
                            .foregroundStyle(Theme.invFg)
                    } else {
                        Rectangle().strokeBorder(over ? Theme.dim : Theme.text2, lineWidth: 1)
                    }
                }
                .frame(width: Self.boxSide, height: Self.boxSide)
                .padding(.top, Self.boxTop)
                .frame(width: Self.boxColumn, height: 76, alignment: .top)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .disabled(over)
            .accessibilityLabel("My day, \(session.title)")
            .accessibilityValue(picked ? "picked" : "not picked")
            .accessibilityIdentifier("schedule.row.\(session.id).pick")
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
        }
    }

    private func label(_ name: ProgrammeName) -> String { opens(name) ? "\(name.name) ›" : name.name }

    private func nameText(_ name: ProgrammeName, dim: Bool) -> some View {
        Text(label(name))
            .font(Theme.sans(15))
            .foregroundStyle(dim ? Theme.dim : Theme.ink)
            .lineLimit(1)
            .truncationMode(.tail)
            .layoutPriority(1)
    }

    /// How many of `names` fit whole on one line of `width`, 16 pt apart, with the count of the rest (`+2`, mono 12)
    /// at its right end, or with `←` there when the line is turned (`back`) and these are the last. At least one is
    /// shown (cut only when it alone is wider than the line).
    static func fit(_ names: [String], width: CGFloat, back: Bool = false) -> Int {
        func measure(_ text: String, _ font: UIFont) -> CGFloat {
            ceil((text as NSString).size(withAttributes: [.font: font]).width)
        }
        let widths = names.map { measure($0, nameFont) }
        for count in stride(from: names.count, through: 1, by: -1) {
            var total = widths[..<count].reduce(0, +) + nameGap * CGFloat(count - 1)
            if count < names.count {
                total += nameGap + measure("+\(names.count - count)", countFont)
            } else if back {
                total += nameGap + measure("←", countFont)
            }
            if total <= width { return count }
        }
        return min(1, names.count)
    }
}

/// Where a row's count takes a touch: its own space and the list's 12 pt margin to its right (*(w16)* with the My day
/// box's column, only the 8 pt to the column's edge: `reach`), and at least 44 pt wide (a `←` alone is 7), so the line
/// is drawn as it was while a thumb finds the key.
private struct CountKey: Shape {
    let reach: CGFloat

    nonisolated func path(in rect: CGRect) -> Path {
        let width = max(rect.width + reach, 44)
        return Path(CGRect(x: rect.maxX + reach - width, y: rect.minY, width: width, height: rect.height))
    }
}
