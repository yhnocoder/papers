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

private final class IndexDocument: NSView {
    override var isFlipped: Bool { true }
}

private final class IssueButton: NSButton {
    let issue: Magazine
    let topic: String
    let status: String
    let reading: Bool
    private var area: NSTrackingArea?
    private var hover = false
    var selected = false {
        didSet {
            guard selected != oldValue else { return }
            setAccessibilitySelected(selected)
            needsDisplay = true
        }
    }
    override var acceptsFirstResponder: Bool { false }
    override var isFlipped: Bool { true }

    init(_ issue: Magazine, earlier: Magazine?, reading: Bool, page: Int?) {
        self.issue = issue
        self.reading = reading
        topic = issue.topic(after: earlier)
        if let page {
            status = reading ? "正在读 · 第 \(page) 页" : "读到第 \(page) 页"
        } else {
            status = "未读 · \(issue.pages) 页"
        }
        super.init(frame: .zero)
        isBordered = false
        title = ""
        focusRingType = .none
        setAccessibilityLabel("\(issue.date) \(issue.weekday)，\(topic)，\(status)")
        toolTip = issue.date + " · " + topic
    }

    required init?(coder: NSCoder) { nil }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard area == nil else { return }
        let tracking = NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow, .mouseEnteredAndExited],
                                      owner: self, userInfo: nil)
        addTrackingArea(tracking)
        area = tracking
    }

    override func resetCursorRects() { addCursorRect(visibleRect, cursor: .pointingHand) }
    override func mouseEntered(with event: NSEvent) { hover = true; needsDisplay = true }
    override func mouseExited(with event: NSEvent) { hover = false; needsDisplay = true }

    var cover: CGRect {
        let width = round(bounds.width * 0.30)
        let height = round(width * 1.36)
        return CGRect(x: round(bounds.width * 0.082), y: floor((bounds.height-height)/2), width: width, height: height)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let scale = min(1.16, max(0.80, bounds.width / 302))
        let compact = bounds.width < 220
        let inset = cover.minX
        let accent = NSColor.paperAccent
        ctx.setShouldSmoothFonts(false)
        if selected || hover || isHighlighted {
            ctx.setFillColor(accent.withAlphaComponent(selected ? 0.045 : 0.025).cgColor)
            ctx.fill(bounds)
        }
        ctx.setFillColor(NSColor.paperLine.cgColor)
        ctx.fill(CGRect(x: inset, y: bounds.height - 1, width: bounds.width - 2*inset, height: 1))
        IssueCover(date: issue.date).draw(in: cover, reading: reading, context: ctx)
        let x = cover.maxX + round(17 * scale)
        let lineWidth = bounds.width - x - inset * 0.72
        let color: NSColor = selected || hover || isHighlighted ? accent : .paperInk
        let day = NSAttributedString(string: String(issue.date.suffix(2)), attributes: [
            .font: Stationery.serif("Light", size: 30 * scale, fallback: "Baskerville"),
            .foregroundColor: color, .kern: -0.8
        ])
        let small = NSFont.systemFont(ofSize: max(10.5, 11.5 * scale), weight: .regular)
        let weekday = NSAttributedString(string: issue.weekday, attributes: [.font: small, .foregroundColor: NSColor.paperMuted])
        let subject = NSAttributedString(string: topic, attributes: [
            .font: Stationery.serif("SemiBold", size: max(13, 15.5 * scale), fallback: "Songti SC Bold"),
            .foregroundColor: color
        ])
        let detail = NSAttributedString(string: status, attributes: [.font: small, .foregroundColor: NSColor.paperMuted])
        let options: NSString.DrawingOptions = [.usesLineFragmentOrigin, .usesFontLeading, .truncatesLastVisibleLine]
        let size = subject.boundingRect(with: CGSize(width: lineWidth, height: 200), options: options).size
        let lines = compact ? 1 : 2
        let labelHeight = min(ceil(size.height), ceil(subject.size().height) * CGFloat(lines))
        let total = round(35 * scale) + labelHeight + round(8 * scale) + ceil(detail.size().height)
        let y = floor((bounds.height - total) / 2)
        day.draw(at: CGPoint(x: x, y: y+2))
        weekday.draw(at: CGPoint(x: x + ceil(day.size().width) + 8, y: y + round(12 * scale)))
        subject.draw(with: CGRect(x: x, y: y + round(35 * scale), width: lineWidth, height: labelHeight), options: options)
        detail.draw(at: CGPoint(x: x, y: y + total - ceil(detail.size().height)))
    }
}

