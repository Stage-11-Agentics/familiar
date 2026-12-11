import SafariServices
import SwiftUI
import UIKit

/// (w12) A card's whole body, one view that stands on its own: inside `FullCard`, or inline in a scrolling feed of
/// cards. Its links open in a Safari view over everything, and a named work's panel comes up as a sheet, so neither
/// depends on where the body sits.
///
/// A person (Atin, Dec 2: "clear links to their Twitter and maybe core website or core pages ... at the top of the
/// page, just quick buttons ... move asks down and move lately up and click clickable links for everything"): the photo
/// large, the name, whether they are coming, how the conference lists them and when they next speak with its
/// countdown; a key for each of their links (their conference profile and talk pages first); who they are, what they
/// have been doing lately, their talks, their own words, the opening of their dossier (fetched from the server), what
/// to ask, every link written out, and the line that named them. Every link in the text opens in a Safari view over
/// the card (DONE returns to it); a named work with no link offers a web search or a question to the agent. Any other
/// card: its text, and what was said just before it. Sections with nothing to show are left out.
///
/// Every identifier here starts with `full.`.
struct CardBody: View {
    let card: Card
    let model: AppModel
    /// (w13) The card's key in the feed (an earlier session's: `<session>/<id>`); its id when nil.
    var key: String? = nil
    /// *(w16)* His key (SHARE MY CONTACT) at the keys' right end; none on a page from the start screen's Schedule (no
    /// session), its place kept.
    var myCard = true

    private var k: String { key ?? card.id }

    /// The photo loaded for this view when the card's own did not draw, and whether that failed too.
    @State private var loaded: UIImage?
    @State private var failed = false
    /// The moment talk times were last brought up to date (w12: each minute a countdown changes, each start and end).
    @State private var talkNow = TalkClock.now()
    /// The page open in the Safari view, the last page opened (for `full.web` in debug builds), and a page to open
    /// once the work panel has gone (two presentations cannot overlap).
    @State private var page: WebPage?
    @State private var lastPage = ""
    @State private var pending: URL?
    /// The named work tapped, whose panel offers Search and Ask; and why an ask did not go.
    @State private var work: NamedWork?
    @State private var notice = ""

    /// (w13) On the page the photo is a square of 96 beside the name (0.7: the full width, 300 high, over it): with
    /// the keyboard up the body has 280 pt.
    private static let photoSide: CGFloat = 96
    /// How many transcript lines before a card the full card shows.
    private static let linesBefore = 4
    /// Link keys at the top, in one row (w13); ten links at most (every link is also written out lower down).
    nonisolated static let keyGap: CGFloat = 8
    private static let keyHeight: CGFloat = 60
    private static let maxKeys = 10

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if let person = card.person {
                personContent(person)
            } else {
                cardContent
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .environment(\.openURL, OpenURLAction { url in follow(url) })
        .tint(Theme.ink)
        .fullScreenCover(item: $page) { page in
            SafariView(url: page.url) { self.page = nil }.ignoresSafeArea()
        }
        .sheet(item: $work, onDismiss: {
            if let url = pending {
                pending = nil
                show(url)
            }
        }) { item in
            workPanel(item.name)
                .presentationDetents([.height(300)])
                .presentationDragIndicator(.visible)
                .presentationBackground(Theme.chip)
        }
        #if DEBUG
        .background(alignment: .topLeading) {
            // The checks read the page the Safari view was last given (it draws out of process, unreadable to them).
            Rectangle().fill(Color.clear).frame(width: 1, height: 1)
                .accessibilityElement()
                .accessibilityLabel("Web")
                .accessibilityValue(lastPage)
                .accessibilityIdentifier("full.web")
        }
        #endif
        .task(id: card.id) { await followTalks() }
    }

    // MARK: a person

    @ViewBuilder
    private func personContent(_ person: Person) -> some View {
        let known = RichText.known(texts(person), talks: person.talks)
        let links = PersonLinks.of(person)
        HStack(alignment: .top, spacing: 14) {
            photo(person)
            header(person)
        }
        keys(links, person: person)
        // (w21) His notes on them, with NOTE, high on the page: his own words come before the file's.
        NotesSection(person: person, model: model)
        if !person.oneLine.isEmpty {
            section("Who") {
                rich(person.oneLine, known: known, size: 18).accessibilityIdentifier("full.one_line")
            }
        }
        if !person.lately.isEmpty {
            section("Lately") { rich(person.lately, known: known).accessibilityIdentifier("full.lately") }
        }
        if !person.talks.isEmpty {
            section("Talks") {
                ForEach(Array(person.talks.enumerated()), id: \.offset) { item in
                    talk(item.element, item.offset, known: known)
                }
            }
        }
        ownWords(person, known: known)
        dossier(person, known: known)
        if !person.openers.isEmpty {
            section("Ask") {
                ForEach(Array(person.openers.enumerated()), id: \.offset) { item in
                    rich(item.element, known: known).accessibilityIdentifier("full.opener.\(item.offset)")
                }
            }
        }
        linkList(links, handles: person.links.isEmpty ? person.handles : "")
        heard(person)
    }

