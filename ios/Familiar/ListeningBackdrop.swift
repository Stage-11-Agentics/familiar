import QuartzCore
import SwiftUI
import UIKit

/// *(d3, D2)* Behind the listening page, rings of the mark's cells running out from its edge as diamonds, the mark's own
/// shape, fading as they go, under a slow breath of light. Drawn only on the record
/// with the input running and the listening page in view; Reduce Motion and FAMILIAR_STILL draw nothing. It sits on the
/// mark (`Mark`'s background), centred on it, and runs wholly in Core Animation: no view body, timer or SwiftUI
/// animation per frame, and nothing at all while a card covers it. (The room's level could drive the glow later; it
/// needs a meter on the recorder's tap, kept out of the conference build.)
///
/// Not drawn in 0.9: on Atlas's simulator the listening page with it running cost about 450 ms of CPU a second and half
/// the GPU against 70 ms and 1% without (Merge's verifier, Dec 6), with or without its mask and at a seventh of the
/// cells, so the cost is the frames themselves. To draw it, give `Mark` in `LiveView.center`
/// `.background { ListeningBackdrop(model: model, shown: backdrop.shows) }` and measure from outside the app first.
struct ListeningBackdrop: View {
    let model: AppModel
    /// The listening page is in view (the gate the mark and its lines show on).
    let shown: Bool
    @Environment(\.still) private var still
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// The rings' reach and no further, centred on the mark; the stage clips it.
    static let size = CGSize(width: BackdropView.side, height: BackdropView.side)

    var body: some View {
        if !still && !reduceMotion {
            // Nothing over the whole screen: a card's page (CHAT and MORE are pages), the Menu and its screens
            // (settings among them), MY CARD, TALK WITH, or the day's first-Start gates.
            let covered = model.page != nil || model.drawer != nil || model.leave.isOpen
                || model.converse.phase != .closed || model.badgeGate || model.notifyGate
            let live = shown && model.onRecord && model.capturing && !covered
            BackdropLayer(live: live)
                .frame(width: Self.size.width, height: Self.size.height)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
    }
}

private struct BackdropLayer: UIViewRepresentable {
    let live: Bool

    func makeUIView(context: Context) -> BackdropView { BackdropView() }

    func updateUIView(_ view: BackdropView, context: Context) { view.live = live }

    static func dismantleUIView(_ view: BackdropView, coordinator: ()) { view.live = false }
}

/// The rings: the grid around the mark, a replicated half-row at a time, each cell's pulse delayed by its distance from
/// the mark (|x| + |y| cells); the mark's own cells (|x| + |y| <= 4) are left to the mark.
final class BackdropView: UIView {
    /// The mark's grid: 12 pt cells, 4 pt apart.
    static let pitch: CGFloat = 16
    static let cell: CGFloat = 12
    /// The mark's own cells: |x| + |y| up to this.
    static let core = 4
    /// The rings' reach: cells to |x| + |y| of this, each ring fainter as it goes, almost gone at the last.
    static let reach = 14
    static let side = CGFloat(2 * reach + 2) * pitch
    /// A ring's time from one cell to the next, and the time between two rings at a cell.
    static let step: CFTimeInterval = 0.06
    static let period: CFTimeInterval = 1.9
    /// The breath: the rings' opacity from `low` to `high` and back, over `breath` seconds.
    static let low: Float = 0.3
    static let high: Float = 0.75
    static let breath: CFTimeInterval = 7
    /// The frames the rings ask for: on a phone that can, the screen drops to this while nothing else moves.
    static let rate = CAFrameRateRange(minimum: 15, maximum: 30, preferred: 30)

    /// The page in view, on the record, the input running: the rings run. Otherwise they fade and stop.
    var live = false {
        didSet { if live != oldValue { update() } }
    }

    /// Internal, for probes: the rings run (their pulse and breath are on).
    var running: Bool { rings.animation(forKey: "breath") != nil }

    private let rings = CALayer()
    /// Each row's first cell, and its delay behind the mark.
    private var cells: [(layer: CALayer, delay: CFTimeInterval)] = []
    private var built = CGSize.zero

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        backgroundColor = .clear
        rings.opacity = 0
        // The breath dims each cell as it is drawn: the cells never overlap, so nothing is drawn offscreen first.
        rings.allowsGroupOpacity = false
        layer.addSublayer(rings)
    }

    required init?(coder: NSCoder) { nil }

    override func layoutSubviews() {
        super.layoutSubviews()
        guard bounds.size != built, bounds.width > 0, bounds.height > 0 else { return }
        built = bounds.size
        build()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        update()
    }

    // MARK: the grid