final class IssueIndex: NSView {
    private let collapse = NSButton()
    private let scroll = NSScrollView()
    private let list = IndexDocument()
    private let indicator = NSView()
    private var buttons = [IssueButton]()
    private var months = [Int: NSTextField]()
    private var selection: Int
    var onSelect: ((Magazine) -> Void)?
    var onCollapse: (() -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(editions: [Magazine], reading: String, positions: [String: Int]) {
        selection = editions.firstIndex { $0.date == reading } ?? 0
        super.init(frame: .zero)
        appearance = NSAppearance(named: .aqua)
        setAccessibilityRole(.group)
        setAccessibilityLabel("刊期索引")
        collapse.isBordered = false
        collapse.alignment = .left
        let oneMonth = editions.first?.date.prefix(7) == editions.last?.date.prefix(7)
        collapse.title = oneMonth ? editions.first.map(Self.monthName) ?? "刊期索引" : "刊期索引"
        collapse.image = NSImage(systemSymbolName: "chevron.left", accessibilityDescription: nil)
        collapse.imagePosition = .imageLeading
        collapse.font = .systemFont(ofSize: 13, weight: .medium)
        collapse.contentTintColor = .paperInk
        collapse.target = self
        collapse.action = #selector(closeIndex)
        collapse.focusRingType = .none
        collapse.setAccessibilityLabel("收起刊期索引")
        collapse.toolTip = "收起刊期索引"
        addSubview(collapse)
        scroll.drawsBackground = false
        scroll.automaticallyAdjustsContentInsets = false
        scroll.hasVerticalScroller = true
        scroll.scrollerStyle = .overlay
        scroll.scrollerKnobStyle = .dark
        scroll.autohidesScrollers = true
        scroll.documentView = list
        addSubview(scroll)
        indicator.wantsLayer = true
        indicator.layer?.backgroundColor = NSColor.paperAccent.cgColor
        indicator.setAccessibilityElement(false)
        list.addSubview(indicator)
        for (i, issue) in editions.enumerated() {
            if !oneMonth && (i == 0 || issue.date.prefix(7) != editions[i-1].date.prefix(7)) {
                let label = NSTextField(labelWithString: Self.monthName(issue))
                label.font = .systemFont(ofSize: 12, weight: .medium)
                label.textColor = .paperMuted
                list.addSubview(label)
                months[i] = label
            }
            let earlier = i+1 < editions.count ? editions[i+1] : nil
            let button = IssueButton(issue, earlier: earlier, reading: issue.date == reading, page: positions[issue.date])
            button.tag = i
            button.target = self
            button.action = #selector(didPick(_:))
            button.selected = i == selection
            list.addSubview(button)
            buttons.append(button)
        }
    }

    required init?(coder: NSCoder) { nil }

    private static func monthName(_ issue: Magazine) -> String {
        let month = Int(issue.date.dropFirst(5).prefix(2)) ?? 0
        return "\(issue.date.prefix(4)) 年 \(month) 月"
    }

    func fit(width: CGFloat, height: CGFloat, top: CGFloat) {
        let target = CGRect(x: 5, y: 5, width: width - 6, height: height - 10)
        guard frame != target else { return }
        frame = target
        let inset = round(bounds.width * 0.082)
        let header = top - 5
        collapse.frame = CGRect(x: inset - 3, y: header - 36, width: bounds.width - 2*inset, height: 32)
        scroll.frame = CGRect(x: 0, y: header, width: bounds.width, height: bounds.height - header)
        var y: CGFloat = 0
        for (i, button) in buttons.enumerated() {
            if let month = months[i] {
                month.frame = CGRect(x: inset - 2, y: y + 14, width: bounds.width - 2*inset, height: 18)
                y += 37
            }
            let h = max(108, round(scroll.contentSize.width * 0.55))
            button.frame = CGRect(x: 0, y: y, width: scroll.contentSize.width, height: h)
            y += h
        }
        list.frame = CGRect(x: 0, y: 0, width: scroll.contentSize.width, height: max(y+9, scroll.contentSize.height))
        if buttons.indices.contains(selection) {
            buttons[selection].scrollToVisible(buttons[selection].bounds)
            moveIndicator(animated: false)
        }
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        let inset = round(bounds.width * 0.082)
        NSColor.paperLine.setFill()
        CGRect(x: inset, y: scroll.frame.minY - 1, width: bounds.width - 2*inset, height: 1).fill()
    }

    @objc private func closeIndex() { onCollapse?() }
    @objc private func didPick(_ sender: NSButton) { select(sender.tag) }

    func advance(_ delta: Int) { select(selection + delta) }

    private func moveIndicator(animated: Bool) {
        let button = buttons[selection]
        let cover = button.convert(button.cover, to: list)
        let start = indicator.layer?.presentation()?.position.y ?? indicator.layer?.position.y
        indicator.frame = CGRect(x: 0, y: cover.minY, width: 2.5, height: cover.height)
        guard let layer = indicator.layer else { return }
        layer.removeAnimation(forKey: "selection")
        guard animated, let start, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let movement = CABasicAnimation(keyPath: "position.y")
        movement.fromValue = start
        movement.toValue = layer.position.y
        movement.duration = IssueTransition.duration
        movement.timingFunction = CAMediaTimingFunction(controlPoints: 0.24, 0.72, 0.26, 1)
        layer.add(movement, forKey: "selection")
    }

    private func select(_ index: Int) {
        guard buttons.indices.contains(index), selection != index else { return }
        let previous = buttons[selection]
        previous.selected = false
        selection = index
        let button = buttons[index]
        button.selected = true
        button.scrollToVisible(button.bounds)
        moveIndicator(animated: true)
        IssueTransition.blend(previous.layer)
        IssueTransition.blend(button.layer)
        onSelect?(button.issue)
    }
}
