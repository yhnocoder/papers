import AppKit

private final class TrayRows: NSView {
    var rowHeight: CGFloat = 0
    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext, rowHeight > 0 else { return }
        NSColor.paperLine.setFill()
        for y in stride(from: rowHeight, to: bounds.height, by: rowHeight) {
            ctx.fill(CGRect(x: 0, y: y, width: bounds.width, height: 0.5))
        }
    }
}

final class FeatureTray: NSView {
    private let draft: FeatureDraft
    private unowned let tools: FeatureTools
    private let list = NSScrollView()
    private let rows = TrayRows()
    private let tabs = NSView()
    private var group: FeatureDraft.Group
    private var details = [String: NSTextField]()
    private var clock: Task<Void, Never>?
    private let margin: CGFloat = 16
    private let header: CGFloat = 46
    private let height: CGFloat = 70
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(_ draft: FeatureDraft, group: FeatureDraft.Group, tools: FeatureTools) {
        self.draft = draft
        self.group = group
        self.tools = tools
        super.init(frame: .zero)
        wantsLayer = true
        setAccessibilityRole(.group)
        setAccessibilityLabel("选稿清单")
        list.drawsBackground = false
        list.hasVerticalScroller = true
        list.scrollerStyle = .overlay
        list.automaticallyAdjustsContentInsets = false
        list.autohidesScrollers = true
        list.documentView = rows
        addSubview(list)
        addSubview(tabs)
        appearance = NSAppearance(named: .aqua)
    }

    required init?(coder: NSCoder) { nil }

    func reveal(_ id: String) {
        guard let row = details[id]?.superview else { return }
        row.scrollToVisible(row.bounds)
    }

