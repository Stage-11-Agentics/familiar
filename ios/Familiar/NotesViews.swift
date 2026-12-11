import SwiftUI

// (w21) His notes on people on the screen (PROTOCOL.md, "The iPhone app", w21; Atin, Dec 4: "make a note about
// anyone, met or not, from the phone"): a NOTE key on every person card, the field it opens, a card's NOTES, a person
// answered in a conversation, and the People screen in the Menu.

/// When a note was made, as a card says it: `14:41` today, `THU 14:41` another day (the conference is three days).
enum NoteTime {
    static func words(_ at: Date, now: Date = Date()) -> String {
        guard at > .distantPast else { return "" }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .current
        if calendar.isDate(at, inSameDayAs: now) { return Clock.hm(at) }
        let day = DateFormatter()
        day.locale = Locale(identifier: "en_US_POSIX")
        day.timeZone = .current
        day.dateFormat = "EEE"
        return "\(day.string(from: at).uppercased()) \(Clock.hm(at))"
    }

    /// A note's head: `NOTE · 14:41`, then its state when it is not on the server (`· SENDING`).
    static func head(_ note: PersonNote, now: Date = Date()) -> String {
        let time = words(note.at, now: now)
        let state = note.stateWords
        return (["Note", time, state].filter { !$0.isEmpty }).joined(separator: " · ").uppercased()
    }
}

/// The NOTE key at the right end of a person card's head in the feed, the head's height: it opens the field for them
/// (with a CHAT note's words, on a card offered to pick). `<card>.note`: label `Note on <name>`.
struct NoteKey: View {
    let person: Person
    let model: AppModel
    let identifier: String
    var prefill: String? = nil

    var body: some View {
        Button { model.openNote(person, prefill: prefill ?? "") } label: {
            Text("NOTE")
                .font(Theme.mono(11, .bold))
                .tracking(0.66)
                .foregroundStyle(prefill == nil ? Theme.text : Theme.accent)
                .frame(width: 64, height: 32)
                .overlay(Rectangle().stroke(prefill == nil ? Theme.edge : Theme.accent, lineWidth: 1))
                // 44 to the touch.
                .contentShape(Rectangle().inset(by: -6))
        }
        .buttonStyle(PressDim())
        .accessibilityLabel("Note on \(person.name)")
        .accessibilityValue(prefill == nil ? "" : "offered")
        .accessibilityIdentifier("\(identifier).note")
    }
}

/// A person card's newest note in the feed, in the place of an opener (its fixed height, so a card never changes size
/// when a note comes): `NOTE · 14:41` in the accent, then the words. `<card>.notes`: label the words, value its state.
struct FeedNoteLine: View {
    let note: PersonNote
    let count: Int
    let identifier: String

    var body: some View {
        let head = NoteTime.head(note) + (count > 1 ? " · \(count) NOTES" : "")
        (Text(head + "  ").font(Theme.mono(10.5, .semibold)).foregroundStyle(Theme.accent)
            + Text(note.text).font(Theme.sans(15, .medium)).foregroundStyle(Theme.ink))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(note.text)
            .accessibilityValue(note.state.rawValue)
            .accessibilityIdentifier("\(identifier).notes")
    }
}

/// A person's page: NOTES with the NOTE key at its head, the newest five (MORE: all of them, from the server), each its
/// time and words, large; one not yet on the server says so under it. With none, one line on what a note does.
/// `full.notes` (value how many in all), `full.note` (NOTE), `full.note.<n>` (label the words, value its state),
/// `full.notes.more`.
struct NotesSection: View {
    let person: Person
    let model: AppModel

    @State private var expanded = false

