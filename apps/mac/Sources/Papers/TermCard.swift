import AppKit

final class TermCard: NSView {
    private let labels: [OverviewLayout.Text]
    override var isFlipped: Bool { true }
    var onOpen: (() -> Void)?
    override func mouseUp(with event: NSEvent) {
        if bounds.contains(convert(event.locationInWindow, from: nil)) { onOpen?() }
    }
    override func resetCursorRects() { addCursorRect(bounds, cursor: .pointingHand) }
    override func accessibilityPerformPress() -> Bool { onOpen?(); return true }

    init(_ entry: EditionSource.Term, context: String?, anchor: CGRect, bounds: CGRect) {
        let width = min(338, bounds.width - 32)
        var y: CGFloat = 16
        var items = [OverviewLayout.Text]()
        func line(_ text: String, _ font: NSFont, _ color: NSColor, _ height: CGFloat, gap: CGFloat) {
            let item = OverviewLayout.Text(text, font: font, color: color, x: 19, y: y, width: width - 38, lineHeight: height)
            items.append(item)
            y = item.rect.maxY + gap
        }
        line(entry.name, Stationery.serif("SemiBold", size: 19, fallback: "Songti SC Bold"), .paperAccent, 25, gap: 2)
        if !entry.english.isEmpty, entry.english != entry.name {
            line(entry.english, NSFont(name: "Georgia-Italic", size: 13) ?? .systemFont(ofSize: 13), .paperMuted, 18, gap: 2)
        }
        y += 7
        line(entry.definition, Stationery.serif("Regular", size: 14), .paperInk, 22, gap: 16)
        if let context, !context.isEmpty {
            line("本文中", .systemFont(ofSize: 11.5, weight: .semibold), .paperAccent, 16, gap: 4)
            line(context, Stationery.serif("Regular", size: 14), .paperInk, 22, gap: 16)
        }
        line("在词典中查看  →", .systemFont(ofSize: 12), .paperAccent, 16, gap: 14)
        labels = items
        let x = min(max(12, anchor.midX - width / 2), bounds.maxX - width - 12)
        let top = anchor.maxY + y + 22 <= bounds.maxY ? anchor.maxY + 10 : anchor.minY - y - 10
        super.init(frame: CGRect(x: floor(x), y: max(8, floor(top)), width: width, height: y))
        wantsLayer = true
        Stationery.shadow(self, radius: 10, offset: 4, inset: 1)
        setAccessibilityRole(.button)
        setAccessibilityLabel(items.map { $0.string.string }.joined(separator: " "))
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            let fade = CABasicAnimation(keyPath: "opacity")
            fade.fromValue = 0
            fade.toValue = 1
            fade.duration = 0.15
            layer?.add(fade, forKey: "appear")
        }
    }

    required init?(coder: NSCoder) { nil }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let path = CGPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), cornerWidth: 6, cornerHeight: 6, transform: nil)
        ctx.addPath(path)
        ctx.clip()
        Stationery.fill(bounds, in: ctx)
        ctx.setStrokeColor(NSColor.paperLine.cgColor)
        ctx.addPath(path)
        ctx.strokePath()
        labels.forEach { $0.draw() }
    }
}
