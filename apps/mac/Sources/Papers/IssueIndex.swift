import AppKit

@MainActor
enum IssueTransition {
    static let duration: CFTimeInterval = 0.20

    static func blend(_ layer: CALayer?) {
        guard let layer, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let transition = CATransition()
        transition.type = .fade
        transition.duration = duration
        transition.timingFunction = CAMediaTimingFunction(controlPoints: 0.36, 0, 0.22, 1)
        layer.add(transition, forKey: "transition")
    }
}

final class IssueIndex: NSView {
    private let editions: [Magazine]
    private let months: [String]
    private var month: String
    private var selected: Int
    private var cells = [(day: Int, edition: Int?, frame: CGRect)]()
    private var previous = CGRect.zero
    private var next = CGRect.zero
    private var hovered: Int?
    private var tracking: NSTrackingArea?
    private static let pad = try? image("Calendar.png", limit: 1024)
    private let calendar = Calendar(identifier: .gregorian)
    var onSelect: ((Magazine) -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }
    private var scale: CGFloat { bounds.width / 264 }

    init(editions: [Magazine], reading: String) {
        self.editions = editions
        months = Set(editions.map { String($0.date.prefix(7)) }).sorted()
        selected = editions.firstIndex { $0.date == reading } ?? 0
        month = String(reading.prefix(7))
        super.init(frame: .zero)
        wantsLayer = true
        setAccessibilityRole(.group)
        setAccessibilityLabel("刊期日历")
    }

    required init?(coder: NSCoder) { nil }

    func fit(width: CGFloat, height: CGFloat) {
        let w = width * 0.845
        let h = w * 1.32
        frameCenterRotation = 0
        frame = CGRect(x: width*0.02, y: 0.16 * height, width: w, height: h)
        frameCenterRotation = -3
        update()
    }

    private func update() {
        let components = month.split(separator: "-").compactMap { Int($0) }
        guard components.count == 2,
              let date = calendar.date(from: DateComponents(year: components[0], month: components[1], day: 1)),
              let days = calendar.range(of: .day, in: .month, for: date) else { return }
        let offset = (calendar.component(.weekday, from: date)+5) % 7
        let k = scale
        previous = CGRect(x: 5*k, y: 32*k, width: 42*k, height: 42*k)
        next = previous.offsetBy(dx: 212*k, dy: 0)
        let available = Dictionary(uniqueKeysWithValues: editions.enumerated().compactMap { i, issue -> (Int, Int)? in
            guard issue.date.hasPrefix(month), let day = Int(issue.date.suffix(2)) else { return nil }
            return (day, i)
        })
        cells = days.map { day in
            let i = day - 1 + offset
            return (day, available[day], CGRect(x: (20 + CGFloat(i%7)*32)*k, y: (168+CGFloat(i/7)*26)*k, width: 32*k, height: 26*k))
        }
        superview?.needsDisplay = true
        needsDisplay = true
        window?.invalidateCursorRects(for: self)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let k = scale
        ctx.scaleBy(x: k, y: k)
        ctx.setShouldSmoothFonts(false)
        if let pad = Self.pad {
            ctx.interpolationQuality = .high
            ctx.paint(pad, at: CGRect(x: -8, y: -4, width: 280, height: 356))
        } else {
            Stationery.fill(CGRect(x: 0, y: 0, width: 264, height: 348), in: ctx)
        }
        let ink = NSColor.paperInk, muted = NSColor.paperMuted
        func label(_ s: String, _ center: CGFloat, _ y: CGFloat, _ font: NSFont, _ color: NSColor) {
            let line = NSAttributedString(string: s, attributes: [.font: font, .foregroundColor: color])
            line.draw(at: CGPoint(x: center-line.size().width/2, y: y))
        }
        let face = Stationery.serif("Medium", size: 17.5)
        let year = month.prefix(4)
        let number = Int(month.suffix(2)) ?? 0
        let day = editions[selected].date.suffix(2)
        label("\(year) 年 \(number) 月", 132, 47, .systemFont(ofSize: 15, weight: .medium), ink)
        if months.first != month { label("‹", 26, 40, Stationery.serif("Regular", size: 27), muted) }
        if months.last != month { label("›", 238, 40, Stationery.serif("Regular", size: 27), muted) }
        let active = editions[selected].date.hasPrefix(month)
        label(active ? String(day) : String(number), 132, 70, Stationery.serif("Regular", size: 69), .paperAccent)
        ctx.setFillColor(muted.cgColor)
        ctx.fill(CGRect(x: 21, y: 138, width: 222, height: 1.3))
        for (i, d) in "一二三四五六日".enumerated() {
            label(String(d), 36+CGFloat(i)*32, 145, .systemFont(ofSize: 13, weight: .medium), muted)
        }
        for (day, index, box) in cells {
            let x = box.midX/k, y = box.midY/k
            if index == selected {
                ctx.setFillColor(NSColor.paperAccent.cgColor)
                ctx.fillEllipse(in: CGRect(x: x-12.5, y: y-13, width: 25, height: 25))
            } else if index != nil {
                ctx.setFillColor(NSColor.paperAccent.cgColor)
                ctx.fillEllipse(in: CGRect(x: x-1.7, y: y+8, width: 3.4, height: 3.4))
            }
            let color = index == nil ? muted.withAlphaComponent(0.52) : index == selected ? NSColor.white : index == hovered ? .paperAccent : ink
            label(String(day), x, y-9, face, color)
        }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard tracking == nil else { return }
        let area = NSTrackingArea(rect: .zero, options: [.activeInKeyWindow, .inVisibleRect, .mouseMoved, .mouseEnteredAndExited],
                                  owner: self, userInfo: nil)
        addTrackingArea(area)
        tracking = area
    }

    override func mouseMoved(with event: NSEvent) {
        let point = convert(event.locationInWindow, from: nil)
        let hit = cells.first { $0.frame.contains(point) }?.edition
        if hit != hovered { hovered = hit; needsDisplay = true }
    }

    override func mouseExited(with event: NSEvent) {
        hovered = nil
        needsDisplay = true
    }

    override func resetCursorRects() {
        if month != months.first { addCursorRect(previous, cursor: .pointingHand) }
        if month != months.last { addCursorRect(next, cursor: .pointingHand) }
        for cell in cells where cell.edition != nil { addCursorRect(cell.frame, cursor: .pointingHand) }
    }

    override func mouseDown(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        if let i = cells.first(where: { $0.frame.contains(p) })?.edition { select(i); return }
        guard let i = months.firstIndex(of: month) else { return }
        if previous.contains(p) && i > 0 { month = months[i-1] }
        else if next.contains(p) && i+1 < months.count { month = months[i+1] }
        else { return }
        update()
        IssueTransition.blend(layer)
    }

    func advance(_ delta: Int) { select(selected + delta) }

    private func select(_ index: Int) {
        guard editions.indices.contains(index), selected != index else { return }
        selected = index
        month = String(editions[index].date.prefix(7))
        update()
        IssueTransition.blend(layer)
        onSelect?(editions[index])
    }
}
