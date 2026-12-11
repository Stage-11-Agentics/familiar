import UIKit
import XCTest

/// T4P, "A person's photo, on the phone" (PROTOCOL.md, "The iPhone app", w4).
final class T4PPhonePhoto: FamiliarCheck {
    /// What one read of the screen shows of one person: how many `person.<slug>` cards, the frame of every
    /// `person.<slug>.photo` element (wherever it is), and every other image element inside one of that person's cards.
    struct PersonLook: Equatable {
        struct Picture: Equatable {
            let id: String
            let label: String
            let frame: CGRect
        }

        var cards = 0
        var photos: [CGRect] = []
        var images: [Picture] = []

        var fields: [String: Any] {
            ["cards": cards, "photos": photos.map(box),
             "images": images.map { ["id": $0.id, "label": $0.label, "frame": box($0.frame)] as [String: Any] }]
        }
    }

    /// A personal session (FAMILIAR_AUTOSTART) whose scripted transcript names the people of CHECK_SLUGS
    /// (comma-separated). Once live, reads the screen every CHECK_POLL s for CHECK_WATCH_SECONDS and reports
    /// `person_state` {slug, cards, photos: [[x, y, w, h]], images: [{id, label, frame}]} whenever what it shows of a
    /// person changes. While a `person.<slug>.photo` with a non-zero frame shows and no sample of that slug has yet
    /// shown the photo, it samples the screen's pixels inside it (at most CHECK_PIXEL_TRIES times per slug) and
    /// reports `photo_pixels` {slug, top, bottom, frame}: the mean luminance (0 to 255) of a patch a quarter and three
    /// quarters of the way down; (w13) only a photo lying whole inside the feed's frame, on screen (the feed holds every
    /// card of the day, and a card moved down past the stage keeps its elements in the tree). Taps nothing but the Menu
    /// and `session.end` (w13: End is in the Menu). Reports `live`, `person_state`, `photo_pixels`, `watched`,
    /// `menu_open`, `end`.
    func testPersonPhotos() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let slugs = param("SLUGS", "").split(separator: ",").map { String($0) }
        let poll = number("POLL", 0.3)
        let tries = Int(number("PIXEL_TRIES", 6))
        let contrast = number("CONTRAST", 60)
        let until = Date().addingTimeInterval(number("WATCH_SECONDS", 46))
        var last: [String: PersonLook] = [:]
        var samples: [String: Int] = [:]
        var drawn: Set<String> = []
        while Date() < until {
            guard let read = readPeople(slugs) else { return }
            let at = Date()
            for slug in slugs {
                let now = read.looks[slug] ?? PersonLook()
                guard now != (last[slug] ?? PersonLook()) else { continue }
                last[slug] = now
                var row = now.fields
                row["slug"] = slug
                report("person_state", row, at: at)
            }
            let due = slugs.compactMap { slug -> (String, CGRect)? in
                guard !drawn.contains(slug), samples[slug, default: 0] < tries,
                      let frame = read.looks[slug]?.photos.first(where: { (f: CGRect) -> Bool in
                          f.width >= 4 && f.height >= 4 && (read.feed?.insetBy(dx: -1, dy: -1).contains(f) ?? true) })
                else { return nil }
                return (slug, frame)
            }
            if !due.isEmpty, let cg = XCUIScreen.main.screenshot().image.cgImage {
                let taken = Date()
                let scale = CGFloat(cg.width) / max(1, read.screen.width)
                for (slug, frame) in due {
                    samples[slug, default: 0] += 1
                    let top = luminance(cg, patch(frame, down: 0.25), scale: scale)
                    let bottom = luminance(cg, patch(frame, down: 0.75), scale: scale)
                    report("photo_pixels", ["slug": slug, "top": top ?? -1, "bottom": bottom ?? -1,
                                            "frame": box(frame)], at: taken)
                    if let top, let bottom, bottom - top >= contrast { drawn.insert(slug) }
                }
            }
            pause(poll)
        }
        report("watched")
        endSession()
    }

    /// One read of the screen (one snapshot of the app's tree, three tries as `look()` makes): each slug's look, the
    /// screen's frame in points and (w13) the feed's. nil (and a failure) when the snapshot fails three times running.
    func readPeople(_ slugs: [String]) -> (screen: CGRect, feed: CGRect?, looks: [String: PersonLook])? {
        var root: (any XCUIElementSnapshot)?
        var problem = ""
        for attempt in 0..<3 {
            do {
                root = try app.snapshot()
                break
            } catch {
                problem = "\(error)"
                if attempt < 2 { pause(0.2) }
            }
        }
        guard let root else {
            report("snapshot_failed", ["error": problem])
            XCTFail("could not read the app's screen (snapshot failed 3 times: \(problem))")
            return nil
        }
        let wanted = Set(slugs)
        var looks: [String: PersonLook] = [:]
        var feed: CGRect?
        func walk(_ node: any XCUIElementSnapshot, card: String?) {
            var card = card
            if node.identifier == "feed", feed == nil { feed = node.frame }
            if node.identifier.hasPrefix("person.") {
                let rest = String(node.identifier.dropFirst("person.".count))
                if wanted.contains(rest) {
                    looks[rest, default: PersonLook()].cards += 1
                    card = rest
                } else if rest.hasSuffix(".photo"), wanted.contains(String(rest.dropLast(".photo".count))) {
                    looks[String(rest.dropLast(".photo".count)), default: PersonLook()].photos.append(node.frame)
                    return  // what the photo element holds is the photo
                }
            }
            if let card, node.elementType == .image {
                looks[card, default: PersonLook()].images.append(
                    PersonLook.Picture(id: node.identifier, label: node.label, frame: node.frame))
            }
            for child in node.children { walk(child, card: card) }
        }
        walk(root, card: nil)
        return (root.frame, feed, looks)
    }
}