    private func build() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        rings.sublayers?.forEach { $0.removeFromSuperlayer() }
        cells = []
        rings.frame = bounds
        let centre = CGPoint(x: bounds.midX, y: bounds.midY)
        // Row by row, from the first cell outside the mark's own (|x| + |y| > core) out to the reach on each side, the
        // left half mirrored; the middle column is the right half's. No mask: a mask is drawn offscreen on every frame.
        let n = Self.reach
        for j in -n...n {
            let first = max(0, Self.core + 1 - abs(j))
            for side: CGFloat in [1, -1] {
                let from = side > 0 ? first : max(1, first)
                guard from <= n - abs(j) else { continue }
                let row = row(from: from, to: n - abs(j), out: from + abs(j))
                row.position = CGPoint(x: centre.x, y: centre.y + CGFloat(j) * Self.pitch)
                row.transform = CATransform3DMakeScale(side, 1, 1)
                rings.addSublayer(row)
            }
        }
        CATransaction.commit()
        if live, window != nil { start() }
    }

    /// Cells `from` to `to` along one row, the first `out` cells from the mark (|x| + |y|): the pulse at each one `step`
    /// behind the one before, and each one fainter, from whole at the mark's edge to a tenth at the reach.
    private func row(from: Int, to: Int, out: Int) -> CALayer {
        let fade = 1 / Float(Self.reach - Self.core)
        let p = Self.pitch, c = Self.cell
        let cell = CALayer()
        cell.frame = CGRect(x: CGFloat(from) * p - c / 2, y: -c / 2, width: c, height: c)
        cell.borderWidth = 1
        cell.borderColor = UIColor(white: 1, alpha: 0.5).cgColor
        cell.backgroundColor = UIColor(white: 1, alpha: 0.07).cgColor
        cell.opacity = 0
        cells.append((cell, Double(out) * Self.step))
        let line = CAReplicatorLayer()
        line.instanceCount = to - from + 1
        line.instanceTransform = CATransform3DMakeTranslation(p, 0, 0)
        line.instanceDelay = Self.step
        line.instanceColor = UIColor(white: 1, alpha: CGFloat(1 - Float(out - Self.core - 1) * fade)).cgColor
        line.instanceAlphaOffset = -fade
        line.addSublayer(cell)
        let row = CALayer()
        row.bounds = .zero
        row.addSublayer(line)
        return row
    }

    // MARK: running

    private func update() {
        if live, window != nil {
            start()
        } else {
            CATransaction.begin()
            CATransaction.setAnimationDuration(0.25)
            CATransaction.setCompletionBlock { [weak self] in
                guard let self, !self.live else { return }
                self.cells.forEach { $0.layer.removeAnimation(forKey: "pulse") }
                self.rings.removeAnimation(forKey: "breath")
            }
            rings.removeAnimation(forKey: "breath")
            rings.opacity = 0
            CATransaction.commit()
        }
    }

    /// Every cell's pulse from the same moment (a quick rise as the ring reaches it, then a slow fade behind it), and
    /// the slow breath over all of them.
    private func start() {
        guard !cells.isEmpty, rings.animation(forKey: "breath") == nil else { return }
        let now = CACurrentMediaTime()
        for (cell, delay) in cells where cell.animation(forKey: "pulse") == nil {
            let beat = CAKeyframeAnimation(keyPath: "opacity")
            // Between rings the grid is barely there; the rings carry it.
            beat.values = [0.05, 1.0, 0.25, 0.05]
            beat.keyTimes = [0, 0.1, 0.42, 1]
            beat.duration = Self.period
            beat.repeatCount = .infinity
            beat.beginTime = cell.convertTime(now, from: nil) + delay
            beat.isRemovedOnCompletion = false
            beat.preferredFrameRateRange = Self.rate
            cell.add(beat, forKey: "pulse")
        }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        rings.opacity = Self.low
        CATransaction.commit()
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0
        fade.toValue = Self.low
        fade.duration = 0.25
        fade.preferredFrameRateRange = Self.rate
        rings.add(fade, forKey: "fade")
        let breath = CAKeyframeAnimation(keyPath: "opacity")
        breath.values = [Self.low, Self.high, Self.low]
        breath.keyTimes = [0, 0.5, 1]
        breath.timingFunctions = [CAMediaTimingFunction(name: .easeInEaseOut), CAMediaTimingFunction(name: .easeInEaseOut)]
        breath.duration = Self.breath
        breath.repeatCount = .infinity
        breath.beginTime = rings.convertTime(now, from: nil) + 0.25
        breath.isRemovedOnCompletion = false
        breath.preferredFrameRateRange = Self.rate
        rings.add(breath, forKey: "breath")
    }
}
