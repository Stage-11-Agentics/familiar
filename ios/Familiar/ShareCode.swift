import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import UIKit

/// (w14) A code to scan, for sharing one thing directly (Atin, Dec 2: sharing "quick and nearly everywhere", each share
/// a direct link to the thing itself, never a generic share page): any string as a QR code (a web address, a vCard),
/// full width on white with its quiet zone, a title under it and an optional line under that, a small status line,
/// and DONE (with an optional key before it). The screen is at full brightness while it shows and goes back as it was
/// when it leaves, or when the app leaves the front.
///
/// Every band has a fixed height, so nothing moves whatever it holds. Identifiers default to `share.code`,
/// `share.title`, `share.caption`, `share.status` and `share.done`; a caller may name its own (`IDs`). The code's label
/// is `label`, and in Debug builds its value is the string it encodes.
struct ShareCode: View {
    /// The accessibility identifiers of the parts.
    struct IDs {
        var code: String
        var title: String
        var caption: String
        var status: String
        var done: String

        init(code: String, title: String, caption: String, status: String, done: String) {
            self.code = code
            self.title = title
            self.caption = caption
            self.status = status
            self.done = done
        }

        /// `<prefix>.code`, `<prefix>.title`, `<prefix>.caption`, `<prefix>.status`, `<prefix>.done`.
        init(prefix: String) {
            self.init(code: "\(prefix).code", title: "\(prefix).title", caption: "\(prefix).caption",
                      status: "\(prefix).status", done: "\(prefix).done")
        }
    }

    /// A key beside DONE, before it.
    struct Key {
        let title: String
        let id: String
        let action: () -> Void
    }

    /// What the code holds; empty while it is not known yet (the square stays white and says so).
    let payload: String
    let title: String
    var caption: String?
    var status = ""
    /// The code's accessibility label.
    var label = "Code"
    var ids = IDs(prefix: "share")
    var key: Key?
    let onDone: () -> Void

    @Environment(\.scenePhase) private var phase

    /// White on each side of the code inside its element (its quiet zone, with the generator's own module), and the
    /// white band's margin around the element.
    static let quiet: CGFloat = 10
    static let margin: CGFloat = 12
    private static let titleHeight: CGFloat = 46
    /// Room for a long line (the bench's longest, about 230 characters) under the code.
    private static let captionLines = 6
    private static let captionSize: CGFloat = 15
    private static let statusHeight: CGFloat = 30
    private static let keysHeight: CGFloat = 52

