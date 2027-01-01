import AppKit

final class FeatureButton: NSButton {
    private let actionBlock: () -> Void
    private var hovering = false {
        didSet { needsDisplay = true }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if trackingAreas.isEmpty {
            addTrackingArea(NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow, .mouseEnteredAndExited],
                                            owner: self, userInfo: nil))
        }
    }

    override func mouseEntered(with event: NSEvent) { hovering = true }
    override func mouseExited(with event: NSEvent) { hovering = false }

    override func draw(_ dirtyRect: NSRect) {
        if hovering || isHighlighted {
            NSColor.labelColor.withAlphaComponent(isHighlighted ? 0.13 : 0.07).setFill()
            NSBezierPath(roundedRect: bounds, xRadius: 6, yRadius: 6).fill()
        }
        if image != nil { super.draw(dirtyRect); return }
        let text = attributedTitle
        let size = text.size()
        text.draw(at: CGPoint(x: bounds.midX - size.width / 2, y: bounds.midY - size.height / 2))
    }

    init(_ name: String, _ action: @escaping () -> Void) {
        actionBlock = action
        super.init(frame: .zero)
        title = ""
        isBordered = false
        setAccessibilityLabel(name)
        target = self
        self.action = #selector(press)
    }

    required init?(coder: NSCoder) { nil }
    @objc private func press() { actionBlock() }
    override func resetCursorRects() { addCursorRect(bounds, cursor: .pointingHand) }
}

final class FeatureDock: NSView {
    private let status: String
    private let ready: Bool
    let caption = CALayer()
    let label = CATextLayer()
    let expanded: Bool
    static let arrowWidth: CGFloat = 32
    var prominent: Bool { active || ready || expanded }
    private let active: Bool
    private let record: FeatureRecord
    override var isFlipped: Bool { true }

    init(_ draft: FeatureDraft, expanded: Bool,
         toggle: @escaping () -> Void, read: @escaping () -> Void) {
        self.expanded = expanded
        record = draft.record
        active = draft.generating && !draft.paused && !expanded
        ready = draft.ready && !expanded && !record.unread.isEmpty && !draft.generating && !draft.translating && draft.remaining == 0
        if expanded { status = "收起" }
        else if draft.generating { status = draft.status }
        else if draft.translating { status = "补译中" }
        else if ready { status = "阅读 Featured" }
        else if draft.remaining > 0 { status = "待重试 \(draft.remaining) 篇" }
        else { status = "已发布 \(draft.record.completed.count) 篇" }
        let textWidth = ceil((status as NSString).size(withAttributes: [.font: Self.font]).width)
        let width = 28 + textWidth + (ready ? 12 : 1) + Self.arrowWidth
        super.init(frame: CGRect(x: 0, y: 0, width: width, height: 26))
        caption.anchorPoint = .zero
        caption.position = CGPoint(x: 25, y: 0)
        caption.masksToBounds = true
        label.string = NSAttributedString(string: status, attributes: [.font: Self.font, .foregroundColor: NSColor.footerInk])
        label.frame = CGRect(x: 3, y: 5.5, width: textWidth + 1, height: 16)
        caption.addSublayer(label)
        if ready {
            let line = CALayer()
            line.frame = CGRect(x: textWidth + 12, y: -0.5, width: 0.5, height: 16)
            line.backgroundColor = NSColor.footerInk.withAlphaComponent(0.25).cgColor
            label.addSublayer(line)
        }
        let main = FeatureButton(ready ? status : expanded ? "收起选稿条" : "展开选稿条 · \(status)", ready ? read : toggle)
        main.toolTip = expanded ? "收起选稿条 (Esc)" : ready ? status : "展开选稿条"
        main.frame = bounds
        if ready {
            main.frame.size.width -= Self.arrowWidth
            let more = FeatureButton("展开选稿条", toggle)
            more.frame = CGRect(x: main.frame.maxX, y: 0, width: Self.arrowWidth, height: bounds.height)
            more.toolTip = "展开选稿条"
            addSubview(more)
        }
        addSubview(main)
    }

    required init?(coder: NSCoder) { nil }
    private static let font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)

    func position(_ size: CGSize) {
        let origin = CGPoint(x: size.width - frame.width - 15, y: (size.height - frame.height) / 2)
        if frame.origin != origin { setFrameOrigin(origin) }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let cream = NSColor(srgbRed: 0.99, green: 0.96, blue: 0.89, alpha: 0.95)
        if active, !record.batch.isEmpty {
            let progress = 1 - CGFloat(record.active.count) / CGFloat(record.batch.count)
            let track = CGRect(x: 8, y: bounds.maxY - 2.5, width: bounds.width - 16, height: 1)
            ctx.setFillColor(cream.withAlphaComponent(0.14).cgColor)
            ctx.fill(track)
            ctx.setFillColor(cream.withAlphaComponent(0.68).cgColor)
            ctx.fill(CGRect(x: track.minX, y: track.minY, width: track.width * progress, height: track.height))
        }
    }
}