    override func viewDidMoveToSuperview() {
        super.viewDidMoveToSuperview()
        clock?.cancel()
        guard superview != nil else { return }
        clock = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(1)) } catch { return }
                guard let self else { return }
                for (id, label) in details { label.stringValue = draft.detail(id) }
            }
        }
    }

    func enter() {
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let motion = CABasicAnimation(keyPath: "transform.translation.y")
        motion.fromValue = 10
        motion.toValue = 0
        motion.duration = 0.17
        motion.timingFunction = CAMediaTimingFunction(name: .easeOut)
        layer?.add(motion, forKey: "rise")
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0
        fade.toValue = 1
        fade.duration = 0.13
        layer?.add(fade, forKey: "fade")
    }


    func fit(_ geometry: SpreadGeometry) {
        let size = geometry.size
        let width = min(414, max(360, floor(size.width * 0.41)))
        let extent = height * CGFloat(min(4, draft.ids(group).count))
        let h = header + extent + 9
        let right = min(size.width - 56, geometry.origin.x + 1418 * geometry.zoom - 8)
        let rect = CGRect(x: floor(right - width), y: size.height - 56 - h, width: width, height: h)
        guard frame != rect else { return }
        let resized = frame.size != rect.size
        frame = rect
        if resized {
            Stationery.shadow(self, radius: 11, offset: 4, inset: 1)
            update(group)
        }
    }

    func update(_ group: FeatureDraft.Group) {
        if self.group != group { list.contentView.scroll(to: .zero) }
        self.group = group
        let articles = draft.articles(in: group)
        let total = articles.count
        for tab in tabs.subviews { tab.removeFromSuperview() }
        tabs.frame = CGRect(x: 0, y: 7, width: bounds.width - margin + 6, height: 34)
        var x = tabs.bounds.width
        for item in draft.groups.reversed() {
            let label = item == .active ? draft.status : "\(item.rawValue)  \(draft.ids(item).count)"
            let tab = FeatureButton(label) { [weak tools] in tools?.select(item) }
            tab.attributedTitle = NSAttributedString(string: label, attributes: [
                .font: NSFont.systemFont(ofSize: 12, weight: item == group ? .semibold : .regular),
                .foregroundColor: item == group ? NSColor.paperAccent : .paperMuted
            ])
            tab.setAccessibilityValue(item == group ? 1 : 0)
            let w = ceil(tab.attributedTitle.size().width) + 14
            x -= w
            tab.frame = CGRect(x: x, y: 1, width: w, height: 30)
            tabs.addSubview(tab)
        }
        let offset = list.contentView.bounds.origin
        details.removeAll()
        for row in rows.subviews { row.removeFromSuperview() }
        rows.rowHeight = height
        let width = bounds.width - 2 * margin
        let extent = CGFloat(min(4, total)) * height
        list.frame = CGRect(x: margin, y: header, width: width, height: extent)
        rows.frame = CGRect(x: 0, y: 0, width: width, height: CGFloat(total) * height)
        let orderIDs = draft.record.selected
        for (index, article) in articles.enumerated() {
            guard let id = article.id else { continue }
            let row = NSView(frame: CGRect(x: 0, y: height * CGFloat(index), width: width, height: height))
            let order = NSTextField(labelWithString: String(format: "%02d", (orderIDs.firstIndex(of: id) ?? index) + 1))
            order.font = .monospacedDigitSystemFont(ofSize: 11, weight: .medium)
            order.textColor = .paperAccent
            order.frame = CGRect(x: 1, y: (height - 16) / 2, width: 25, height: 16)
            row.addSubview(order)
            let title = NSTextField(wrappingLabelWithString: article.title)
            title.font = NSFont(name: "Songti SC Bold", size: 14)
            title.textColor = .paperInk
            title.maximumNumberOfLines = group == .active ? 2 : 3
            title.cell?.truncatesLastVisibleLine = true
            title.preferredMaxLayoutWidth = width - 72
            let h = min(group == .active ? 39 : 60, ceil(title.intrinsicContentSize.height))
            title.frame = CGRect(x: 32, y: (height - h + (group == .active ? 18 : 0)) / 2, width: width - 72, height: h)
            row.addSubview(title)
            if group == .active {
                let detail = NSTextField(labelWithString: draft.detail(id))
                detail.font = .monospacedDigitSystemFont(ofSize: 11, weight: .regular)
                detail.textColor = .paperMuted
                detail.frame = CGRect(x: 32, y: title.frame.minY - 18, width: width - 72, height: 16)
                row.addSubview(detail)
                details[id] = detail
            }
            let open = FeatureButton("前往 \(article.title)") { [weak tools] in tools?.jump(id) }
            open.frame = CGRect(x: 0, y: 0, width: width - 42, height: height)
            open.toolTip = article.title
            row.addSubview(open)
            if draft.canUndo(id) || (group == .completed && draft.editable && !draft.generating) {
                let remove = FeatureButton("移出选稿 · \(article.title)") { [weak draft, group] in
                    if group == .completed { draft?.removeCompleted(id) } else { draft?.toggle(id) }
                }
                remove.image = NSImage(systemSymbolName: "xmark", accessibilityDescription: "移出选稿")
                remove.contentTintColor = .paperMuted
                remove.frame = CGRect(x: width - 38, y: (height - 25) / 2, width: 25, height: 25)
                row.addSubview(remove)
            }
            rows.addSubview(row)
        }
        list.contentView.scroll(to: CGPoint(x: 0, y: min(offset.y, max(0, rows.bounds.height - extent))))
        list.reflectScrolledClipView(list.contentView)
        rows.needsDisplay = true
        needsDisplay = true
    }

    override func mouseDown(with event: NSEvent) {}

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let shape = CGPath(roundedRect: bounds, cornerWidth: 6, cornerHeight: 6, transform: nil)
        ctx.addPath(shape)
        ctx.clip()
        Stationery.fill(bounds, in: ctx)
        NSColor.paperLine.setFill()
        ctx.fill(CGRect(x: margin, y: header, width: bounds.width - margin * 2, height: 1))
        OverviewLayout.Text("Featured", font: Stationery.serif("Medium", size: 24, fallback: "Baskerville"),
                            color: .paperAccent, x: margin, y: 13, kern: -0.8).draw()
        ctx.addPath(shape)
        ctx.setStrokeColor(NSColor.paperMuted.withAlphaComponent(0.45).cgColor)
        ctx.setLineWidth(1)
        ctx.strokePath()
    }
}