    var body: some View {
        let notes = model.notesShown(person)
        let count = model.notesCount(person)
        let shown = expanded ? notes : Array(notes.prefix(NoteStore.shown))
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 12) {
                Caption(count > 0 ? "Notes · \(count)" : "Notes", size: 11, color: Theme.accent)
                    .accessibilityIdentifier("full.notes")
                    .accessibilityValue("\(count)")
                Spacer(minLength: 0)
                Button { model.openNote(person) } label: {
                    HStack(spacing: 8) {
                        Text("+").font(Theme.mono(15, .bold))
                        Text("NOTE").font(Theme.mono(13, .bold)).tracking(0.78)
                    }
                    .foregroundStyle(Theme.invFg)
                    .frame(width: 118, height: 40)
                    .background(Theme.invBg)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .accessibilityLabel("Note on \(person.name)")
                .accessibilityIdentifier("full.note")
            }
            if shown.isEmpty {
                Text("Nothing noted yet. A note stays with them, and Familiar brings it up when they are near or named.")
                    .font(Theme.sans(15))
                    .foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(Array(shown.enumerated()), id: \.element.id) { index, note in
                VStack(alignment: .leading, spacing: 4) {
                    Caption(NoteTime.head(note), size: 11, color: note.state == .kept ? Theme.text2 : Theme.accent)
                    Text(note.text)
                        .font(Theme.sans(19, .medium))
                        .foregroundStyle(Theme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                    if let line = note.stateLine {
                        Text(line)
                            .font(Theme.sans(14))
                            .foregroundStyle(Theme.accent)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.chip)
                .overlay(Rectangle().stroke(note.state == .kept ? Theme.edge : Theme.accent, lineWidth: 1))
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(note.text)
                .accessibilityValue(note.state.rawValue)
                .accessibilityIdentifier("full.note.\(index)")
            }
            if !expanded, count > shown.count || notes.count > shown.count {
                Button {
                    expanded = true
                    model.readAllNotes(person.slug)
                } label: {
                    Text("MORE · ALL \(max(count, notes.count))")
                }
                .buttonStyle(FlatButtonStyle(height: 44, uppercase: false))
                .accessibilityIdentifier("full.notes.more")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// *(w21)* A person answered in a conversation (a note typed in CHAT): their name and line, their newest notes, and
/// NOTE. `chat.message.<n>`: label the name, value `person`; NOTE is `chat.message.<n>.note`.
struct ThreadPersonRow: View {
    let message: ChatMessage
    let person: ChatPerson
    let index: Int
    let model: AppModel

    var body: some View {
        let who = Person(slug: person.slug, name: person.name, oneLine: person.oneLine, lookFor: "", openers: [],
                         photo: nil)
        let notes = model.notesShown(who)
        VStack(alignment: .leading, spacing: 6) {
            Caption("\((message.author ?? model.agent).displayName) · \(Clock.hm(message.at)) · Person", size: 10.5,
                    color: Theme.text2)
                .frame(height: 18)
            HStack(alignment: .center, spacing: 12) {
                Text(person.name)
                    .font(Theme.sans(22, .medium))
                    .foregroundStyle(Theme.ink)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)
                NoteKey(person: who, model: model, identifier: "chat.message.\(index)")
                    .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            }
            if !person.oneLine.isEmpty {
                Text(person.oneLine)
                    .font(Theme.sans(15))
                    .foregroundStyle(Theme.text2)
                    .lineLimit(3)
            }
            ForEach(notes.prefix(2)) { note in
                (Text(NoteTime.head(note) + "  ").font(Theme.mono(10.5, .semibold)).foregroundStyle(Theme.accent)
                    + Text(note.text).font(Theme.sans(17, .medium)).foregroundStyle(Theme.ink))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.chip)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(person.name)
        .accessibilityValue("person")
        .accessibilityIdentifier("chat.message.\(index)")
    }
}

/// *(w21)* The NOTE field, over everything (Atin's words: "typed or spoken"; the keyboard's own dictation is the spoken
/// path): its bar with CANCEL at the left and SAVE at the right, both above the keyboard; whose note it is; the field,
/// large text, at most 1,000 characters. Off the record too: no model hears it. `note.view`, `note.field`,
/// `note.save`, `note.cancel`, `note.count`.
struct NoteEditor: View {
    let model: AppModel
    let target: AppModel.NoteTarget

    @State private var text = ""
    @FocusState private var typing: Bool
    @Environment(\.still) private var still

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Button { model.cancelNote() } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "xmark").font(.system(size: 12, weight: .bold))
                        Text("CANCEL").font(Theme.mono(13, .bold)).tracking(0.78)
                    }
                    .foregroundStyle(Theme.invFg)
                    .frame(width: 118, height: 40)
                    .background(Theme.invBg)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .accessibilityLabel("Cancel")
                .accessibilityIdentifier("note.cancel")
                Spacer(minLength: 0)
                Button { model.saveNote(text) } label: {
                    Text("SAVE")
                        .font(Theme.mono(13, .bold))
                        .tracking(0.78)
                        .foregroundStyle(Theme.onAccent)
                        .frame(width: 118, height: 40)
                        .background(Theme.accent)
                        .opacity(empty ? 0.4 : 1)
                        .contentShape(Rectangle())
                }
                .buttonStyle(PressDim())
                .disabled(empty)
                .accessibilityLabel("Save")
                .accessibilityIdentifier("note.save")
            }
            .padding(.horizontal, 12)
            .frame(height: 56)
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
            VStack(alignment: .leading, spacing: 10) {
                Caption("A note on", size: 11, color: Theme.accent)
                Text(target.name)
                    .font(Theme.sans(28, .medium))
                    .foregroundStyle(Theme.ink)
                    .lineLimit(2)
                    .accessibilityIdentifier("note.name")
                TextEditor(text: $text)
                    .font(Theme.sans(22))
                    .foregroundStyle(Theme.ink)
                    .scrollContentBackground(.hidden)
                    .padding(8)
                    .background(Theme.field)
                    .overlay(Rectangle().stroke(typing ? Theme.ink : Theme.edge, lineWidth: 1))
                    .frame(maxHeight: .infinity)
                    .focused($typing)
                    .accessibilityLabel("Note")
                    .accessibilityIdentifier("note.field")
                HStack(spacing: 12) {
                    // (w21) A save the phone could not write (its storage full) leaves the field open with his words
                    // and says so here, in the hint's two-line place: nothing moves.
                    let failed = model.noteTarget?.failed == true
                    Text(failed ? NoteStore.writeFailedLine : "To speak it, tap the keyboard's mic.")
                        .font(Theme.sans(14, failed ? .semibold : .regular))
                        .foregroundStyle(failed ? Theme.accent : Theme.text2)
                        .lineLimit(2)
                        .frame(maxWidth: .infinity, minHeight: 36, maxHeight: 36, alignment: .leading)
                        .accessibilityValue(failed ? "failed" : "")
                        .accessibilityIdentifier("note.hint")
                    Text("\(text.count) / \(NoteStore.maxLength)")
                        .font(Theme.mono(11, .semibold))
                        .foregroundStyle(text.count >= NoteStore.maxLength ? Theme.accent : Theme.text2)
                        .accessibilityIdentifier("note.count")
                }
            }
            .padding(16)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface.ignoresSafeArea())
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Note on \(target.name)")
        .accessibilityIdentifier("note.view")
        .onAppear {
            text = target.text
            guard !still else { return }
            Task { @MainActor in
                try? await Task.sleep(for: .milliseconds(250))
                typing = true
            }
        }
        .onChange(of: text) { _, now in
            if now.count > NoteStore.maxLength { text = String(now.prefix(NoteStore.maxLength)) }
        }
    }

    private var empty: Bool { text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
}

/// *(w21)* The NOTE field over whatever is on screen, while one is open.
struct NoteOverlay: ViewModifier {
    let model: AppModel

    func body(content: Content) -> some View {
        content.overlay {
            if let target = model.noteTarget {
                NoteEditor(model: model, target: target).id(target.slug + "|" + target.text)
            }
        }
    }
}

// MARK: People

/// The Menu's People row (live, and on the start screen): `People`, how many met and noted, `OPEN →`. `people.open`.
struct PeopleDoor: View {
    let model: AppModel
    /// (Dec 6) A square tile in the live Menu's first row, how many under its name; false: a link row.
    var tile = false

    var body: some View {
        let value = model.notes.doorSummary   // (Dec 6) `331 RESEARCHED · 4 MET` once ALL RESEARCH is read
        Button { model.openPeople() } label: {
            if tile {
                MenuTile(icon: "person.2", name: "People",
                         value: model.notes.people.isEmpty ? "" : "\(model.notes.people.count)")
            } else {
            HStack(spacing: 12) {
                Text("People").font(Theme.sans(17, .medium)).foregroundStyle(Theme.text)
                Text(value.uppercased())
                    .font(Theme.mono(11, .semibold))
                    .tracking(0.66)
                    .foregroundStyle(Theme.text2)
                    .lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                Text("OPEN →").font(Theme.mono(12, .semibold)).tracking(0.72).foregroundStyle(Theme.text)
            }
            .frame(height: 48)
            .contentShape(Rectangle())
            }
        }
        .buttonStyle(PressDim())
        .overlay(alignment: .bottom) { if !tile { Rectangle().fill(Theme.ruleSoft).frame(height: 1) } }
        .accessibilityLabel("People")
        .accessibilityValue(value)
        .accessibilityIdentifier("people.open")
        .task { model.loadResearch() }
    }
}

/// Everyone met and everyone noted, newest first: each a row with their name, `MET` (with when) or `NOTED` (noted,
/// never met), their line, and their newest notes. A tap opens their page over the sheet (`PeoplePage`), with NOTE.
/// `people.row.<slug>`: a key (name, tag and notes read as one), value `met` or `noted`.
struct PeopleView: View {
    let model: AppModel
    /// The rows in their scroll view (the sheet's); false: the rows alone, as a probe hosts them.
    var scrolls = true

    /// *(Dec 6)* Which list shows, once he has picked; nil: MET when anyone is met or noted, else ALL RESEARCH.
    @State private var picked: Bool?
    @State private var query = ""

    /// *(Dec 6)* With the whole people file read (`GET /people/all`; none from an older server, and then the screen
    /// is the people met alone, as before): two cells at the top, `MET · N` and `ALL RESEARCH · N`, and under ALL
    /// RESEARCH a search field by name over everyone, speakers first. `people.tab.met`, `people.tab.all`,
    /// `people.search`, `people.research.<slug>`.
    var body: some View {
        let research = model.notes.research
        if research.isEmpty && !model.notes.researchReading {
            met
        } else {
            let all = picked ?? model.notes.people.isEmpty
            VStack(spacing: 0) {
                HStack(spacing: 8) {
                    tab("Met · \(model.notes.people.count)", on: !all, id: "people.tab.met") { picked = false }
                    tab("All research · \(research.isEmpty ? "…" : String(research.count))", on: all,
                        id: "people.tab.all") { picked = true }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
                if all { everyone(research) } else { met }
            }
        }
    }

    private func tab(_ title: String, on: Bool, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title.uppercased())
                .font(Theme.mono(12, .bold))
                .tracking(0.72)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .foregroundStyle(on ? Theme.invFg : Theme.text)
                .frame(maxWidth: .infinity, minHeight: 44, maxHeight: 44)
                .background(on ? Theme.invBg : Theme.chip)
                .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel(title)
        .accessibilityValue(on ? "on" : "off")
        .accessibilityIdentifier(id)
    }

    @ViewBuilder
    private func everyone(_ research: [ResearchPerson]) -> some View {
        let asked = query.trimmingCharacters(in: .whitespaces)
        let shown = asked.isEmpty ? research : research.filter { $0.name.localizedStandardContains(asked) }
        TextField("", text: $query, prompt: Text("Search by name").foregroundStyle(Theme.dim))
            .font(Theme.sans(19))
            .foregroundStyle(Theme.ink)
            .autocorrectionDisabled()
            .textInputAutocapitalization(.words)
            .submitLabel(.search)
            .padding(10)
            .background(Theme.field)
            .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .accessibilityLabel("Search by name")
            .accessibilityIdentifier("people.search")
        if research.isEmpty {
            Text("Loading the research…")
                .font(Theme.sans(15))
                .foregroundStyle(Theme.text2)
                .padding(16)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .accessibilityIdentifier("people.research.loading")
        } else {
            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(shown) { person in researchRow(person) }
                }
                .padding(.horizontal, 12)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func researchRow(_ person: ResearchPerson) -> some View {
        let isMet = model.notes.known[person.slug].map { !$0.notedOnly } ?? false
        let tag = isMet ? "Met" : person.tag
        return Button { model.openPeoplePerson(person.slug) } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Text(person.name)
                        .font(Theme.sans(21, .medium))
                        .foregroundStyle(Theme.ink)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if !tag.isEmpty { Caption(tag, size: 11, color: isMet ? Theme.accent : Theme.text2) }
                }
                if !person.oneLine.isEmpty {
                    Text(RichText.plain(person.oneLine))
                        .font(Theme.sans(14))
                        .foregroundStyle(Theme.text2)
                        .lineLimit(2)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .padding(.vertical, 12)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(person.name)
        .accessibilityValue(tag.lowercased())
        .accessibilityIdentifier("people.research.\(person.slug)")
    }

    /// Everyone met and everyone noted (the whole screen before Dec 6, and still with no research read).
    @ViewBuilder
    private var met: some View {
        let people = model.notes.people
        if people.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Caption("No one yet", size: 11, color: Theme.accent)
                Text("People you meet, and anyone you note (NOTE on a person's card), show here with your notes.")
                    .font(Theme.sans(17))
                    .foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(16)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .accessibilityIdentifier("people.empty")
        } else if scrolls {
            ScrollView { rows(people) }
        } else {
            rows(people).frame(maxHeight: .infinity, alignment: .top)
        }
    }

    private func rows(_ people: [NotedPerson]) -> some View {
        LazyVStack(spacing: 0) {
            ForEach(people) { person in row(person) }
        }
        .padding(.horizontal, 12)
    }

    static func tag(_ person: NotedPerson) -> String {
        guard !person.notedOnly else { return "Noted" }
        return person.metAt.map { "Met · \(NoteTime.words($0))" } ?? "Met"
    }

    private func row(_ person: NotedPerson) -> some View {
        let notes = model.notes.notes(for: person.slug)
        let tag = Self.tag(person)
        return Button { model.openPeoplePerson(person.slug) } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Text(person.name)
                        .font(Theme.sans(21, .medium))
                        .foregroundStyle(Theme.ink)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Caption(tag, size: 11, color: person.notedOnly ? Theme.accent : Theme.text)
                }
                if !person.oneLine.isEmpty {
                    Text(RichText.plain(person.oneLine))
                        .font(Theme.sans(14))
                        .foregroundStyle(Theme.text2)
                        .lineLimit(2)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                ForEach(notes.prefix(3)) { note in
                    (Text(NoteTime.head(note) + "  ").font(Theme.mono(10.5, .semibold)).foregroundStyle(Theme.accent)
                        + Text(note.text).font(Theme.sans(16, .medium)).foregroundStyle(Theme.ink))
                        .lineLimit(3)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                if notes.count > 3 {
                    Caption("+ \(notes.count - 3) more", size: 10.5)
                }
            }
            .padding(.vertical, 12)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(person.name)
        .accessibilityValue(person.notedOnly ? "noted" : "met")
        .accessibilityIdentifier("people.row.\(person.slug)")
    }
}

/// A person's page over the People screen (as a speaker's over the Schedule): their card in full, with NOTES and NOTE.
struct PeoplePage: View {
    let model: AppModel

    var body: some View {
        if let slug = model.peoplePage, let card = model.peopleCard(slug) {
            CardPage(key: card.id, model: model, close: { model.peoplePage = nil }, given: card)
        }
    }
}