private extension NSColor {
    static let footerInk = NSColor(srgbRed: 0.99, green: 0.96, blue: 0.89, alpha: 1)
}


final class FeatureBar: NSView {
    private let draft: FeatureDraft
    private let group: FeatureDraft.Group
    private unowned let tools: FeatureTools
    private let list: FeatureButton
    var listLayer: CALayer? { list.layer }
    private let action: FeatureButton
    private let countdown: FeatureDraft.Countdown?
    private var selectedTab: FeatureButton?
    private var tabs = [FeatureButton]()
    private var entries = [FeatureButton]()

    private var shortTitles = [String: String]()
    private var underline = CGRect.zero
    private var divider: CGFloat = 0
    var showingList = false {
        didSet {
            list.setAccessibilityValue(showingList ? 1 : 0)
            needsDisplay = true
        }
    }

    override var isFlipped: Bool { true }

    init(_ draft: FeatureDraft, group: FeatureDraft.Group, tools: FeatureTools) {
        self.draft = draft
        self.group = group
        self.tools = tools
        list = FeatureButton("选稿清单") { [weak tools] in tools?.toggleDetails() }
        let undo = group == .active ? draft.countdown : nil
        countdown = undo
        let label: String
        switch group {
        case .candidates: label = "重试 \(draft.remaining) 篇"
        case .active:
            if let undo { label = Self.undoLabel(undo.remaining) }
            else if draft.paused { label = "发布 Featured" }
            else if draft.record.active.isEmpty { label = "查看进度" }
            else { label = "停止生成" }
        case .completed: label = "阅读 Featured"
        }
        action = FeatureButton(label) { [weak tools] in tools?.perform(group, undo: undo) }
        super.init(frame: .zero)
        setAccessibilityRole(.group)
        setAccessibilityLabel("选稿条")
        list.wantsLayer = true
        list.image = NSImage(systemSymbolName: "list.bullet", accessibilityDescription: "选稿清单")
        list.contentTintColor = .footerInk
        list.toolTip = "选稿清单"
        addSubview(list)
        action.attributedTitle = Self.title(label, weight: .medium)
        addSubview(action)
        for item in draft.groups {
            let title = item == .active ? draft.status : "\(item.rawValue)  \(draft.ids(item).count)"
            let tab = FeatureButton(title) { [weak tools] in
                if item == .active && item == group { tools?.toggleDetails() } else { tools?.select(item) }
            }
            tab.attributedTitle = Self.title(title, weight: item == group ? .semibold : .regular,
                                            alpha: item == group ? 1 : 0.75)
            tab.setAccessibilityValue(item == group ? 1 : 0)
            if item == group { selectedTab = tab }
            tabs.append(tab)
            addSubview(tab)
        }
    }

    required init?(coder: NSCoder) { nil }

    private static func undoLabel(_ seconds: Double) -> String {
        "撤销 \(max(1, Int(ceil(seconds))))s"
    }

    private func showCountdown(_ timer: FeatureDraft.Countdown) {
        let remaining = timer.remaining
        guard remaining > 0 else { return }
        action.toolTip = "撤销刚选的这篇，不影响其他论文"
        action.wantsLayer = true
        let track = CALayer()
        track.frame = CGRect(x: 9, y: action.bounds.height - 3, width: action.bounds.width - 18, height: 2)
        track.backgroundColor = NSColor.footerInk.withAlphaComponent(0.2).cgColor
        track.cornerRadius = 1
        track.masksToBounds = true
        action.layer?.addSublayer(track)
        let fill = CALayer()
        fill.anchorPoint = .zero
        fill.backgroundColor = NSColor.footerInk.cgColor
        fill.bounds.size.height = track.bounds.height
        track.addSublayer(fill)
        let drain = CABasicAnimation(keyPath: "bounds.size.width")
        drain.fromValue = track.bounds.width * (remaining / (timer.duration / .seconds(1)))
        drain.toValue = 0
        drain.duration = remaining
        drain.timingFunction = CAMediaTimingFunction(name: .linear)
        fill.add(drain, forKey: "countdown")
        Task { [weak action] in
            while action != nil {
                let next = Int(ceil(timer.remaining)) - 1
                guard next > 0 else { return }
                do { try await Task.sleep(until: timer.deadline - .seconds(next), clock: .continuous) }
                catch { return }
                let label = Self.undoLabel(timer.remaining)
                action?.attributedTitle = Self.title(label, weight: .medium)
                action?.setAccessibilityLabel(label)
                action?.needsDisplay = true
            }
        }
    }

    private static func title(_ name: String, weight: NSFont.Weight = .regular, alpha: CGFloat = 1,
                              size: CGFloat = 12.5) -> NSAttributedString {
        NSAttributedString(string: name, attributes: [
            .font: NSFont.monospacedDigitSystemFont(ofSize: size, weight: weight),
            .foregroundColor: NSColor.footerInk.withAlphaComponent(alpha)
        ])
    }

