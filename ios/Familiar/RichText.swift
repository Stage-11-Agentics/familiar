import Foundation
import SwiftUI

/// (w12) A stretch of text as the full card draws it (Atin, Dec 2: "click clickable links for everything ... I would
/// be clicking on that and getting details and talking with agents"): plain words, a link (a markdown link
/// `[name](url)`, a bare web address, or a name the card links elsewhere), or a named work with no link of its own.
enum RichRun: Equatable {
    case text(String)
    case link(String, URL)
    case work(String)
}

/// (w12) Links and named works in a person's text. A **named work** is what the card can name but not link: a title in
/// double quotes (straight or curly) of two to twelve words that starts with a capital letter or a digit, such as
/// `"Notes for a patient machine"`. A quote is taken as words someone said, not a title, when it starts in lower case, asks
/// or exclaims, holds a second sentence, speaks in the first or second person or as speech does ("it's", "that's"), or
/// is the whole text (an opener written in quotes); a comma or full stop inside its closing quote is not part of it. A
/// **known name** is a name the person's texts link somewhere (a markdown link in any of them, or a talk's title): the
/// people file links a name at its first appearance in each field, so every later appearance links too. A known name
/// must start with a capital letter or a digit and have two words or more, so a linked phrase such as "walked back"
/// is never linked elsewhere; a name of two words links again only in its own case, so a talk called "First drafts"
/// leaves "writes first drafts" alone. A quoted title that is a known name is that link.
enum RichText {
    struct Known: Equatable {
        let name: String
        let url: URL
    }

    // MARK: finding

