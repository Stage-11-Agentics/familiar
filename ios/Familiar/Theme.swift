import SwiftUI

/// Datasheet Mono, as prototype/index.html sets it for the phone (dark).
enum Theme {
    static let surface = Color(hex: 0x111214)
    static let field = Color(hex: 0x0C0D0F)
    static let chip = Color(hex: 0x1A1B1F)
    static let edge = Color(hex: 0x2C2E33)
    static let ruleSoft = Color(hex: 0x1F2024)
    static let ink = Color.white
    static let text = Color.white.opacity(0.92)
    static let text2 = Color.white.opacity(0.58)
    static let dim = Color.white.opacity(0.40)
    static let accent = Color(hex: 0xFF4F1F)
    /// The record key's dot (w6): red, as recording reads everywhere; the accent stays the off-the-record signal.
    static let recording = Color(hex: 0xFF3B30)
    static let onAccent = Color(hex: 0x111214)
    static let invBg = Color.white
    static let invFg = Color(hex: 0x111214)

    static func mono(_ size: CGFloat, _ weight: Font.Weight = .medium) -> Font {
        .system(size: size, weight: weight, design: .monospaced)
    }

    static func sans(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight)
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255)
    }
}

/// The small uppercase mono label used across the prototype (`.lbl`, `.plac`).
struct Caption: View {
    let text: String
    var size: CGFloat = 10.5
    var color: Color = Theme.text2

    init(_ text: String, size: CGFloat = 10.5, color: Color = Theme.text2) {
        self.text = text
        self.size = size
        self.color = color
    }

    var body: some View {
        Text(text.uppercased())
            .font(Theme.mono(size))
            .tracking(size * 0.06)
            .foregroundStyle(color)
    }
}

/// A square marker (`.sq`): outlined, filled, or live (accent).
struct Square: View {
    enum Fill { case empty, on, live }
    var fill: Fill = .empty
    var size: CGFloat = 9

    var body: some View {
        Rectangle()
            .fill(fill == .live ? Theme.accent : fill == .on ? Theme.ink : .clear)
            .overlay(Rectangle().stroke(fill == .live ? Theme.accent : Theme.ink, lineWidth: 1))
            .frame(width: size, height: size)
    }
}

/// A zone heading: a lettered box, a title, and a rule to the edge.
struct Zone: View {
    let letter: String
    let title: String

    var body: some View {
        HStack(spacing: 8) {
            Text(letter)
                .font(Theme.mono(10, .semibold))
                .foregroundStyle(Theme.text)
                .frame(width: 16, height: 16)
                .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
            Caption(title)
            Rectangle().fill(Theme.edge).frame(height: 1)
        }
        .padding(.top, 18)
        .padding(.bottom, 10)
    }
}

/// A flat, square button in the prototype's `.btn` style. A key whose accessibility value a check reads passes its
/// title already in capitals with `uppercase: false`: the style's text case reaches the value too.
struct FlatButtonStyle: ButtonStyle {
    var inverted = false
    var accent = false
    var height: CGFloat = 44
    var uppercase = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.mono(12, .semibold))
            .tracking(12 * 0.06)
            .textCase(uppercase ? .uppercase : nil)
            .lineLimit(1)
            .padding(.horizontal, 10)
            .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
            .foregroundStyle(accent ? Theme.onAccent : inverted ? Theme.invFg : Theme.text)
            .background(accent ? Theme.accent : inverted ? Theme.invBg : Theme.chip)
            .overlay(Rectangle().stroke(accent ? Theme.accent : inverted ? Theme.invBg : Theme.edge, lineWidth: 1))
            .opacity(configuration.isPressed ? 0.55 : 1)
    }
}

/// One segment of a `.seg` control.
struct Segment<ID: Hashable>: View {
    let options: [(id: ID, title: String, identifier: String?)]
    let selected: ID
    let pick: (ID) -> Void

    var body: some View {
        HStack(spacing: 0) {
            ForEach(Array(options.enumerated()), id: \.offset) { index, option in
                let on = option.id == selected
                Button { pick(option.id) } label: {
                    Text(option.title.uppercased())
                        .font(Theme.mono(12, .semibold))
                        .tracking(12 * 0.06)
                        .frame(maxWidth: .infinity, minHeight: 46)
                        .foregroundStyle(on ? Theme.invFg : Theme.text)
                        .background(on ? Theme.invBg : .clear)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier(option.identifier ?? "")
                .accessibilityAddTraits(on ? .isSelected : [])
                if index < options.count - 1 {
                    Rectangle().fill(Theme.edge).frame(width: 1)
                }
            }
        }
        .frame(height: 46)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
    }
}

extension EnvironmentValues {
    /// FAMILIAR_STILL: no endless animation, so XCTest's idle wait never stalls.
    @Entry var still = false
}

/// Content that follows the clock once a second; when still, it is drawn only when its inputs change.
struct Ticking<Content: View>: View {
    @Environment(\.still) private var still
    @ViewBuilder let content: (Date) -> Content

    var body: some View {
        if still {
            content(Date())
        } else {
            TimelineView(.periodic(from: .now, by: 1)) { context in content(context.date) }
        }
    }
}

/// Off the record (w7, Atin, Nov 30: "a white and black striped outline ... the stripes run at a 45-degree angle"):
/// black and white stripes rising at 45 degrees, laid on one lattice for the whole screen, so the frame, the state
/// band and the record key's edge meet without a seam. Static; opaque in every setting. Increase Contrast makes the
/// white pure and the stripes wider.
struct Stripes: View {
    @Environment(\.colorSchemeContrast) private var contrast

    /// Each stripe's width, measured across it.
    static let width: CGFloat = 5

    /// How wide the screen's striped frame is; `high` under Increase Contrast.
    static func frame(high: Bool) -> CGFloat { high ? 8 : 6 }

    var body: some View {
        let high = contrast == .increased
        GeometryReader { geometry in
            let origin = geometry.frame(in: .global).origin
            Canvas { context, size in
                Self.draw(in: &context, size: size, origin: origin, width: high ? Self.width * 1.4 : Self.width,
                          light: high ? .white : Color(white: 0.9))
            }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    /// Stripes along x + y = c in screen points: light where (c mod period) falls in its first half, dark elsewhere.
    static func draw(in context: inout GraphicsContext, size: CGSize, origin: CGPoint, width: CGFloat, light: Color) {
        context.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.black))
        let band = width * 2.squareRoot()
        let period = band * 2
        let phase = (origin.x + origin.y).truncatingRemainder(dividingBy: period)
        var c = -phase - period
        var path = Path()
        while c < size.width + size.height {
            path.move(to: CGPoint(x: c, y: 0))
            path.addLine(to: CGPoint(x: c + band, y: 0))
            path.addLine(to: CGPoint(x: c + band - size.height, y: size.height))
            path.addLine(to: CGPoint(x: c - size.height, y: size.height))
            path.closeSubpath()
            c += period
        }
        context.fill(path, with: .color(light))
    }
}

extension View {
    /// An edge of `Stripes`, `width` points wide, inside the view's bounds (off the record, w7).
    func stripedEdge(_ width: CGFloat) -> some View {
        overlay(Stripes().mask(Rectangle().strokeBorder(.black, lineWidth: width)))
    }
}