    private func shortTitle(_ article: Magazine.Article, id: String) -> String {
        if let cached = shortTitles[id] { return cached }
        let phrase = article.title.prefix { !"：:，,。".contains($0) }
        var name = phrase.isEmpty ? article.title : String(phrase)
        if name.count > 7, name.first?.isASCII == false {
            var end = name.endIndex
            var count = 0
            name.enumerateSubstrings(in: name.startIndex..., options: [.byWords, .localized]) { _, range, _, stop in
                end = range.upperBound
                count += 1
                if count == 3 { stop = true }
            }
            name = String(name[..<end])
        }
        shortTitles[id] = name
        return name
    }

    func fit(_ rect: CGRect) {
        guard rect != frame else { return }
        let resized = frame.size != rect.size
        frame = rect
        guard resized else { return }
        list.frame = CGRect(x: bounds.width - 32, y: 3, width: 32, height: 28)
        let room = list.frame.minX - 8
        let tabWidths = tabs.map { ceil($0.attributedTitle.size().width) + 14 }
        let actionWidth = ceil(countdown == nil ? action.attributedTitle.size().width : Self.title("停止生成", weight: .medium).size().width) + 20
        let fixed = tabWidths.reduce(0, +) + 26 + actionWidth
        let width = fitEntries(in: room - fixed)
        let left = max(0, min(room - fixed - width, (superview?.bounds.midX ?? frame.midX) - frame.minX - (fixed + width)/2))
        var x = floor(left)
        for (tab, w) in zip(tabs, tabWidths) {
            tab.frame = CGRect(x: x, y: 2, width: w, height: 30)
            if tab === selectedTab {
                underline = CGRect(x: x + 8, y: 29, width: w - 16, height: 1)
            }
            x += w
        }
        divider = x + 8
        x += 16
        for entry in entries {
            entry.frame.origin.x += x
            addSubview(entry)
        }
        let firstLayout = action.frame.isEmpty
        action.frame = CGRect(x: x + width + 10, y: 4, width: actionWidth, height: 26)
        if let countdown, firstLayout { showCountdown(countdown) }
        needsDisplay = true
    }

    private func fitEntries(in available: CGFloat) -> CGFloat {
        for entry in entries { entry.removeFromSuperview() }
        entries.removeAll()

        let articles = draft.articles(in: group)
        let order = draft.record.selected
        var x: CGFloat = 0
        var shown = 0
        for (index, article) in articles.enumerated() {
            guard let id = article.id else { continue }
            let more: CGFloat = index == articles.count - 1 ? 0 : 34

            let room = available - x - more
            guard room >= 74 else { break }
            let count = (order.firstIndex(of: id) ?? index) + 1
            let number = NSMutableAttributedString(attributedString: Self.title(String(format: "%02d  ", count),
                                                                                alpha: 0.72, size: 11))
            let title = shortTitle(article, id: id)
            let maxWidth = min(108, room - 16 - ceil(number.size().width))
            var name = title.prefix(18)
            var short = Self.title(String(name) + (name.count < title.count ? "…" : ""), weight: .medium)
            while short.size().width > maxWidth && !name.isEmpty {
                name = name.dropLast()
                short = Self.title(String(name) + "…", weight: .medium)
            }
            number.append(short)
            let active = group == .active
            let button = FeatureButton((active ? "查看进度 " : "前往 ") + article.title) { [weak tools] in
                if active { tools?.showProgress(id) } else { tools?.jump(id) }
            }
            button.attributedTitle = number
            button.toolTip = active ? "查看生成进度 · " + article.title : article.title
            button.frame = CGRect(x: x, y: 2, width: ceil(number.size().width) + 16, height: 30)
            entries.append(button)
            x = button.frame.maxX
            shown += 1
        }
        if shown < articles.count {
            let n = articles.count - shown
            let more = FeatureButton("另有 \(n) 篇，打开选稿清单") { [weak tools] in tools?.toggleDetails() }
            more.attributedTitle = Self.title("+\(n)", weight: .medium)
            more.frame = CGRect(x: x, y: 2, width: 34, height: 30)
            more.toolTip = "选稿清单"
            entries.append(more)
            x += more.frame.width
        }
        return x
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        NSColor.footerInk.setFill()
        ctx.fill(underline)
        NSColor.footerInk.withAlphaComponent(0.27).setFill()
        ctx.fill(CGRect(x: divider, y: 9, width: 0.5, height: 16))
        if group != .active {
            NSColor(srgbRed: 0.69, green: 0.22, blue: 0.12, alpha: 0.96).setFill()
            NSBezierPath(roundedRect: action.frame, xRadius: 6, yRadius: 6).fill()
        }
        if showingList {
            NSColor.footerInk.withAlphaComponent(0.14).setFill()
            NSBezierPath(roundedRect: list.frame, xRadius: 6, yRadius: 6).fill()
        }
    }
}