    /// A markdown link (its text, then its target, which may hold one level of brackets and a `"title"`), or a bare
    /// web address. Each part takes time in line with its text: no part can match the same text two ways.
    private static let linkPattern = try! NSRegularExpression(
        pattern: #"\[([^\[\]\n]{1,300})\]\(\s*((?:[^()\s]|\([^()\s]{0,200}\)){1,2000})(?:\s+"[^"\n]{0,300}")?\s*\)"#
            + #"|((?:https?://|www\.)[^\s<>\[\]"\u201C\u201D]{1,2000})"#)

    /// Citation marks the research leaves in text (`[r5, r6, r1c]`, `[3]`, `(Source 2)`): never shown.
    private static let citationPattern = try! NSRegularExpression(
        pattern: #" ?(?:\[r?\d+[a-z]?(?:, ?r?\d+[a-z]?)*\](?!\()|\(Sources? [\d, ]+\))"#)

    /// A markdown link whose text holds one level of brackets (`[[PDF] A paper](url)`): read with them taken out.
    private static let nestedPattern = try! NSRegularExpression(
        pattern: #"\[((?:[^\[\]\n]{0,100}\[[^\[\]\n]{0,100}\]){1,5}[^\[\]\n]{0,100})\]\((?=\s*<?(?:https?://|www\.))"#)

    /// What makes a quote words someone said: a second sentence, or the first or second person and speech's
    /// contractions.
    private static let sentenceBreak = try! NSRegularExpression(pattern: #"[.?!]\s+[A-Z0-9]"#)
    private static let speech = try! NSRegularExpression(
        pattern: #"(?i)\b(?:i|i['\u2019](?:m|ve|d|ll)|me|my|we|we['\u2019](?:re|ve|d|ll)|our|us|you|you['\u2019](?:re|ve|d|ll)"#
            + #"|your|it['\u2019]s|that['\u2019]s|there['\u2019]s|here['\u2019]s|let['\u2019]s)\b"#)

    /// A quoted stretch: an opening quote at the start or after a space or bracket, a closing one before the end, a
    /// space or punctuation.
    private static let quotePattern = try! NSRegularExpression(
        pattern: #"(?:^|(?<=[\s(\[{/\u2014\u2013-]))(?:"([^"\n]{2,300}?)"|\u201C([^\u201C\u201D\n]{2,300}?)\u201D)"#
            + #"(?=$|[\s.,;:!?)\]}/\u2014\u2013-])"#)

    /// The text as shown, with markdown links as their names, and the links in it (ranges in the shown text).
    static func links(in written: String) -> (shown: String, links: [(range: NSRange, url: URL)]) {
        let text = clean(written)
        let source = text as NSString
        var shown = ""
        var found: [(NSRange, URL)] = []
        var at = 0
        func add(_ piece: String, _ url: URL?) {
            let start = (shown as NSString).length
            shown += piece
            if let url { found.append((NSRange(location: start, length: (piece as NSString).length), url)) }
        }
        for m in linkPattern.matches(in: text, range: NSRange(location: 0, length: source.length)) {
            add(source.substring(with: NSRange(location: at, length: m.range.location - at)), nil)
            if m.range(at: 1).location != NSNotFound {
                let name = source.substring(with: m.range(at: 1))
                var target = source.substring(with: m.range(at: 2))
                if target.hasPrefix("<"), target.hasSuffix(">") { target = String(target.dropFirst().dropLast()) }
                add(name, PersonLinks.web(target))
            } else {
                // A bare address ends before the punctuation that ends its sentence, and before a closing bracket it
                // did not open.
                var raw = source.substring(with: m.range(at: 3))
                var tail = ""
                while let last = raw.last, ".,;:!?'\u{2019})*`".contains(last) {
                    if last == ")", raw.filter({ $0 == "(" }).count >= raw.filter({ $0 == ")" }).count { break }
                    tail = String(last) + tail
                    raw.removeLast()
                }
                add(raw, PersonLinks.web(raw.lowercased().hasPrefix("www.") ? "https://" + raw : raw))
                add(tail, nil)
            }
            at = m.range.location + m.range.length
        }
        add(source.substring(from: at), nil)
        return (shown, found)
    }

    /// The text without citation marks, and with the brackets inside a link's text taken out.
    private static func clean(_ text: String) -> String {
        var out = citationPattern.stringByReplacingMatches(
            in: text, range: NSRange(location: 0, length: (text as NSString).length), withTemplate: "")
        let ns = out as NSString
        var pieces: [String] = []
        var at = 0
        for m in nestedPattern.matches(in: out, range: NSRange(location: 0, length: ns.length)) {
            pieces.append(ns.substring(with: NSRange(location: at, length: m.range.location - at)))
            let inner = ns.substring(with: m.range(at: 1)).replacingOccurrences(of: "[", with: "")
                .replacingOccurrences(of: "]", with: "")
            pieces.append("[" + inner.split(whereSeparator: \.isWhitespace).joined(separator: " ") + "](")
            at = m.range.location + m.range.length
        }
        if at > 0 {
            pieces.append(ns.substring(from: at))
            out = pieces.joined()
        }
        return out
    }

    /// The text with markdown links as their names: what a screen with no room for links shows.
    static func plain(_ text: String) -> String {
        links(in: text).shown
    }

    /// A known name: two words or more, starting with a capital letter or a digit.
    static func nameable(_ name: String) -> Bool {
        let words = name.split(whereSeparator: \.isWhitespace)
        guard words.count >= 2, name.count >= 6, let first = name.first else { return false }
        return first.isUppercase || first.isNumber
    }

    /// The names a person's texts link somewhere, longest first: every markdown link in `texts`, then each talk's
    /// title with its page.
    static func known(_ texts: [String], talks: [Talk] = []) -> [Known] {
        var out: [Known] = []
        for text in texts {
            let (shown, found) = links(in: text)
            for (range, url) in found {
                let name = (shown as NSString).substring(with: range)
                if nameable(name), !out.contains(where: { $0.name.lowercased() == name.lowercased() }) {
                    out.append(Known(name: name, url: url))
                }
            }
        }
        for talk in talks {
            if let url = PersonLinks.web(talk.url), nameable(talk.title),
               !out.contains(where: { $0.name.lowercased() == talk.title.lowercased() }) {
                out.append(Known(name: talk.title, url: url))
            }
        }
        return out.sorted { $0.name.count > $1.name.count }
    }

    /// `text` as runs: its links, the known names in what is left (whole words; any case from three words, a two-word
    /// name only in its own case), and its named works.
    static func runs(_ text: String, known: [Known] = []) -> [RichRun] {
        let (shown, found) = links(in: text)
        let ns = shown as NSString
        var marks: [(range: NSRange, run: (String) -> RichRun)] = found.map { item in
            (item.range, { name in .link(name, item.url) })
        }
        func free(_ r: NSRange) -> Bool {
            !marks.contains { NSIntersectionRange($0.range, r).length > 0 }
        }
        // Quoted titles first: a quote around a link is that link, and a quote that is a known name links to it.
        for m in quotePattern.matches(in: shown, range: NSRange(location: 0, length: ns.length)) {
            var inner = m.range(at: 1).location != NSNotFound ? m.range(at: 1) : m.range(at: 2)
            var title = ns.substring(with: inner)
            while let last = title.last, ",.;:".contains(last) {
                title.removeLast()
                inner.length -= 1
            }
            guard free(m.range), isTitle(title), !alone(m.range, in: ns) else { continue }
            if let match = known.first(where: { $0.name.lowercased() == title.lowercased() }) {
                marks.append((inner, { name in .link(name, match.url) }))
            } else {
                marks.append((inner, { name in .work(name) }))
            }
        }
        for name in known {
            var from = 0
            while from < ns.length {
                let anyCase = name.name.split(whereSeparator: \.isWhitespace).count >= 3
                let r = ns.range(of: name.name, options: anyCase ? [.caseInsensitive, .diacriticInsensitive]
                                     : [.diacriticInsensitive],
                                 range: NSRange(location: from, length: ns.length - from))
                if r.location == NSNotFound { break }
                from = r.location + r.length
                if wordEdge(ns, before: r.location), wordEdge(ns, after: r.location + r.length), free(r) {
                    marks.append((r, { text in .link(text, name.url) }))
                }
            }
        }
        var runs: [RichRun] = []
        var at = 0
        for mark in marks.sorted(by: { $0.range.location < $1.range.location }) {
            if mark.range.location > at {
                runs.append(.text(ns.substring(with: NSRange(location: at, length: mark.range.location - at))))
            }
            runs.append(mark.run(ns.substring(with: mark.range)))
            at = mark.range.location + mark.range.length
        }
        if at < ns.length { runs.append(.text(ns.substring(from: at))) }
        return runs
    }

    /// A quoted stretch that reads as a title (see the type's note).
    static func isTitle(_ title: String) -> Bool {
        guard title.trimmingCharacters(in: .whitespaces) == title, let first = title.first,
              first.isUppercase || first.isNumber,
              (2...12).contains(title.split(whereSeparator: \.isWhitespace).count),
              !title.contains("?"), !title.contains("!") else { return false }
        let all = NSRange(location: 0, length: (title as NSString).length)
        return sentenceBreak.firstMatch(in: title, range: all) == nil && speech.firstMatch(in: title, range: all) == nil
    }

    /// Whether a quote is all the text holds, but for spaces and punctuation.
    private static func alone(_ range: NSRange, in ns: NSString) -> Bool {
        ns.replacingCharacters(in: range, with: "")
            .trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters)).isEmpty
    }

    private static func wordEdge(_ ns: NSString, before index: Int) -> Bool {
        index == 0 || !isWordCharacter(ns.character(at: index - 1))
    }

    private static func wordEdge(_ ns: NSString, after index: Int) -> Bool {
        index >= ns.length || !isWordCharacter(ns.character(at: index))
    }

    private static func isWordCharacter(_ unit: unichar) -> Bool {
        guard let scalar = Unicode.Scalar(unit) else { return true }      // half of a pair: inside a word
        return CharacterSet.alphanumerics.contains(scalar)
    }

    // MARK: drawing

    /// A named work's tap, as a link the card's `openURL` handles itself: `familiar://work?name=<name>`.
    static func workURL(_ name: String) -> URL {
        var parts = URLComponents()
        parts.scheme = "familiar"
        parts.host = "work"
        parts.queryItems = [URLQueryItem(name: "name", value: name)]
        return parts.url ?? URL(string: "familiar://work")!
    }

    /// The name of the work a `workURL` names, else nil.
    static func work(from url: URL) -> String? {
        guard url.scheme == "familiar", url.host() == "work" else { return nil }
        return URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "name" }?.value
    }

    /// The runs for a `Text`: a link underlined, a named work underlined with dots; both open through `openURL`.
    static func attributed(_ runs: [RichRun]) -> AttributedString {
        var out = AttributedString()
        for run in runs {
            switch run {
            case .text(let text):
                out += AttributedString(text)
            case .link(let text, let url):
                var piece = AttributedString(text)
                piece.link = url
                piece.swiftUI.underlineStyle = Text.LineStyle(pattern: .solid)
                out += piece
            case .work(let text):
                var piece = AttributedString(text)
                piece.link = workURL(text)
                piece.swiftUI.underlineStyle = Text.LineStyle(pattern: .dot)
                out += piece
            }
        }
        return out
    }
}
