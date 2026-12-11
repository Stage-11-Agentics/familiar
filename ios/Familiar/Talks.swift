import Foundation

/// One talk a person gives at the conference (PROTOCOL.md, the card's `person.talks`, w6): two instants, the stage and
/// the title (either may be empty).
struct Talk: Equatable {
    let startsAt: Date
    let endsAt: Date?
    let stage: String
    let title: String
    /// (w7) What the talk is about and its page on the ticket site, for the full card (empty when the file has none).
    var description = ""
    var url = ""

    /// The talk is over once its end has passed, or its start when the file gave no end.
    var over: Date { endsAt ?? startsAt }
}

/// (w12) The clock talk times are read by: the phone's own, or, in a debug build launched with FAMILIAR_CLOCK, that
/// instant at launch moving on in real time (so a check can see a countdown at a moment it chose, and see it tick).
enum TalkClock {
    nonisolated(unsafe) static var offset: TimeInterval = 0

    static func now() -> Date { Date().addingTimeInterval(offset) }

    /// Sets the clock to read `instant` now; nil puts it back on the phone's own.
    static func set(_ instant: Date?) {
        offset = instant.map { $0.timeIntervalSinceNow } ?? 0
    }
}

/// (w12) A talk's time as the phone shows it (Atin, Dec 2, testing 0.6: "instead of saying Saturday 5 p.m., it should
/// say today at 5 p.m. ... it'll count us down"): the day as Today, Tomorrow, Yesterday or the weekday (with the date
/// beyond six days), the time, and how long until it starts, all on the phone's clock and in its time zone.
enum TalkTime {
    /// The longest countdown there is, for the space every countdown keeps (so a line never moves as it ticks).
    static let widest = "in 1 h 59 min"

    /// `Today`, `Tomorrow`, `Yesterday`, `Sat`, or `Sat Dec 12` beyond six days either way; lowercased words for use
    /// inside a sentence ("Speaks today 5:00 PM") when `inSentence`.
    static func day(_ date: Date, now: Date, zone: TimeZone = .current, inSentence: Bool = false) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let days = calendar.dateComponents([.day], from: calendar.startOfDay(for: now),
                                           to: calendar.startOfDay(for: date)).day ?? 0
        let word: String? = switch days {
        case 0: "Today"
        case 1: "Tomorrow"
        case -1: "Yesterday"
        default: nil
        }
        if let word { return inSentence ? word.lowercased() : word }
        return format(date, abs(days) <= 6 ? "EEE" : "EEE MMM d", zone)
    }

    /// `5:00 PM`.
    static func clock(_ date: Date, zone: TimeZone = .current) -> String {
        format(date, "h:mm a", zone)
    }

    /// How long until the talk starts: `in 2 d` from 48 hours, `in 21 h` from 2 hours, `in 1 h 25 min` from 1 hour,
    /// `in 25 min` under that (whole minutes, rounded up, so never `in 0 min`); `now` while it runs and `ended` after.
    static func countdown(_ talk: Talk, now: Date) -> String {
        if talk.over <= now { return "ended" }
        if talk.startsAt <= now { return "now" }
        let minutes = Int((talk.startsAt.timeIntervalSince(now) / 60).rounded(.up))
        switch minutes {
        case ..<60: return "in \(minutes) min"
        case ..<120: return minutes == 60 ? "in 1 h" : "in 1 h \(minutes - 60) min"
        case ..<(48 * 60): return "in \(minutes / 60) h"
        default: return "in \(minutes / (24 * 60)) d"
        }
    }

    /// The next moment anything shown of `talks` can change after `now`: a countdown's next whole minute, a start, an
    /// end, or midnight (Today becomes Yesterday). Nil when there is no talk.
    static func nextChange(_ talks: [Talk], after now: Date, zone: TimeZone = .current) -> Date? {
        guard !talks.isEmpty else { return nil }
        var next: [Date] = []
        for talk in talks {
            if now < talk.startsAt {
                let left = talk.startsAt.timeIntervalSince(now)
                let steps = (left / 60).rounded(.up) - 1          // the countdown changes as `left` reaches 60 x steps
                next.append(talk.startsAt.addingTimeInterval(-60 * max(0, steps)))
            } else if now < talk.over {
                next.append(talk.over)
            }
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        if let midnight = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now)) {
            next.append(midnight)
        }
        return next.filter { $0 > now }.min()
    }

    private static func format(_ date: Date, _ pattern: String, _ zone: TimeZone) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = zone
        f.dateFormat = pattern
        return f.string(from: date)
    }
}

/// The one line a person card shows under the name when that person speaks (w6): "Speaks <when>, Stage 1 · <title>"
/// for a talk to come, "Speaking now, Stage 1 · <title>" while it runs, "Spoke <when>, ..." once it is over. (w12)
/// `<when>` is the day as a word (today, tomorrow, yesterday, the weekday) and the time, on the phone's clock and in
/// its time zone (it was always Pacific until w12), and the line carries the talk's countdown, shown in a space of its
/// own beside it. The talk is the first that is not over, else the last. With no talk but a `speaking` line, that line
/// as the file wrote it, with no countdown.
struct TalkLine: Equatable {
    enum State: String { case upcoming, now, past, listed }

    let text: String
    let state: State
    /// (w12) `in 3 h`, `now`, `ended` (`TalkTime.countdown`); empty for a `speaking` line as written.
    var countdown = ""
    /// (w13) The line in two parts, for the feed's card: when (`Speaks Sat 11:30 AM`), and where and what (`Stage 2 ·
    /// Shared memory`, empty for a line as written).
    var when = ""
    var place = ""

    static func of(_ person: Person, at now: Date, zone: TimeZone = .current) -> TalkLine? {
        guard let talk = person.talks.first(where: { $0.over > now }) ?? person.talks.last else {
            return person.speaking.map { TalkLine(text: $0, state: .listed, when: $0) }
        }
        let tail = (talk.stage.isEmpty ? "" : ", " + talk.stage) + (talk.title.isEmpty ? "" : " · " + talk.title)
        let place = [talk.stage, talk.title].filter { !$0.isEmpty }.joined(separator: " · ")
        let when = TalkTime.day(talk.startsAt, now: now, zone: zone, inSentence: true) + " "
            + TalkTime.clock(talk.startsAt, zone: zone)
        let countdown = TalkTime.countdown(talk, now: now)
        if talk.over <= now {
            return TalkLine(text: "Spoke \(when)\(tail)", state: .past, countdown: countdown, when: "Spoke \(when)",
                            place: place)
        }
        if talk.startsAt <= now {
            return TalkLine(text: "Speaking now\(tail)", state: .now, countdown: countdown, when: "Speaking now",
                            place: place)
        }
        return TalkLine(text: "Speaks \(when)\(tail)", state: .upcoming, countdown: countdown, when: "Speaks \(when)",
                        place: place)
    }
}
