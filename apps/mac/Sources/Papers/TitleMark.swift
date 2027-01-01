import AppKit

struct TitleTarget: Equatable {
    let id: String
    let headline: String
    let title: CGRect
    let button: CGRect
    let zoom: CGFloat

    static func anchor(at heading: CGRect) -> CGPoint {
        CGPoint(x: heading.minX - 18, y: heading.minY + 14.3)
    }

    func near(_ point: CGPoint) -> Bool {
        title.insetBy(dx: -8, dy: -min(8, zoom * 9)).contains(point) || button.insetBy(dx: -3, dy: -4).contains(point)
    }

    static func visible(in issue: Magazine, spread: Int, geometry: SpreadGeometry) -> [Self] {
        issue.articles.compactMap { article in
            guard let id = article.id, let note = article.note, (spread...spread + 1).contains(article.page) else { return nil }
            let title = geometry.rect(note.heading, side: article.page - spread)
            let k = geometry.zoom
            let side = max(24, min(40, k * 34))
            let center = CGPoint(x: title.minX - 18 * k, y: title.minY + 14.3 * k)
            let box = CGRect(x: min(title.minX - side, center.x - side/2),
                             y: center.y - side / 2, width: side, height: side)
            return TitleTarget(id: id, headline: article.title, title: title, button: box, zoom: k)
        }
    }
}

func starPath(at center: CGPoint, radius: CGFloat) -> CGPath {
    let path = CGMutablePath()
    for i in 0..<10 {
        let a = CGFloat(i) * .pi / 5 - .pi / 2
        let r = i.isMultiple(of: 2) ? radius : radius * 0.48
        let p = CGPoint(x: center.x + r * cos(a), y: center.y + r * sin(a))
        if i == 0 { path.move(to: p) } else { path.addLine(to: p) }
    }
    path.closeSubpath()
    return path
}

final class TitleMark: NSButton {
    let article: TitleTarget
    private var selected: Bool
    private var near = false
    private var over = false
    private var visible: Bool { selected || near }
    override var isFlipped: Bool { true }

    init(_ article: TitleTarget, picked: Bool) {
        self.article = article
        selected = picked
        super.init(frame: article.button)
        isBordered = false
        title = ""
        wantsLayer = true
        alphaValue = picked ? 1 : 0
        label()
    }

    required init?(coder: NSCoder) { nil }

    private func label() {
        let name = selected ? "已选" : "选入 Featured"
        toolTip = selected ? "已选入 Featured" : "选入 Featured，5 秒内再次点击可撤销"
        setAccessibilityLabel("\(name) · \(article.headline)")
        setAccessibilityValue(selected ? 1 : 0)
    }

    private func fade() {
        NSAnimationContext.runAnimationGroup { group in
            group.duration = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion ? 0 : visible ? 0.14 : 0.19
            animator().alphaValue = visible ? 1 : 0
        }
        window?.invalidateCursorRects(for: self)
    }

    func pick(_ value: Bool) {
        guard selected != value else { return }
        selected = value
        label()
        fade()
        needsDisplay = true
        if value, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            let slip = CAKeyframeAnimation(keyPath: "transform.translation.y")
            slip.values = [-6, 0.8, 0]
            slip.keyTimes = [0, 0.72, 1]
            slip.duration = 0.26
            slip.timingFunction = CAMediaTimingFunction(name: .easeOut)
            layer?.add(slip, forKey: "slip")
        }
    }

    func track(_ point: CGPoint?) {
        let next = point.map(article.near) ?? false
        let hovering = point.map(article.button.contains) ?? false
        if next != near {
            near = next
            if !selected { fade() }
        }
        if over != hovering {
            over = hovering
            needsDisplay = true
        }
    }

    override func hitTest(_ point: NSPoint) -> NSView? {
        visible ? super.hitTest(point) : nil
    }

    override func resetCursorRects() {
        if visible { addCursorRect(bounds, cursor: .pointingHand) }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.saveGState()
        defer { ctx.restoreGState() }
        let x = article.title.minX - article.button.minX - 18 * article.zoom
        ctx.translateBy(x: x, y: bounds.midY + (isHighlighted ? 1 : 0))
        let k = min(1.2, max(0.48, article.zoom))
        ctx.scaleBy(x: k, y: k)
        ctx.setLineJoin(.round)
        if !selected {
            ctx.addPath(starPath(at: .zero, radius: 8))
            ctx.setLineWidth(1.4)
            ctx.setStrokeColor((over ? NSColor.paperAccent : .paperMuted.withAlphaComponent(0.65)).cgColor)
            ctx.strokePath()
            return
        }
        Self.ribbon(in: ctx, hover: over)
    }

    nonisolated static func ribbon(in ctx: CGContext, hover: Bool = false) {
        let tab = CGMutablePath()
        tab.move(to: CGPoint(x: -8, y: -13))
        tab.addLine(to: CGPoint(x: 8, y: -13))
        tab.addLine(to: CGPoint(x: 8, y: 14))
        tab.addLine(to: CGPoint(x: 0, y: 9))
        tab.addLine(to: CGPoint(x: -8, y: 14))
        tab.closeSubpath()
        ctx.setShadow(offset: CGSize(width: 0.8, height: -1.3), blur: 2.2, color: CGColor(gray: 0.07, alpha: 0.37))
        ctx.setFillColor(NSColor.paperAccent.cgColor)
        ctx.addPath(tab)
        ctx.fillPath()
        ctx.setShadow(offset: .zero, blur: 0)
        ctx.addPath(tab)
        ctx.clip()
        let colors = [0x701f11, 0xd05230, 0xb8331a, 0x962917, 0xcc4d26, 0x781a08].map { rgb in
            CGColor(srgbRed: CGFloat(rgb >> 16)/255, green: CGFloat(rgb >> 8 & 255)/255, blue: CGFloat(rgb & 255)/255, alpha: 1)
        }
        let gradient = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colors as CFArray,
                                  locations: [0, 0.10, 0.26, 0.74, 0.92, 1])!
        ctx.drawLinearGradient(gradient, start: CGPoint(x: -8, y: 0), end: CGPoint(x: 8, y: 0), options: [])
        ctx.setStrokeColor(CGColor(gray: 0.1, alpha: 0.22))
        ctx.setLineWidth(0.5)
        for i in -14...21 {
            let y = CGFloat(i) * 1.4
            ctx.move(to: CGPoint(x: -8, y: y))
            ctx.addLine(to: CGPoint(x: 8, y: y - 7))
        }
        ctx.strokePath()
        ctx.setFillColor(CGColor(gray: 0.08, alpha: 0.28))
        ctx.fill(CGRect(x: -8, y: -13, width: 16, height: 1.6))
        ctx.setFillColor(CGColor(srgbRed: 1, green: 0.93, blue: 0.76, alpha: hover ? 1 : 0.94))
        ctx.addPath(starPath(at: CGPoint(x: 0, y: -1.2), radius: 5.6))
        ctx.fillPath()
    }
}
