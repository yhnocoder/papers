import AppKit

private final class FooterRow: NSView {
    var navigation: Navigation? {
        didSet { needsDisplay = true }
    }
    var bar: FeatureBar? {
        didSet {
            oldValue?.removeFromSuperview()
            if let bar { addSubview(bar) }
        }
    }
    var dock: FeatureDock? {
        didSet {
            oldValue?.caption.removeFromSuperlayer()
            oldValue?.removeFromSuperview()
            if let dock { addSubview(dock) }
        }
    }

    override var isFlipped: Bool { true }

    func fit(_ nav: Navigation, showingTools: Bool) {
        navigation = nav
        bar?.isHidden = !showingTools
        dock?.isHidden = !showingTools
        guard let dock else { return }
        dock.position(bounds.size)
        if let bar {
            let start = nav.selectionInset
            bar.fit(CGRect(x: start, y: bounds.midY - 17, width: max(0, dock.frame.minX - start - 8), height: 34))
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let nav = navigation, let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.saveGState()
        ctx.translateBy(x: 0, y: bounds.height - nav.size.height)
        _ = nav.controls(in: ctx)
        ctx.restoreGState()
    }
}

final class ReaderFooter: NSView {
    private let reading = FooterRow()
    private let selection = FooterRow()
    private var current: FooterRow { selecting ? selection : reading }
    private var inactive: FooterRow { selecting ? reading : selection }
    private var selecting = false
    private let capsule = CALayer()
    private let arrow = CAShapeLayer()
    private var revision = 0
    private static let travel: CGFloat = 30
    override var isFlipped: Bool { true }

    init() {
        super.init(frame: .zero)
        wantsLayer = true
        clipsToBounds = true
        layer?.masksToBounds = true
        capsule.anchorPoint = CGPoint(x: 1, y: 0.5)
        capsule.actions = ["sublayers": NSNull()]
        capsule.cornerRadius = 7
        capsule.cornerCurve = .continuous
        capsule.masksToBounds = true
        let paper = NSColor(srgbRed: 0.99, green: 0.96, blue: 0.89, alpha: 1)
        func mark(_ color: NSColor, _ rect: CGRect) {
            let shape = CALayer()
            shape.backgroundColor = color.cgColor
            shape.frame = rect
            capsule.addSublayer(shape)
        }
        mark(paper.withAlphaComponent(0.55), CGRect(x: 8, y: 8, width: 11, height: 14))
        mark(paper, CGRect(x: 10, y: 6, width: 11, height: 14))
        for y in [9, 12, 15, 18] { mark(.paperAccent, CGRect(x: 12, y: y, width: 7, height: 1)) }
        layer?.addSublayer(capsule)
        let path = CGMutablePath()
        path.addLines(between: [CGPoint(x: 3, y: 9), CGPoint(x: 7, y: 5), CGPoint(x: 11, y: 9)])
        arrow.path = path
        arrow.bounds = CGRect(x: 0, y: 0, width: 14, height: 14)
        arrow.fillColor = nil
        arrow.strokeColor = NSColor(srgbRed: 0.99, green: 0.96, blue: 0.89, alpha: 0.82).cgColor
        arrow.lineWidth = 1.25
        arrow.lineCap = .round
        arrow.lineJoin = .round
        layer?.addSublayer(arrow)
        for row in [reading, selection] {
            row.wantsLayer = true
            addSubview(row)
        }
        selection.isHidden = true
    }

    required init?(coder: NSCoder) { nil }

    override func hitTest(_ point: NSPoint) -> NSView? {
        guard !isHidden, frame.contains(point) else { return nil }
        let hit = current.hitTest(convert(point, from: superview))
        return hit is FeatureButton ? hit : nil
    }

    func hover(_ destination: Navigation.Destination?) {
        current.navigation?.hovered = destination
    }

