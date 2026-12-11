import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import WebKit

/// (w14) A talk page, as a `page` card carries it (PROTOCOL.md, "Talk pages"): his copy on the server, and the public
/// address once shared.
struct PageRef: Equatable {
    let id: String
    let title: String
    /// His copy on the session's server (`read_url` resolved against its origin), or nil when the page is not made.
    let readURL: URL?
    /// `POST /pages/<id>/share` on the session's server.
    let shareURL: URL?
    /// The public address once shared, else nil.
    let url: String?
    /// How many names and terms the page was unsure of (they are marked in his copy, the first at `#unsure-1`).
    let unsure: Int

    /// Reads a card's `page`, resolving the server's paths with `origin`.
    static func parse(_ any: Any?, origin: (String) -> URL?) -> PageRef? {
        guard let page = any as? [String: Any], let id = page["id"] as? String, !id.isEmpty,
              let escaped = id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) else { return nil }
        return PageRef(id: id, title: page["title"] as? String ?? "",
                       readURL: (page["read_url"] as? String).flatMap(origin),
                       shareURL: origin("/pages/\(escaped)/share"),
                       url: (page["url"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                       unsure: (page["unsure"] as? NSNumber)?.intValue ?? 0)
    }
}

/// (w14) READ and SHARE CODE, directly under a page card's words in full (W12 Settings' placement, the same in 0.8):
/// two cells of half the width, 44 pt high, READ first. The accent is on READ until he has opened his copy, then on
/// SHARE CODE; neither label changes. READ opens his copy over the card as a person's link does. SHARE CODE asks the
/// server to put the page on the host and shows its address as a code over the whole screen; but while names are
/// unsure and he has not opened READ, it first opens his copy at the first unsure name with SHARE ANYWAY at the foot,
/// so a misheard name never goes out unseen (the Captain, Wed Dec 2, 11:54 PM).
struct PageKeys: View {
    let page: PageRef
    let open: (URL) -> Void

    @AppStorage private var read: Bool
    /// The page's public address once a share answered with it, kept by page id above every view (and across a
    /// relaunch): the code shows at once when he opens it again, even with the server out of reach, and a page once
    /// shared is never reviewed again.
    @AppStorage private var shared: String
    @State private var sharing = false
    @State private var reviewing = false

    init(page: PageRef, open: @escaping (URL) -> Void) {
        self.page = page
        self.open = open
        _read = AppStorage(wrappedValue: false, "familiar.page.read.\(page.id)")
        _shared = AppStorage(wrappedValue: "", "familiar.page.url.\(page.id)")
    }

    /// The address known on this phone: the card's own, else the one a share answered with.
    private var known: String? { page.url ?? (shared.isEmpty ? nil : shared) }

    var body: some View {
        HStack(spacing: 8) {
            Button {
                guard let url = page.readURL else { return }
                read = true
                open(url)
            } label: { face("Read", lit: !read) }
            .buttonStyle(.plain)
            .disabled(page.readURL == nil)
            .accessibilityIdentifier("full.page.read")
            Button {
                if page.unsure > 0 && !read && known == nil { reviewing = true } else { sharing = true }
            } label: { face("Share code", lit: read) }
                .buttonStyle(.plain)
                .disabled(page.shareURL == nil)
                .accessibilityIdentifier("full.page.share")
        }
        .fullScreenCover(isPresented: $sharing) {
            PageCode(page: page, known: known, keep: { shared = $0 }) { sharing = false }
        }
        .fullScreenCover(isPresented: $reviewing) {
            PageReview(page: page, keep: { shared = $0 }) { reviewing = false }
        }
    }

    private func face(_ title: String, lit: Bool) -> some View {
        Text(title.uppercased())
            .font(Theme.mono(12, .semibold))
            .tracking(0.6)
            .foregroundStyle(lit ? Theme.onAccent : Theme.text)
            .frame(maxWidth: .infinity, minHeight: 44, maxHeight: 44)
            .background(lit ? Theme.accent : Theme.field)
            .overlay(Rectangle().stroke(lit ? Theme.accent : Theme.edge, lineWidth: 1))
            .contentShape(Rectangle())
    }
}

/// (w14) His copy at the first name the page was unsure of (each one marked), CLOSE top left, and the app's own bar at
/// the foot, 64 pt, with one key the full width in the accent: SHARE ANYWAY, which shares the page and puts its code in
/// the view's place (W12 Settings' placement).
struct PageReview: View {
    let page: PageRef
    let keep: (String) -> Void
    let done: () -> Void

    @State private var sharing = false

    var body: some View {
        if sharing {
            PageCode(page: page, known: nil, keep: keep, done: done)
        } else {
            VStack(spacing: 0) {
                HStack {
                    Button("CLOSE") { done() }
                        .font(Theme.mono(13, .semibold))
                        .foregroundStyle(Theme.text)
                        .frame(minWidth: 88, minHeight: 44, alignment: .leading)
                        .accessibilityIdentifier("page.review.close")
                    Spacer()
                    Caption("\(page.unsure) to check", size: 11, color: Theme.accent)
                }
                .padding(.horizontal, 16)
                .background(Theme.surface)
                PageWeb(url: anchored)
                    .accessibilityIdentifier("page.review.web")
                Button { sharing = true } label: {
                    Text("SHARE ANYWAY")
                        .font(Theme.mono(13, .semibold))
                        .tracking(0.6)
                        .foregroundStyle(Theme.onAccent)
                        .frame(maxWidth: .infinity, minHeight: 64, maxHeight: 64)
                        .background(Theme.accent)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("page.share_anyway")
            }
            .background(Theme.surface.ignoresSafeArea())
            #if DEBUG
            .background(alignment: .topLeading) {
                Rectangle().fill(Color.clear).frame(width: 1, height: 1)
                    .accessibilityElement()
                    .accessibilityLabel("Web")
                    .accessibilityValue(anchored?.absoluteString ?? "")
                    .accessibilityIdentifier("page.review.url")
            }
            #endif
        }
    }

    private var anchored: URL? {
        guard let url = page.readURL, var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return nil
        }
        parts.fragment = "unsure-1"
        return parts.url
    }
}

/// (w14) His copy in a web view of the app's own, so the bar can sit under it (a Safari view cannot share the screen).
struct PageWeb: UIViewRepresentable {
    let url: URL?

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let view = WKWebView(frame: .zero, configuration: config)
        view.isOpaque = false
        if let url { view.load(URLRequest(url: url)) }
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}
}