    var body: some View {
        GeometryReader { geometry in
            let rest = Self.titleHeight + captionHeight + Self.statusHeight + Self.keysHeight + 16
            // As wide as the screen, unless that leaves no room for the rest (a small phone).
            let side = max(160, min(geometry.size.width, geometry.size.height - rest))
            VStack(spacing: 0) {
                ZStack {
                    Color.white
                    square(side - 2 * Self.margin)
                }
                .frame(width: geometry.size.width, height: side)
                Text(title)
                    .font(Theme.sans(28, .semibold))
                    .foregroundStyle(Theme.text)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .padding(.horizontal, 16)
                    .frame(maxWidth: .infinity, minHeight: Self.titleHeight, maxHeight: Self.titleHeight,
                           alignment: .bottomLeading)
                    .accessibilityIdentifier(ids.title)
                Text(caption ?? "")
                    .font(Theme.sans(Self.captionSize))
                    .foregroundStyle(Theme.text)
                    .lineLimit(Self.captionLines)
                    .minimumScaleFactor(0.85)
                    .padding(.horizontal, 16)
                    .padding(.top, 6)
                    .frame(maxWidth: .infinity, minHeight: captionHeight, maxHeight: captionHeight,
                           alignment: .topLeading)
                    .accessibilityHidden(caption == nil)
                    .accessibilityLabel(caption ?? "")
                    .accessibilityIdentifier(caption == nil ? "" : ids.caption)
                Caption(status.isEmpty ? " " : status, size: 11, color: Theme.text2)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .padding(.horizontal, 16)
                    .frame(maxWidth: .infinity, minHeight: Self.statusHeight, maxHeight: Self.statusHeight,
                           alignment: .leading)
                    .accessibilityLabel(status)
                    .accessibilityIdentifier(ids.status)
                HStack(spacing: 8) {
                    if let key {
                        Button(key.title, action: key.action)
                            .buttonStyle(FlatButtonStyle(height: Self.keysHeight))
                            .accessibilityIdentifier(key.id)
                    }
                    Button("Done", action: onDone)
                        .buttonStyle(FlatButtonStyle(inverted: true, height: Self.keysHeight))
                        .accessibilityIdentifier(ids.done)
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
            }
        }
        .onAppear { Brightness.up() }
        .onDisappear { Brightness.restore() }
        .onChange(of: phase) {
            if phase == .active { Brightness.up() } else { Brightness.restore() }
        }
    }

    /// The caption's fixed place: `captionLines` lines, kept whether or not there is one.
    private var captionHeight: CGFloat {
        (UIFont.systemFont(ofSize: Self.captionSize).lineHeight * CGFloat(Self.captionLines)).rounded(.up) + 8
    }

    /// The code in its square, drawn without smoothing; while the payload is not known, the white square alone.
    @ViewBuilder
    private func square(_ side: CGFloat) -> some View {
        if !payload.isEmpty, let image = Self.image(for: payload) {
            Image(uiImage: image)
                .interpolation(.none)
                .resizable()
                .scaledToFit()
                .padding(Self.quiet)
                .frame(width: side, height: side)
                .background(Color.white)
                .accessibilityElement(children: .ignore)
                .accessibilityAddTraits(.isImage)
                .accessibilityLabel(label)
                #if DEBUG
                .accessibilityValue(payload)
                #endif
                .accessibilityIdentifier(ids.code)
        } else {
            Text("Waiting for the code")
                .font(Theme.mono(12, .semibold))
                .foregroundStyle(Color.black.opacity(0.45))
                .frame(width: side, height: side)
        }
    }

    // MARK: the code

    /// The last code drawn, so a view redrawn with the same payload does not make it again.
    private static var drawn: (payload: String, image: UIImage?)?

    private static func image(for payload: String) -> UIImage? {
        if let drawn, drawn.payload == payload { return drawn.image }
        let image = qr(payload)
        drawn = (payload, image)
        return image
    }

    /// The QR code of `payload` (its UTF-8 bytes): Core Image's generator at correction level M, with the generator's
    /// own one-module margin, scaled by a whole number with no smoothing, so every module is a crisp square. Nil when
    /// the payload is too long for a code.
    /// Modules of white around the code, in the image.
    nonisolated static let quietModules: CGFloat = 4

    nonisolated static func qr(_ payload: String, scale: CGFloat = 12) -> UIImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(payload.utf8)
        filter.correctionLevel = "M"
        guard let output = filter.outputImage else { return nil }
        // Four modules of white on every side, the quiet zone scanners need, in the image itself: whatever is drawn
        // around it (the stripes of the paused state), the code keeps its own.
        let white = CIImage(color: .white).cropped(to: output.extent.insetBy(dx: -quietModules, dy: -quietModules))
        let scaled = output.composited(over: white).samplingNearest()
            .transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        guard let cg = CIContext().createCGImage(scaled, from: scaled.extent) else { return nil }
        return UIImage(cgImage: cg)
    }

    /// *(w13 My Card)* The code of `payload` alone, for a view whose own white is its quiet zone (My Card's band):
    /// no margin, each module `pixels(<modules a side>)` pixels square, a whole number with no smoothing. Nil when the
    /// payload is too long for a code.
    nonisolated static func bare(_ payload: String, pixels: (Int) -> Int) -> CGImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(payload.utf8)
        filter.correctionLevel = "M"
        guard let output = filter.outputImage else { return nil }
        let code = output.cropped(to: output.extent.insetBy(dx: 1, dy: 1))   // less the generator's one-module margin
        let scale = CGFloat(max(1, pixels(Int(code.extent.width))))
        let scaled = code.samplingNearest().transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        return CIContext().createCGImage(scaled, from: scaled.extent)
    }
}

/// (w14) The screen's brightness while a code shows: full, then back to what it was. One saved value for the app (one
/// code shows at a time); a second `up` before `restore` keeps the first saved value.
@MainActor
enum Brightness {
    private static var saved: CGFloat?

    static func up() {
        guard saved == nil, let screen else { return }
        saved = screen.brightness
        screen.brightness = 1
    }

    static func restore() {
        guard let value = saved else { return }
        saved = nil
        screen?.brightness = value
    }

    /// The screen of the window scene in front; none outside the app (a hostless probe has no application).
    private static var screen: UIScreen? {
        guard Bundle.main.bundleURL.pathExtension == "app" else { return nil }
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return (scenes.first { $0.activationState == .foregroundActive } ?? scenes.first)?.screen
    }
}