    /// Everything of the person's that may hold a link, for the names linked elsewhere (`RichText.known`).
    private func texts(_ person: Person) -> [String] {
        var out = [person.oneLine, person.lately, person.xBio] + person.openers
        if let site = person.siteProfile { out += [site.line, site.about] }
        if case .shown(_, let paragraphs)? = model.dossiers[person.slug] { out += paragraphs }
        return out
    }

    /// The photo, 96 pt square beside the name: the card's own when it drew, else loaded again for this view. Its place
    /// is kept whatever comes of that, so nothing beside it moves while he reads.
    @ViewBuilder
    private func photo(_ person: Person) -> some View {
        if let url = card.photoURL {
            ZStack {
                Theme.field
                if let image = drawn ?? loaded {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                        .frame(width: Self.photoSide, height: Self.photoSide)
                        .clipped()
                        .accessibilityLabel(person.name)
                        .accessibilityIdentifier("full.photo")
                } else if failed {
                    Caption("No photo", size: 9, color: Theme.dim)
                }
            }
            .frame(width: Self.photoSide, height: Self.photoSide)
            .clipped()
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .task(id: missed) {
                guard missed, loaded == nil else { return }
                loaded = await AppModel.photo(at: url)
                failed = loaded == nil && !Task.isCancelled
            }
        }
    }

    /// The card's own photo failed, or took too long.
    private var missed: Bool {
        if case .none? = model.photos[k] { return true }
        return false
    }

    private var drawn: UIImage? {
        if case .drawn(let image)? = model.photos[k] { return image }
        return nil
    }

    /// Talk times read now: the last change the card was woken for, or later when it was drawn for another reason.
    private var now: Date { max(talkNow, TalkClock.now()) }