/// A rectangle as [x, y, width, height] in whole points.
private func box(_ r: CGRect) -> [Double] {
    [r.minX, r.minY, r.width, r.height].map { Double($0.rounded()) }
}

/// A patch of `frame` centered `down` of the way from its top: 30% of its width, 12% of its height.
private func patch(_ frame: CGRect, down: CGFloat) -> CGRect {
    let size = CGSize(width: frame.width * 0.3, height: frame.height * 0.12)
    return CGRect(x: frame.midX - size.width / 2, y: frame.minY + frame.height * down - size.height / 2,
                  width: size.width, height: size.height)
}

/// The mean luminance (0 to 255, Rec. 709 weights) of the screenshot's pixels inside `rect`, given in points of
/// `scale` pixels each; nil when the rectangle holds no pixel.
private func luminance(_ cg: CGImage, _ rect: CGRect, scale: CGFloat) -> Double? {
    let pixels = CGRect(x: rect.minX * scale, y: rect.minY * scale, width: rect.width * scale,
                        height: rect.height * scale).integral
        .intersection(CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
    guard !pixels.isNull, pixels.width >= 1, pixels.height >= 1, let crop = cg.cropping(to: pixels) else { return nil }
    let w = Int(pixels.width), h = Int(pixels.height)
    var bytes = [UInt8](repeating: 0, count: w * h * 4)
    let drew = bytes.withUnsafeMutableBytes { buffer -> Bool in
        guard let ctx = CGContext(data: buffer.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                  space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return false }
        ctx.draw(crop, in: CGRect(x: 0, y: 0, width: w, height: h))
        return true
    }
    guard drew else { return nil }
    var sum = 0.0
    for i in stride(from: 0, to: bytes.count, by: 4) {
        sum += 0.2126 * Double(bytes[i]) + 0.7152 * Double(bytes[i + 1]) + 0.0722 * Double(bytes[i + 2])
    }
    return sum / Double(w * h)
}
