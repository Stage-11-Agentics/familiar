import Foundation

/// (w12) One of a person's links, as the full card shows it (Atin, Dec 2: "clear links to their Twitter and maybe core
/// website or core pages ... at the top of the page, just quick buttons ... make icons for the people and schedules
/// link and have those be first class"). From the card's `person.links` (PROTOCOL.md, w12) when it has them, else
/// found in what the card already carries: their page on the ticket site, each talk's page, their handles.
struct PersonLink: Equatable, Identifiable {
    enum Kind: String, CaseIterable {
        case profile, schedule, x, site, bluesky, linkedin, github, scholar, substack, youtube, lesswrong, huggingface
        case other

        /// Its name on its key.
        var title: String {
            switch self {
            case .profile: "Profile"
            case .schedule: "Talk"
            case .x: "X"
            case .site: "Site"
            case .bluesky: "Bluesky"
            case .linkedin: "LinkedIn"
            case .github: "GitHub"
            case .scholar: "Scholar"
            case .substack: "Substack"
            case .youtube: "YouTube"
            case .lesswrong: "LessWrong"
            case .huggingface: "HF"
            case .other: "Link"
            }
        }

        /// Its place among the keys: the conference's profile and schedule first, on every card that has them, then
        /// X, then their own site, then the rest in the file's order.
        var rank: Int {
            switch self {
            case .profile: 0
            case .schedule: 1
            case .x: 2
            case .site: 3
            default: 4
            }
        }
    }

    let kind: Kind
    let url: URL
    var label = ""

    var id: String { url.absoluteString }

    /// The link as a line of text: its label, else its address without the scheme.
    var shown: String { label.isEmpty ? PersonLinks.address(url) : label }
}