    /// The name, whether they are still coming, how the conference lists them, when they next speak and how long until
    /// then, and their track.
    private func header(_ person: Person) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(person.name)
                .font(Theme.sans(28, .medium))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("full.name")
            if let status = person.status {
                VStack(alignment: .leading, spacing: 4) {
                    Caption(status, size: 13, color: Theme.accent)
                        .accessibilityLabel(status)
                        .accessibilityIdentifier("full.status")
                    if !person.statusNote.isEmpty {
                        paragraph(person.statusNote, size: 15).accessibilityIdentifier("full.status_note")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(10)
                .overlay(Rectangle().stroke(Theme.accent, lineWidth: 1))
            }
            if !person.listedAs.isEmpty {
                paragraph(person.listedAs, color: Theme.text2).accessibilityIdentifier("full.listed_as")
            }
            if let line = TalkLine.of(person, at: now) {
                talkLine(line)
            }
            if !person.track.isEmpty {
                Text(person.track).font(Theme.mono(12)).foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    /// Wakes at each moment a talk time shown can change while the card is open (each minute of a countdown, a start,
    /// an end, midnight) and redraws them. It sleeps at most 30 s at a time with a tight tolerance: a long sleep may
    /// otherwise be woken seconds late.
    private func followTalks() async {
        guard let talks = card.person?.talks else { return }
        while let next = TalkTime.nextChange(talks, after: TalkClock.now()) {
            let wait = min(30, max(0, next.timeIntervalSince(TalkClock.now())) + 0.05)
            try? await Task.sleep(for: .seconds(wait), tolerance: .milliseconds(50))
            if Task.isCancelled { return }
            if TalkClock.now() >= next { talkNow = TalkClock.now() }
        }
    }

    /// (w12) A key for each link, the profile and talk pages first: an icon and its name. (w14) His own key last: his
    /// card as a code, for this person. (w13) One row, never two (Atin, Dec 3, 8:33 AM: "I want the icons across the
    /// top to be one row. Right now they merge across two rows"; W12 Settings, "A person's link keys: one row"): the
    /// links from the left, his key pinned at the right end, every key one width by the number of links (`keyWidth`).
    /// With seven links or more the links move sideways left of his key, cut at a 1 pt edge; the row starts at its
    /// left end each time the page opens, with no indicator.
    private func keys(_ links: [PersonLink], person: Person) -> some View {
        let shown = Array(links.prefix(Self.maxKeys))
        // The reader takes the page's width; its height is the row's, fixed.
        return GeometryReader { space in
            let row = Self.keyWidth(space.size.width, links: shown.count)
            HStack(spacing: Self.keyGap) {
                if row.sideways {
                    ScrollView(.horizontal) {
                        HStack(spacing: Self.keyGap) { linkKeys(shown, width: row.width) }
                    }
                    .scrollIndicators(.hidden)
                    // Keys keep their whole outline above, below and at the left; at the right the row is cut.
                    .scrollClipDisabled()
                    .mask(alignment: .leading) { Rectangle().padding(.vertical, -1).padding(.leading, -1) }
                    .overlay(alignment: .trailing) { Rectangle().fill(Theme.edge).frame(width: 1) }
                } else {
                    HStack(spacing: Self.keyGap) { linkKeys(shown, width: row.width) }
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                if myCard {
                    ShareContactKey(name: person.name) {
                        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil,
                                                        for: nil)
                        model.openLeave(with: person.name)
                    }
                    .frame(width: row.width)
                } else {
                    // (w16) No session to share from (a page from the start screen's Schedule): its place kept empty.
                    Color.clear.frame(width: row.width)
                }
            }
        }
        .frame(height: Self.keyHeight)
    }

    private func linkKeys(_ shown: [PersonLink], width: CGFloat) -> some View {
        ForEach(shown.indices, id: \.self) { index in key(shown, index).frame(width: width) }
    }

    /// (w13) Every key's width on a row `width` wide (370 on a 402-pt phone) with `links` links, and whether the links
    /// move sideways: up to four links, five places (67.6, his key in the fifth); five, six keys fill the row (55);
    /// six, seven keys (46); seven or more, or keys that would be under 46, 50 each, the links moving sideways in the
    /// room left of his key (312: five whole and 22 pt of the sixth).
    nonisolated static func keyWidth(_ width: CGFloat, links: Int) -> (width: CGFloat, sideways: Bool) {
        if links <= 6 {
            let places = CGFloat(max(5, links + 1))
            let each = (width - keyGap * (places - 1)) / places
            if each >= 46 - 0.01 { return (each, false) }
        }
        return (50, true)
    }

    /// One key: `Talk 1`, `Talk 2` when there are several talks.
    private func key(_ shown: [PersonLink], _ index: Int) -> some View {
        let link = shown[index]
        let talks = shown.filter { $0.kind == .schedule }.count
        let n = shown[..<index].filter { $0.kind == link.kind }.count + 1
        let title = link.kind == .schedule && talks > 1 ? "\(link.kind.title) \(n)" : link.kind.title
        return Button { show(link.url) } label: { LinkKey(kind: link.kind, title: title) }
            .buttonStyle(PressDim())
            .accessibilityLabel(title)
            .accessibilityHint(link.shown)
            .accessibilityValue(link.url.absoluteString)
            .accessibilityIdentifier("full.button.\(index)")
    }

    /// One talk: when, with its countdown in a space of its own; its title, which opens its page; what it is about.
    private func talk(_ talk: Talk, _ index: Int, known: [RichText.Known]) -> some View {
        let when = Self.when(talk, now: now)
        let countdown = TalkTime.countdown(talk, now: now)
        let page = PersonLinks.web(talk.url)
        return VStack(alignment: .leading, spacing: 4) {
            // The day and times, the countdown beside them, and the stage under them: one line each, never wrapped
            // into the countdown's space.
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Caption(Self.when(talk, now: now, stage: false), size: 11.5, color: Theme.text)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Countdown(text: countdown, size: 11.5, color: talk.over <= now ? Theme.dim : Theme.accent,
                          uppercase: true)
                    .accessibilityIdentifier("full.talk.\(index).countdown")
            }
            if !talk.stage.isEmpty { Caption(talk.stage, size: 11.5, color: Theme.text2) }
            if !talk.title.isEmpty {
                if let page {
                    Button { show(page) } label: {
                        Text(talk.title)
                            .font(Theme.sans(17, .semibold))
                            .underline()
                            .foregroundStyle(Theme.text)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .buttonStyle(PressDim())
                    .accessibilityValue(page.absoluteString)
                    .accessibilityIdentifier("full.talk.\(index).title")
                } else {
                    paragraph(talk.title, size: 17, weight: .semibold)
                }
            }
            if !talk.description.isEmpty { rich(talk.description, known: known, color: Theme.text2) }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel([when.uppercased() + " · " + countdown.uppercased(), talk.title, talk.description]
            .filter { !$0.isEmpty }.joined(separator: ", "))
        .accessibilityIdentifier("full.talk.\(index)")
    }

    /// `Today 5:00 PM to 5:30 PM · Stage 2` (without the stage when not `stage`), on the phone's clock (w12; Pacific
    /// until then).
    static func when(_ talk: Talk, now: Date, stage: Bool = true) -> String {
        var text = TalkTime.day(talk.startsAt, now: now) + " " + TalkTime.clock(talk.startsAt)
        if let end = talk.endsAt { text += " to " + TalkTime.clock(end) }
        return !stage || talk.stage.isEmpty ? text : text + " · " + talk.stage
    }

    /// Their own words: their line and about on the ticket site, and (w12) their bio on X.
    @ViewBuilder
    private func ownWords(_ person: Person, known: [RichText.Known]) -> some View {
        let site = person.siteProfile
        let line = site?.line ?? "", about = site?.about ?? ""
        if !(line + about + person.xBio).isEmpty {
            section("In their own words") {
                VStack(alignment: .leading, spacing: 8) {
                    if !line.isEmpty { rich(line, known: known, weight: .semibold) }
                    if !about.isEmpty { rich(about, known: known) }
                    if !person.xBio.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Caption("On X", size: 10, color: Theme.text2)
                            rich(person.xBio, known: known)
                        }
                        .accessibilityElement(children: .contain)
                        .accessibilityLabel(RichText.plain(person.xBio))
                        .accessibilityIdentifier("full.x_bio")
                    }
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel([line, about, person.xBio].filter { !$0.isEmpty }.map(RichText.plain)
                    .joined(separator: "\n\n"))
                .accessibilityIdentifier("full.site_profile")
            }
        }
    }

    /// The dossier's opening: a line while it loads; nothing when the server has none (`full.dossier` says which).
    private func dossier(_ person: Person, known: [RichText.Known]) -> some View {
        let state = model.dossiers[person.slug] ?? .loading
        return section("From the dossier", shown: state != .none) {
            switch state {
            case .loading:
                paragraph("Loading", color: Theme.dim)
                    .accessibilityIdentifier("full.dossier")
                    .accessibilityValue("loading")
            case .shown(_, let paragraphs):
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(Array(paragraphs.enumerated()), id: \.offset) { item in rich(item.element, known: known) }
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(paragraphs.map(RichText.plain).joined(separator: "\n\n"))
                .accessibilityIdentifier("full.dossier")
                .accessibilityValue("shown")
            case .none:
                EmptyView()
            }
        }
    }

    /// Every link written out, each once, in the keys' order; a tap opens it. (w12) Their handles as the file writes
    /// them follow when the server sent no `links` (the keys then come from reading that line).
    @ViewBuilder
    private func linkList(_ links: [PersonLink], handles: String) -> some View {
        if !links.isEmpty || !handles.isEmpty {
            section("Links") {
                ForEach(Array(links.enumerated()), id: \.offset) { item in
                    Button { show(item.element.url) } label: {
                        HStack(alignment: .firstTextBaseline, spacing: 10) {
                            Caption(item.element.kind.title, size: 10, color: Theme.text2)
                                .frame(width: 76, alignment: .leading)
                            Text(item.element.shown)
                                .font(Theme.sans(16, .medium))
                                .underline()
                                .foregroundStyle(Theme.text)
                                .lineLimit(1)
                                .truncationMode(.middle)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .frame(minHeight: 36)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(PressDim())
                    .accessibilityLabel(item.element.shown)
                    .accessibilityValue(item.element.url.absoluteString)
                    .accessibilityIdentifier("full.link.\(item.offset)")
                }
                if !handles.isEmpty {
                    Text(handles).font(Theme.mono(12)).foregroundStyle(Theme.text2)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("full.handles")
                }
            }
        }
    }

    /// The line that named them, and (small, last) what was heard when it was not quite their name.
    @ViewBuilder
    private func heard(_ person: Person) -> some View {
        let line = lines(before: 1).last
        if line != nil || card.heardAs != nil {
            section(card.heard == "introduced" ? "Introduced in" : "Mentioned in") {
                if let line {
                    paragraph("“\(line.text)”", color: Theme.text2).accessibilityIdentifier("full.heard")
                }
                if let heardAs = card.heardAs {
                    Caption("Heard as \(heardAs)", size: 10, color: Theme.dim)
                        .accessibilityLabel("Heard as \(heardAs)")
                        .accessibilityIdentifier("full.heard_as")
                }
            }
        }
    }

    // MARK: any other card

    @ViewBuilder
    private var cardContent: some View {
        // (D2) A line the agent would have said aloud, for him to say: TO SAY over it, small. A long card's words at
        // 21 pt instead of 28, past `CardText.pageLongWords` words: the page scrolls them (`full.text`, value the
        // size).
        VStack(alignment: .leading, spacing: 8) {
            if card.wouldSay {
                Caption("To say", size: 11, color: Theme.accent)
                    .accessibilityLabel("To say")
                    .accessibilityIdentifier("full.to_say")
            }
            let size = CardText.pageFont(card.text)
            rich(card.text, size: size, weight: .medium, spacing: size < CardText.pageSize ? 4 : 0)
                .accessibilityValue("\(Int(size))")
                .accessibilityIdentifier("full.text")
        }
        if let signal = card.signal, let state = model.signalState(signal, key: k) {   // (w16) START / END / OVER
            TalkSignalKey(model: model, signal: signal, key: k, onPage: true, state: state)
        }
        if let offer = card.strike, let state = model.strikeState(offer, key: k, emitted: card.emittedAt) {   // (d3)
            StrikeKey(model: model, offer: offer, key: k, emitted: card.emittedAt, onPage: true, state: state)
        }
        if let page = card.page { PageKeys(page: page) { show($0) } }        // (w14) READ and SHARE CODE
        more
        let before = lines(before: Self.linesBefore)
        if !before.isEmpty {
            section("Said just before") {
                ForEach(before) { (line: TranscriptLine) in
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text(Clock.hms(line.emittedAt))
                            .font(Theme.mono(11))
                            .foregroundStyle(Theme.text2)
                            .frame(width: 62, alignment: .leading)
                        paragraph(line.text)
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(line.text)
                    .accessibilityIdentifier("full.before")
                }
            }
        }
    }

    /// (w13) MORE: a few sentences from the agent about the card, asked for when its page first opens and kept with
    /// the card. While it is on its way a dashed row says so, in a place of 132 pt that is kept, so nothing under it
    /// moves. A card of an earlier session shows the MORE it has and asks for none. `full.more`: value `coming`,
    /// `here` or `failed`; (w13) `off` or `none` while nothing is asked.
    @ViewBuilder
    private var more: some View {
        let state = model.mores[k]
        if card.hasMore, state != nil || !model.isEarlier(k) {
            VStack(alignment: .leading, spacing: 10) {
                Caption("More", size: 11, color: Theme.accent)
                switch state {
                case .here(let text)?:
                    rich(text, size: 17)
                        .accessibilityLabel(RichText.plain(text))
                        .accessibilityValue("here")
                        .accessibilityIdentifier("full.more")
                case .failed(let why)?:
                    Text("No more: \(why)")
                        .font(Theme.sans(15))
                        .foregroundStyle(Theme.accent)
                        .accessibilityValue("failed")
                        .accessibilityIdentifier("full.more")
                default:
                    let shown = Self.moreWaiting(state, onRecord: model.onRecord, agent: model.agent)
                    HStack(spacing: 8) {
                        Rectangle().fill(shown.value == "coming" ? Theme.accent : Color.clear).frame(width: 8, height: 8)
                        Caption(shown.words, size: 11, color: Theme.text)
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, 12)
                    .frame(height: 40)
                    .overlay(Rectangle().stroke(Theme.edge, style: StrokeStyle(lineWidth: 1, dash: [4, 3])))
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(shown.label)
                    .accessibilityValue(shown.value)
                    .accessibilityIdentifier("full.more")
                }
            }
            .frame(maxWidth: .infinity, minHeight: 132, alignment: .topLeading)
        }
    }

    /// (w13) MORE's place while it has no text: its words, its label and its `full.more` value. It says more is coming
    /// only while it is asked (`coming`); nothing asked is `off` off the record, else `none` (an earlier session's
    /// card, or the moment before the ask).
    static func moreWaiting(_ state: MoreState?, onRecord: Bool, agent: Agent)
        -> (words: String, label: String, value: String) {
        switch state {
        case .coming?: return ("\(agent.displayName) · more is coming", "More is coming", "coming")
        case nil where !onRecord: return ("Off the record · nothing is asked", "Off the record", "off")
        default: return ("\(agent.displayName) · no more asked", "No more asked", "none")
        }
    }

    /// The last `count` transcript lines the server sent before this card (a person's card follows the line that named
    /// them within a second, so the last of them is that line).
    private func lines(before count: Int) -> [TranscriptLine] {
        Self.lines(before: count, card: card, key: k, model: model)
    }

    /// (w13) The lines come from the card's own session, by its key: this session's as they came, an earlier session's
    /// as the phone kept them beside its cards (`EarlierLines`). Until w13's review (A6) an earlier card read this
    /// session's lines, all later than it, and showed none.
    static func lines(before count: Int, card: Card, key: String, model: AppModel) -> [TranscriptLine] {
        let lines = AppModel.split(key).map { EarlierLines.of($0.0, during: model.sessionBegan) } ?? model.lines
        return Array(lines.filter { $0.emittedAt <= card.emittedAt }.suffix(count))
    }

    // MARK: links and named works (w12)

    /// A tap on a link in the text: a web page opens in the Safari view, a named work opens its panel; nothing else
    /// is ever opened.
    private func follow(_ url: URL) -> OpenURLAction.Result {
        if let name = RichText.work(from: url) {
            notice = ""
            work = NamedWork(name: name)
            return .handled
        }
        guard let page = PersonLinks.web(url.absoluteString) else { return .discarded }
        show(page)
        return .handled
    }

    private func show(_ url: URL) {
        lastPage = url.absoluteString
        page = WebPage(url: url)
    }

    /// A web search for a named work and the person it came from, in the Safari view.
    static func search(_ name: String, person: String) -> URL? {
        var parts = URLComponents(string: "https://www.google.com/search")
        parts?.queryItems = [URLQueryItem(name: "q", value: person.isEmpty ? name : "\(name) \(person)")]
        return parts?.url
    }

    /// The line Ask sends, as a typed line (PROTOCOL.md `say`): the agent answers it as it answers any.
    static func question(_ name: String, person: String) -> String {
        person.isEmpty ? "Tell me about \(name)" : "Tell me about \(name), from \(person)'s card"
    }

    /// A named work's panel, a sheet: its name, SEARCH (the web, in the Safari view once the sheet has gone), ASK
    /// FAMILIAR (a question on this page, with the card as its subject: (w13) the page stays and the answer comes in
    /// its conversation; *(w16)* on a person's page from the Schedule, no card: as that page's box sends a line, see
    /// `AppModel.ask`), and CANCEL. Off the record nothing is sent, and it says so.
    private func workPanel(_ name: String) -> some View {
        let who = card.person?.name ?? ""
        return VStack(alignment: .leading, spacing: 12) {
            Caption("Named here, with no link", size: 10, color: Theme.text2)
            Text(name)
                .font(Theme.sans(19, .semibold))
                .foregroundStyle(Theme.text)
                .lineLimit(4)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("full.work.name")
            HStack(spacing: 8) {
                Button("Search") {
                    pending = Self.search(name, person: who)
                    work = nil
                }
                .buttonStyle(FlatButtonStyle(height: 48))
                .accessibilityIdentifier("full.work.search")
                Button("Ask Familiar") {
                    if model.ask(Self.question(name, person: who), on: k) {
                        work = nil
                    } else {
                        notice = model.onRecord ? "Not asked: no session to ask in" : "Off the record: nothing is sent"
                    }
                }
                .buttonStyle(FlatButtonStyle(height: 48))
                .accessibilityIdentifier("full.work.ask")
            }
            Caption(notice.isEmpty ? " " : notice, size: 10, color: Theme.accent)
                .accessibilityLabel(notice)
                .accessibilityIdentifier("full.work.notice")
            Button("Cancel") { work = nil }
                .buttonStyle(FlatButtonStyle(height: 40))
                .accessibilityIdentifier("full.work.cancel")
        }
        .padding(16)
        .padding(.top, 8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Theme.chip)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(name)
        .accessibilityIdentifier("full.work")
    }

    // MARK: pieces

    /// A titled part of the card, left out when it has nothing to show.
    @ViewBuilder
    private func section<Content: View>(_ title: String, shown: Bool = true,
                                        @ViewBuilder content: () -> Content) -> some View {
        if shown {
            VStack(alignment: .leading, spacing: 10) {
                Caption(title, size: 11, color: Theme.accent)
                content()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// Text in full, wrapped, never cut.
    /// (w13) The talk line in two lines, the feed card's two strings at the feed card's sizes (W12 Settings, Dec 3,
    /// 1:39 AM): when, with the countdown at its right; then the stage and the title, cut with `…` (the whole title is
    /// under Talks). The time is never cut: beside the 96 pt photo at 16 pt `Speaks Sat 11:30 AM` lost its `AM` to
    /// the countdown's space; a longer one (`Spoke yesterday 12:30 PM`) is drawn smaller. A line listed only as
    /// written has no second line and wraps. To VoiceOver it is the whole sentence, as before.
    private func talkLine(_ line: TalkLine) -> some View {
        let color = line.state == .past ? Theme.dim : Theme.text
        return VStack(alignment: .leading, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text(line.when)
                    .lineLimit(line.place.isEmpty ? nil : 1)
                    .minimumScaleFactor(line.place.isEmpty ? 1 : 0.8)
                    .fixedSize(horizontal: false, vertical: line.place.isEmpty)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityLabel(line.text)
                    .accessibilityValue(line.state.rawValue)
                    .accessibilityIdentifier("full.speaking")
                if !line.countdown.isEmpty {
                    Countdown(text: line.countdown, size: 12, color: line.state == .past ? Theme.dim : Theme.accent)
                        .accessibilityValue(line.state.rawValue)
                        .accessibilityIdentifier("full.countdown")
                }
            }
            if !line.place.isEmpty {
                Text(line.place)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityHidden(true)
            }
        }
        .font(Theme.sans(14, .medium))
        .foregroundStyle(color)
    }

    private func paragraph(_ text: String, size: CGFloat = 16, weight: Font.Weight = .regular,
                           color: Color = Theme.text) -> some View {
        Text(text)
            .font(Theme.sans(size, weight))
            .foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// (w12) Text in full with its links and named works tappable (`RichText`): a link underlined, a named work
    /// underlined with dots. Markdown never shows as brackets.
    private func rich(_ text: String, known: [RichText.Known] = [], size: CGFloat = 16,
                      weight: Font.Weight = .regular, color: Color = Theme.text, spacing: CGFloat = 0) -> some View {
        Text(RichText.attributed(RichText.runs(text, known: known)))
            .font(Theme.sans(size, weight))
            .lineSpacing(spacing)
            .foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// (w13) An earlier session's transcript as the phone kept it (`transcript.jsonl` in its folder), for its cards' pages:
/// read from disk once, not at every draw of a page. Nothing writes a session's lines once the next one has started
/// (only the session on screen keeps the lines it is told, and an ended session's engine tells the screen nothing), so
/// what is read stays true until another session starts; then everything is read again.
@MainActor
enum EarlierLines {
    private static var read: [String: [TranscriptLine]] = [:]
    private static var during: Date?

    /// Session `session`'s lines, while the session on screen is the one that began at `current`.
    static func of(_ session: String, during current: Date?) -> [TranscriptLine] {
        if current != during {
            read = [:]
            during = current
        }
        if let lines = read[session] { return lines }
        let lines = LocalSession.lines(of: session)
        read[session] = lines
        return lines
    }
}

/// (w16, talk signal) One row under a card of this session that carries a talk's `signal`, full width, 44 high, in the
/// same place whatever it reads, so nothing under it moves when it changes (`AppModel.signalState`). START and END are
/// a key in the feed's SAY OUT LOUD look (the rating keys' ground and edge, the text's ink, mono 12 bold; no accent);
/// its tap is `AppModel.signalTalk`, which names the card's talk and keeps Rule 8's guards. TALK OVER is words alone,
/// in the second ink, no ground or edge, and takes no tap. `talk.signal`, value `start` / `end` / `over`.
struct TalkSignalKey: View {
    let model: AppModel
    let signal: TalkSignal
    /// The card's key in the feed (an earlier session's: `<session>/<id>`).
    let key: String
    /// On the card's page, not in the feed: which of Rule 8's guards holds it.
    let onPage: Bool
    /// What it reads, as the caller drew it.
    let state: AppModel.SignalState
    static let height: CGFloat = 44

    var body: some View {
        if state == .over {
            face("TALK OVER", ink: Theme.text2)
                .allowsHitTesting(false)
                .accessibilityElement(children: .ignore)
                .contentShape(.accessibility, Rectangle())   // the element is the row's frame, not its words'
                .accessibilityLabel("Talk over")
                .accessibilityValue(state.rawValue)
                .accessibilityIdentifier("talk.signal")
        } else {
            let end = state == .end
            Button { model.signalTalk(signal, key: key, onPage: onPage, drawn: state) } label: {
                face(end ? "END" : "START", ink: Theme.text)
                    .background(Theme.surface)
                    .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel(end ? "End the talk" : "Start the talk")
            .accessibilityValue(state.rawValue)
            .accessibilityIdentifier("talk.signal")
        }
    }

    /// The row's words in a container the row's whole size (a clear ground that fills it). With TALK OVER's accessibility
    /// shape the row's rectangle, its element reports the row's frame as the keys' do, not its words' (the first Atlas
    /// run: it was the 73 x 14 words).
    private func face(_ words: String, ink: Color) -> some View {
        ZStack {
            Color.clear
            Text(words)
                .font(Theme.mono(12, .bold))
                .tracking(12 * 0.06)
                .lineLimit(1)
                .foregroundStyle(ink)
        }
        .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height)
    }
}

/// (w12) A talk's countdown (`in 3 h`, `in 1 h 25 min`, `now`, `ended`) in a space as wide as the widest one, aligned to
/// its end, in mono: as it ticks, nothing beside it moves.
struct Countdown: View {
    let text: String
    var size: CGFloat = 12
    var color: Color = Theme.text2
    /// Drawn in capitals, as a caption beside it is.
    var uppercase = false

    var body: some View {
        ZStack(alignment: .trailing) {
            Text(shown(TalkTime.widest)).hidden()
            Text(shown(text))
        }
        .font(Theme.mono(size))
        .tracking(uppercase ? size * 0.06 : 0)
        .foregroundStyle(color)
        .lineLimit(1)
        .fixedSize()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
    }

    private func shown(_ text: String) -> String { uppercase ? text.uppercased() : text }
}

/// (w12) A link key's face: its icon (a drawn letter where there is no symbol for it) and its name, small.
struct LinkKey: View {
    let kind: PersonLink.Kind
    let title: String

    var body: some View {
        VStack(spacing: 6) {
            icon
                .frame(height: 22)
                .foregroundStyle(kind == .profile || kind == .schedule ? Theme.accent : Theme.text)
                // UI tests see a symbol by its name (`person.crop.square`), which would read as a person card.
                .accessibilityIdentifier("full.icon.\(kind.rawValue)")
            Text(title.uppercased())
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
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(title)
    }

    @ViewBuilder
    private var icon: some View {
        switch kind {
        case .x: Text("X").font(Theme.sans(21, .bold))
        case .linkedin: Text("in").font(Theme.sans(20, .bold))
        case .lesswrong: Text("LW").font(Theme.mono(16, .bold))
        default: Image(systemName: symbol).font(.system(size: 19, weight: .medium))
        }
    }

    private var symbol: String {
        switch kind {
        case .profile: "person.crop.square"
        case .schedule: "calendar"
        case .site: "globe"
        case .bluesky: "cloud"
        case .github: "chevron.left.forwardslash.chevron.right"
        case .scholar: "graduationcap"
        case .substack: "newspaper"
        case .youtube: "play.rectangle"
        case .huggingface: "face.smiling"
        default: "link"
        }
    }
}

/// (w12) A named work tapped in a card's text, for its sheet.
struct NamedWork: Identifiable, Equatable {
    let name: String
    var id: String { name }
}

/// (w12) A page for the Safari view.
struct WebPage: Identifiable, Equatable {
    let url: URL
    var id: String { url.absoluteString }
}

/// (w12) The page in Safari's own view over the app: Safari's reader, cookies and sign-ins, and DONE back to the card.
struct SafariView: UIViewControllerRepresentable {
    let url: URL
    let done: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(done: done) }

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let view = SFSafariViewController(url: url)
        view.dismissButtonStyle = .done
        view.delegate = context.coordinator
        return view
    }

    func updateUIViewController(_ view: SFSafariViewController, context: Context) {}

    @MainActor
    final class Coordinator: NSObject, @preconcurrency SFSafariViewControllerDelegate {
        let done: () -> Void

        init(done: @escaping () -> Void) { self.done = done }

        func safariViewControllerDidFinish(_ controller: SFSafariViewController) { done() }
    }
}