    func fit(_ nav: Navigation, showingTools: Bool) {
        let rect = CGRect(x: 0, y: nav.size.height - SpreadGeometry.footerHeight, width: nav.size.width,
                          height: SpreadGeometry.footerHeight)
        if rect != frame {
            finishMotion()
            frame = rect
            for row in [reading, selection] { row.frame = bounds }
        }
        current.fit(nav, showingTools: showingTools)
        if !showingTools { finishMotion() }
        let dock = showingTools ? current.dock : nil
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        let right = bounds.maxX - 15
        capsule.position = CGPoint(x: right, y: bounds.midY)
        capsule.bounds = CGRect(x: 0, y: 0, width: dock?.frame.width ?? 0, height: dock?.frame.height ?? 26)
        capsule.backgroundColor = NSColor(srgbRed: 0.99, green: 0.96, blue: 0.89,
                                           alpha: dock?.prominent == true ? 0.14 : 0.09).cgColor
        if let dock {
            if dock.caption.superlayer !== capsule { capsule.addSublayer(dock.caption) }
            dock.label.contentsScale = window?.backingScaleFactor ?? 2
            dock.caption.bounds = CGRect(x: 0, y: 0, width: max(0, dock.frame.width - 51), height: dock.frame.height)
            dock.caption.opacity = 1
        }
        arrow.position = CGPoint(x: right - FeatureDock.arrowWidth / 2, y: bounds.midY)
        arrow.opacity = dock == nil ? 0 : 1
        arrow.setValue(selecting ? CGFloat.pi : 0, forKeyPath: "transform.rotation.z")
        CATransaction.commit()
    }

    func install(bar: FeatureBar?, dock: FeatureDock?, nav: Navigation, showingTools: Bool) {
        let outgoing = current
        let switching = selecting != (bar != nil)
        let animate = switching && showingTools && !frame.isEmpty && outgoing.navigation?.issue.date == nav.issue.date
            && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let previousWidth = capsule.presentation()?.bounds.width ?? capsule.bounds.width
        let previousAngle = arrow.presentation()?.value(forKeyPath: "transform.rotation.z") as? CGFloat
        let previousAlpha = arrow.presentation()?.opacity ?? arrow.opacity
        let start = outgoing.layer?.presentation()?.transform.m42 ?? 0
        selecting = bar != nil
        current.bar = bar
        current.dock = dock
        current.isHidden = false
        current.alphaValue = 1
        fit(nav, showingTools: showingTools)
        guard animate else {
            if switching { finishMotion() }
            return
        }

        revision += 1
        let token = revision
        let distance = Self.travel * (selecting ? 1 : -1)
        let fraction = min(1, abs((start + distance) / distance))
        let duration = 0.19 + 0.21 * fraction
        let curve = CAMediaTimingFunction(controlPoints: 0.35, 0.12, 0.16, 1)
        func move(_ target: CALayer?, _ key: String, from: CGFloat, to: CGFloat) {
            let animation = CABasicAnimation(keyPath: key)
            animation.fromValue = from
            animation.toValue = to
            animation.duration = duration
            animation.timingFunction = curve
            target?.add(animation, forKey: key)
        }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock { [weak self] in
            Task { @MainActor in
                guard let self, self.revision == token else { return }
                self.finishMotion()
            }
        }
        outgoing.alphaValue = 0
        move(outgoing.layer, "transform.translation.y", from: start, to: -distance)
        move(current.layer, "transform.translation.y", from: start + distance, to: 0)
        move(outgoing.layer, "opacity", from: fraction, to: 0)
        move(current.layer, "opacity", from: 1 - fraction, to: 1)
        for row in [outgoing, current] {
            guard let control = row.dock else { continue }
            move(row.bar?.listLayer, "transform.translation.x", from: control.frame.width - previousWidth,
                 to: control.frame.width - capsule.bounds.width)
            let appearing = row === current
            let caption = control.caption
            caption.bounds.size.width = max(0, capsule.bounds.width - 51)
            caption.opacity = appearing ? 1 : 0
            move(caption, "bounds.size.width", from: max(0, previousWidth - 51), to: caption.bounds.width)
            move(caption, "opacity", from: appearing ? 1 - fraction : fraction, to: CGFloat(caption.opacity))
            move(control.label, "transform.translation.y",
                 from: (appearing ? start + distance : start) * 0.8, to: appearing ? 0 : -distance * 0.8)
        }
        move(capsule, "bounds.size.width", from: previousWidth, to: capsule.bounds.width)
        move(arrow, "opacity", from: CGFloat(previousAlpha), to: CGFloat(arrow.opacity))
        move(arrow, "transform.rotation.z", from: previousAngle ?? (selecting ? 0 : .pi), to: selecting ? .pi : 0)
        CATransaction.commit()
    }

    private func finishMotion() {
        revision += 1
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for layer in [reading.layer, selection.layer, capsule, arrow] { layer?.removeAllAnimations() }
        current.bar?.listLayer?.removeAnimation(forKey: "transform.translation.x")
        current.dock?.caption.removeAllAnimations()
        current.dock?.label.removeAllAnimations()
        inactive.isHidden = true
        inactive.bar = nil
        inactive.dock = nil
        inactive.navigation = nil
        CATransaction.commit()
    }
}