/// (w14) The page's address as a QR code, dark on white over the whole screen, CLOSE top left. While the server puts
/// the page on the host the code's place is held at full size with WAITING, so nothing moves when it arrives. The
/// screen is at full brightness while it shows.
struct PageCode: View {
    let page: PageRef
    /// The address already known on this phone, shown at once; the share still goes to the server to refresh it.
    let known: String?
    /// Keeps the address a share answered with, by page id.
    let keep: (String) -> Void
    let done: () -> Void

    @State private var address: String?
    @State private var status = "Waiting"
    @State private var brightness: CGFloat?
    @Environment(\.scenePhase) private var phase

    var body: some View {
        GeometryReader { geo in
            let side = min(geo.size.width - 48, geo.size.height - 260)
            VStack(spacing: 16) {
                HStack {
                    Button("CLOSE") { done() }
                        .font(Theme.mono(13, .semibold))
                        .foregroundStyle(Color.black)
                        .frame(minWidth: 88, minHeight: 44, alignment: .leading)
                        .accessibilityIdentifier("page.close")
                    Spacer()
                }
                Text(page.title)
                    .font(Theme.sans(20, .medium))
                    .foregroundStyle(Color.black)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, minHeight: 52, alignment: .topLeading)
                    .accessibilityIdentifier("page.title")
                ZStack {
                    Color.white
                    if let address, let image = Self.code(address) {
                        Image(uiImage: image)
                            .interpolation(.none)
                            .resizable()
                            .scaledToFit()
                            .accessibilityLabel("Talk page code")
                            .accessibilityValue(Self.debugValue(address))
                            .accessibilityIdentifier("page.code")
                    } else {
                        Rectangle().stroke(Color.black.opacity(0.15), lineWidth: 1)
                    }
                }
                .frame(width: side, height: side)
                Text(status.uppercased())
                    .font(Theme.mono(12, .semibold))
                    .foregroundStyle(Color.black.opacity(0.6))
                    .frame(maxWidth: .infinity, minHeight: 36, alignment: .top)
                    .multilineTextAlignment(.center)
                    .accessibilityIdentifier("page.status")
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 24)
            .padding(.top, 8)
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .background(Color.white.ignoresSafeArea())
        .task { await share() }
        .onAppear { bright(true) }
        .onDisappear { bright(false) }
        .onChange(of: phase) { _, now in bright(now == .active) }
    }

    /// Asks the server to share the page (again is the same address) and shows its address, or why not.
    private func share() async {
        if let url = known {
            address = url
            status = "Talk page"
        }
        guard let target = page.shareURL else { status = "No server"; return }
        var request = URLRequest(url: target)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = Data("{}".utf8)
        request.timeoutInterval = 25
        guard let (data, response) = try? await URLSession.shared.data(for: request) else {
            status = address == nil ? "The server did not answer" : "Talk page"
            return
        }
        let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
        if (response as? HTTPURLResponse)?.statusCode == 200, let url = body["url"] as? String, !url.isEmpty {
            address = url
            status = "Talk page"
            keep(url)
            return
        }
        if body["reason"] as? String == "gone" {
            address = nil                                 // taken down: its code never shows again
            keep("")
        } else if address != nil {
            return                                        // the known address still stands
        }
        status = switch body["reason"] as? String {
        case "no_host", "no_key": "Sharing is not set up on the server"
        case "gone": "This page was taken down"
        case "not_made": "The page is not made"
        case "off": "Talk pages are off on the server"
        default: "The host did not take the page"
        }
    }

    private func bright(_ on: Bool) {
        let screen = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.screen }.first
        if on, brightness == nil, let screen {
            brightness = screen.brightness
            screen.brightness = 1
        } else if !on, let saved = brightness {
            screen?.brightness = saved
            brightness = nil
        }
    }

    /// The address as a QR code (level M), four modules of white around it, scaled by a whole number without smoothing.
    static func code(_ text: String) -> UIImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let raw = filter.outputImage else { return nil }
        let padded = raw.transformed(by: CGAffineTransform(translationX: 4, y: 4))
            .composited(over: CIImage(color: .white).cropped(to: raw.extent.insetBy(dx: -4, dy: -4).offsetBy(dx: 4, dy: 4)))
        let scaled = padded.transformed(by: CGAffineTransform(scaleX: 12, y: 12))
        guard let cg = CIContext().createCGImage(scaled, from: scaled.extent) else { return nil }
        return UIImage(cgImage: cg)
    }

    private static func debugValue(_ address: String) -> String {
        #if DEBUG
        return address
        #else
        return ""
        #endif
    }
}