enum PersonLinks {
    /// A web address (http or https, with a host) from text as written, else nil: nothing else is ever opened.
    static func web(_ raw: String) -> URL? {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: text), let scheme = url.scheme?.lowercased(), scheme == "https" || scheme == "http",
              let host = url.host(), !host.isEmpty else { return nil }
        return url
    }

    /// `example.org/path`: the address without its scheme, `www.` or a trailing slash.
    static func address(_ url: URL) -> String {
        var host = url.host() ?? ""
        if host.lowercased().hasPrefix("www.") { host = String(host.dropFirst(4)) }
        let path = url.path()
        return host + (path == "/" ? "" : path.hasSuffix("/") ? String(path.dropLast()) : path)
    }

    /// The same page however written: no scheme or `www.`, twitter.com as x.com, no trailing slash, any case.
    static func key(_ url: URL) -> String {
        var host = (url.host() ?? "").lowercased()
        if host.hasPrefix("www.") { host = String(host.dropFirst(4)) }
        if host == "twitter.com" || host == "mobile.twitter.com" { host = "x.com" }
        var path = url.path()
        while path.hasSuffix("/") { path.removeLast() }
        let query = url.query().map { "?" + $0 } ?? ""
        return (host + path + query).lowercased()
    }

    /// What kind of page an address is, by its host: X, Bluesky, LinkedIn, GitHub (a `github.io` page is a site),
    /// Scholar, Substack, YouTube, LessWrong, Hugging Face; else a site when it is the root of its host, else other.
    static func kind(of url: URL) -> PersonLink.Kind {
        var host = (url.host() ?? "").lowercased()
        if host.hasPrefix("www.") { host = String(host.dropFirst(4)) }
        func on(_ domain: String) -> Bool { host == domain || host.hasSuffix("." + domain) }
        if on("x.com") || on("twitter.com") { return .x }
        if on("bsky.app") || on("bsky.social") { return .bluesky }
        if on("linkedin.com") { return .linkedin }
        if on("github.io") { return .site }
        if on("github.com") { return .github }
        if host.hasPrefix("scholar.google.") { return .scholar }
        if on("substack.com") { return .substack }
        if on("youtube.com") || host == "youtu.be" { return .youtube }
        if on("lesswrong.com") { return .lesswrong }
        if on("huggingface.co") { return .huggingface }
        let path = url.path()
        return path.isEmpty || path == "/" ? .site : .other
    }

    /// Every link of a person, each page once, in the order of the keys (`Kind.rank`, the file's order within a rank).
    /// With `person.links` from the server: those (a talk's page labelled with its title), plus their page on the
    /// ticket site when the list has no profile and each talk's page the list does not hold. Without: those pages, the
    /// links on their ticket-site profile, and their handles.
    static func of(_ person: Person) -> [PersonLink] {
        var found: [PersonLink] = []
        if let page = person.siteProfile.flatMap({ web($0.url) }) {
            found.append(PersonLink(kind: .profile, url: page, label: "Conference profile"))
        }
        for talk in person.talks {
            if let page = web(talk.url) {
                found.append(PersonLink(kind: .schedule, url: page, label: talk.title.isEmpty ? "Talk" : talk.title))
            }
        }
        var all: [PersonLink]
        if person.links.isEmpty {
            let theirs = (person.siteProfile?.links ?? []).compactMap(web).map {
                PersonLink(kind: kind(of: $0), url: $0, label: address($0))
            }
            all = found + theirs + handles(person.handles)
        } else {
            // Their profile when the list has none; each talk's page when the list does not hold that page. A talk's
            // key reads as its title, not the file's label (written in the conference's time, not the phone's).
            let given = Set(person.links.map(\.kind)), pages = Set(person.links.map { key($0.url) })
            let titles = Dictionary(found.filter { $0.kind == .schedule }.map { (key($0.url), $0.label) },
                                    uniquingKeysWith: { first, _ in first })
            all = person.links.map { link in
                guard link.kind == .schedule else { return link }
                return PersonLink(kind: .schedule, url: link.url, label: titles[key(link.url)] ?? "Talk")
            } + found.filter { $0.kind == .profile ? !given.contains(.profile) : !pages.contains(key($0.url)) }
        }
        var seen = Set<String>()
        let unique = all.filter { seen.insert(key($0.url)).inserted }
        return unique.enumerated().sorted { a, b in
            (a.element.kind.rank, a.offset) < (b.element.kind.rank, b.offset)
        }.map(\.element)
    }

    // MARK: handles, as the people file writes them

    /// Links read from a `handles` line ("X @zz_test_handle; LessWrong zz-test-handle; LinkedIn zz-test",
    /// "@zz_test_handle (X, protected account), zz-test-handle.example, GitHub zz_test_handle", "zz_test_handle (GitHub), zz-test.example"): each part, split at
    /// `;` and `,` outside brackets and quotes, is a platform then a handle, a handle then its platform in brackets, or
    /// an address. Anything else ("X not found", "company X @weldworks", a display name in quotes) is left out.
    static func handles(_ line: String) -> [PersonLink] {
        parts(line).compactMap(link)
    }

    /// The platform named by `words` (lowercased), as a maker of its link from a handle; nil for any other words.
    private static func platform(_ words: String) -> ((String) -> PersonLink?)? {
        switch words {
        case "x", "twitter": { h in profile(.x, "https://x.com/\(h)", "@" + h) }
        case "github": { h in profile(.github, "https://github.com/\(h)", h) }
        case "lesswrong": { h in profile(.lesswrong, "https://www.lesswrong.com/users/\(h)", h) }
        case "hugging face", "huggingface": { h in profile(.huggingface, "https://huggingface.co/\(h)", h) }
        case "linkedin": { h in profile(.linkedin, "https://www.linkedin.com/in/\(h)", h) }
        case "substack": { h in profile(.substack, "https://substack.com/@\(h)", "@" + h) }
        case "bluesky": { h in profile(.bluesky, "https://bsky.app/profile/\(h)", "@" + h) }
        case "youtube": { h in profile(.youtube, "https://www.youtube.com/@\(h)", "@" + h) }
        case "medium": { h in profile(.other, "https://medium.com/@\(h)", "Medium @" + h) }
        default: nil
        }
    }

    private static func profile(_ kind: PersonLink.Kind, _ address: String, _ label: String) -> PersonLink? {
        web(address).map { PersonLink(kind: kind, url: $0, label: label) }
    }

    /// A handle as written: `@name` or `name` of letters, digits, `_`, `.` and `-`; the `@` dropped.
    private static func handle(_ token: String) -> String? {
        let bare = token.hasPrefix("@") ? String(token.dropFirst()) : token
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "_.-"))
        guard !bare.isEmpty, bare.count <= 64, bare.unicodeScalars.allSatisfy(allowed.contains),
              bare.unicodeScalars.allSatisfy(\.isASCII) else { return nil }
        return bare
    }

    /// An address written without its scheme (`zz-test-handle.example`, `github.com/zz_test_handle`, `blog.example.com`), as a link.
    private static func addressLink(_ token: String) -> PersonLink? {
        let bare = token.trimmingCharacters(in: CharacterSet(charactersIn: ".,;:"))
        let host = bare.split(separator: "/").first.map(String.init) ?? ""
        let labels = host.split(separator: ".")
        guard labels.count >= 2, let tld = labels.last, tld.count >= 2, tld.allSatisfy(\.isLetter),
              !bare.hasPrefix("@"), let url = web(bare.contains("://") ? bare : "https://" + bare) else { return nil }
        return PersonLink(kind: kind(of: url), url: url, label: address(url))
    }

    private static func link(_ part: String) -> PersonLink? {
        // What a bracket says comes after the handle: "@zz_test_handle (X, protected account)", "zz_test_handle (GitHub, PyPI)".
        var head = part
        var bracket = ""
        if let open = part.firstIndex(of: "(") {
            head = String(part[..<open])
            let rest = part[part.index(after: open)...]
            bracket = String(rest.prefix { $0 != ")" })
        }
        let words = head.split(whereSeparator: \.isWhitespace).map(String.init)
        if words.isEmpty { return nil }
        let lowered = part.lowercased()
        if lowered.contains("not found") || lowered.contains("formerly") && words.count > 1 { return nil }
        // A handle, then its platform in brackets.
        if words.count == 1 {
            let named = bracket.split(separator: ",").first.map {
                $0.trimmingCharacters(in: .whitespaces).lowercased()
            } ?? ""
            if let make = platform(named), let h = handle(words[0]) { return make(h) }
            if bracket.isEmpty || named.hasPrefix("substack") || named.hasPrefix("also") {
                return addressLink(words[0])
            }
            return nil
        }
        // A platform, then a handle ("X @zz_test_handle", "Hugging Face ZzTestHandle").
        for size in [2, 1] where words.count == size + 1 {
            let named = words[0..<size].joined(separator: " ").lowercased()
            if let make = platform(named), let h = handle(words[size]) { return make(h) }
        }
        return nil
    }

    /// `line` split at `;` and `,` outside brackets and quotes, each part trimmed, empty ones left out.
    private static func parts(_ line: String) -> [String] {
        var out: [String] = []
        var current = ""
        var depth = 0
        var quoted = false
        for ch in line {
            switch ch {
            case "(": depth += 1
            case ")": depth = max(0, depth - 1)
            case "\"", "\u{201C}", "\u{201D}": quoted.toggle()
            default: break
            }
            if (ch == ";" || ch == ","), depth == 0, !quoted {
                out.append(current)
                current = ""
            } else {
                current.append(ch)
            }
        }
        out.append(current)
        return out.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    }
}
