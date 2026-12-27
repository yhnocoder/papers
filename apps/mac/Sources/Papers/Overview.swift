import AppKit

private final class OverviewContents: NSView {
    override var isFlipped: Bool { true }
    var onDraw: ((CGContext) -> Void)?
    override func draw(_ dirtyRect: NSRect) {
        if let ctx = NSGraphicsContext.current?.cgContext { onDraw?(ctx) }
    }
    override func hitTest(_ point: NSPoint) -> NSView? {
        let hit = super.hitTest(point)
        return hit === self ? nil : hit
    }
}

private final class OverviewButton: NSButton {
    let item: OverviewLayout.Item
    private var area: NSTrackingArea?
    private var hover = false
    weak var overview: Overview?
    var selected = false { didSet { if oldValue != selected { needsDisplay = true; setAccessibilitySelected(selected) } } }
    var current = false { didSet { if oldValue != current { needsDisplay = true } } }
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { false }

    init(_ item: OverviewLayout.Item, in overview: Overview) {
        self.item = item
        self.overview = overview
        super.init(frame: item.frame)
        wantsLayer = true
        isBordered = false
        title = ""
        target = self
        action = #selector(selectItem)
        focusRingType = .none
        if item.destination == nil {
            setAccessibilityRole(.staticText)
        }
        setAccessibilityLabel(item.label)
        if item.destination == .resume { toolTip = item.label }
    }

    required init?(coder: NSCoder) { nil }

    override func hitTest(_ point: NSPoint) -> NSView? {
        item.destination == nil ? nil : super.hitTest(point)
    }

    @objc private func selectItem() {
        if let destination = item.destination { overview?.choose(destination) }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard item.destination != nil, area == nil else { return }
        let tracking = NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow, .mouseEnteredAndExited, .mouseMoved],
                                      owner: self, userInfo: nil)
        addTrackingArea(tracking)
        area = tracking
    }

    override func resetCursorRects() {
        if item.destination != nil { addCursorRect(visibleRect, cursor: .pointingHand) }
    }

    override func mouseEntered(with event: NSEvent) {
        if item.story != nil { overview?.point(to: self); return }
        hover = true
        needsDisplay = true
    }

    override func mouseMoved(with event: NSEvent) {
        if item.story != nil { overview?.point(to: self) }
    }

    override func mouseExited(with event: NSEvent) {
        if item.story != nil { overview?.leave(self); return }
        hover = false
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        item.draw(in: ctx, current: current, selected: selected, hover: hover || isHighlighted)
    }
}


final class Overview: NSView {
    let originalDate: String
    private let positions: [String: Int]
    private let index: IssueIndex
    private var bookmarks = [String: Int]()
    private(set) var issue: Magazine
    private var focus: Int? { positions[issue.date] }
    var previewing: Bool { issue.date != originalDate }
    var originalRow: Int? { previewing ? bookmarks[originalDate] : selectedRow }
    private var plan: OverviewLayout
    private var geometry: SpreadGeometry
    private let calendar = OverviewContents()
    private let volume = OverviewContents()
    private let printLayer = OverviewContents()
    private let original = OverviewContents()
    private let list = OverviewContents()
    private var header = [OverviewButton]()
    private var footer = [OverviewButton]()
    private var rows = [OverviewButton]()
    private let page = OverviewPage(frame: .zero)
    private var selectedRow: Int?
    private var leaf = 0
    private static var ink: [CGImage]?
    private var hoverWork: Task<Void, Never>?
    private weak var pending: OverviewButton?
    private(set) var closing = false
    var onZoom: ((Magazine.Plate, CGRect) -> Void)? {
        didSet { page.onZoom = onZoom }
    }
    var onSelect: ((Magazine, Int) -> Void)?
    var onDropped: (() -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(issue: Magazine, focus: Int, geometry: SpreadGeometry, row: Int?,
         editions: [Magazine], positions: [String: Int] = [:]) {
        self.issue = issue
        self.geometry = geometry
        originalDate = issue.date
        self.positions = positions.merging([issue.date: focus]) { _, new in new }
        index = IssueIndex(editions: editions, reading: issue.date)
        let rect = OverviewLayout.frame(for: geometry)
        plan = OverviewLayout(issue: issue, size: rect.size, resume: focus)
        super.init(frame: rect)
        wantsLayer = true
        clipsToBounds = false
        setAccessibilityRole(.group)
        setAccessibilityLabel("目录")
        volume.wantsLayer = true
        volume.clipsToBounds = false
        volume.onDraw = { [weak self] ctx in if let self { Stationery.fill(self.plan.book, in: ctx) } }
        printLayer.wantsLayer = true
        list.wantsLayer = true
        calendar.wantsLayer = true
        calendar.addSubview(index)
        calendar.clipsToBounds = false
        calendar.onDraw = { [weak index] ctx in
            guard let index, let base = index.superview else { return }
            let a = index.bounds.insetBy(dx: 2, dy: 2)
            let shape = CGMutablePath()
            shape.addLines(between: [CGPoint(x: a.minX,y: a.minY), CGPoint(x: a.maxX,y: a.minY),
                                     CGPoint(x: a.maxX,y: a.maxY), CGPoint(x: a.minX,y: a.maxY)].map { index.convert($0, to: base) })
            shape.closeSubpath()
            let s = abs(ctx.ctm.a)
            ctx.setFillColor(CGColor(srgbRed: 0.15, green: 0.10, blue: 0.04, alpha: 0.65))
            ctx.setShadow(offset: CGSize(width: 4*s, height: 10*s), blur: 16*s, color: CGColor(gray: 0, alpha: 0.72))
            ctx.addPath(shape)
            ctx.fillPath()
            ctx.setShadow(offset: CGSize(width: s, height: 4*s), blur: 4*s, color: CGColor(gray: 0, alpha: 0.62))
            ctx.addPath(shape)
            ctx.fillPath()
        }
        addSubview(calendar)
        addSubview(volume)
        original.wantsLayer = true
        volume.addSubview(original)
        volume.addSubview(printLayer)
        printLayer.addSubview(list)
        printLayer.addSubview(page)
        page.drawPaper = { [weak self] ctx in
            guard let self else { return }
            ctx.translateBy(x: -plan.previewFrame.minX, y: -plan.previewFrame.minY)
            volume.onDraw?(ctx)
        }
        page.onRead = { [weak self] n in self?.choose(.page(n)) }
        index.onSelect = { [weak self] edition in self?.previewEdition(edition) }
        arrange(row: plan.current ?? row)
    }

    required init?(coder: NSCoder) { nil }

    func fit(_ geometry: SpreadGeometry) {
        let rect = OverviewLayout.frame(for: geometry)
        guard !closing, frame != rect else { return }
        self.geometry = geometry
        printLayer.layer?.mask = nil
        frame = rect
        plan = OverviewLayout(issue: issue, size: rect.size, resume: focus)
        arrange(row: selectedRow)
    }

    private func arrange(row: Int?) {
        cancelHover()
        calendar.frame = CGRect(x: -18, y: 0, width: plan.indexWidth + 36, height: bounds.height)
        calendar.bounds = calendar.frame
        index.fit(width: plan.indexWidth, height: bounds.height)
        let pad = plan.book.insetBy(dx: -72, dy: -70)
        volume.frame = pad
        volume.bounds = pad
        volume.needsDisplay = true
        original.frame = pad
        original.bounds = pad
        printLayer.frame = plan.book
        printLayer.bounds = plan.book
        printLayer.onDraw = { [weak self] ctx in self?.plan.drawSheet(in: ctx) }
        printLayer.needsDisplay = true
        list.frame = plan.scrollFrame
        page.frame = plan.previewFrame
        for button in header { button.removeFromSuperview() }
        header = plan.header.map { OverviewButton($0, in: self) }
        for button in header { printLayer.addSubview(button) }
        let row = row.flatMap { plan.items.indices.contains($0) ? $0 : nil }
        showLeaf(row.map(plan.leaf(for:)) ?? 0, row: row, animated: false)
    }

    func setPaper(_ image: CGImage, frame: Frame, printed: Bool = false) {
        let sheet = printed ? original : volume
        sheet.onDraw = { [weak self] ctx in
            guard let self else { return }
            let original = frame.geometry
            let factor = plan.scale / original.zoom
            ctx.paint(image, at: CGRect(x: plan.indexWidth-original.origin.x*factor, y: -original.origin.y*factor,
                                        width: frame.size.width*factor, height: frame.size.height*factor))
        }
        sheet.needsDisplay = true
        if !printed { page.needsDisplay = true }
    }

    private func previewEdition(_ edition: Magazine) {
        guard !closing, issue.date != edition.date else { return }
        bookmarks[issue.date] = selectedRow
        issue = edition
        plan = OverviewLayout(issue: edition, size: bounds.size, resume: focus)
        arrange(row: bookmarks[edition.date] ?? plan.current)
        IssueTransition.blend(printLayer.layer)
    }

    private func cancelHover() {
        hoverWork?.cancel()
        pending = nil
    }

    fileprivate func leave(_ button: OverviewButton) {
        if pending === button { cancelHover() }
    }

    fileprivate func point(to button: OverviewButton) {
        guard !closing, button !== pending else { return }
        cancelHover()
        guard !button.selected else { return }
        pending = button
        hoverWork = Task { [weak self, weak button] in
            try? await Task.sleep(for: .milliseconds(45))
            guard !Task.isCancelled, let self, let button else { return }
            pending = nil
            select(button.tag)
        }
    }

    private func showLeaf(_ i: Int, row: Int? = nil, animated: Bool = true) {
        guard plan.leaves.indices.contains(i) else { return }
        cancelHover()
        leaf = i
        let sheet = plan.leaves[i]
        for button in rows { button.removeFromSuperview() }
        rows = sheet.rows.map { j in
            let button = OverviewButton(plan.items[j], in: self)
            button.current = j == plan.current
            button.tag = j
            list.addSubview(button)
            return button
        }
        for button in header {
            if case .section(let name) = button.item.destination { button.current = name == sheet.section }
        }
        for button in footer { button.removeFromSuperview() }
        footer = plan.foot(of: leaf).map { OverviewButton($0, in: self) }
        for button in footer { printLayer.addSubview(button) }
        if let j = row ?? plan.previewRow(on: i) { select(j, animated: animated) }
        if animated { IssueTransition.blend(list.layer) }
    }

    private func select(_ row: Int, animated: Bool = true) {
        guard plan.items.indices.contains(row), let story = plan.items[row].story else { return }
        guard plan.leaves[leaf].rows.contains(row) else { showLeaf(plan.leaf(for: row), row: row); return }
        selectedRow = row
        for button in rows where button.selected != (button.tag == row) {
            button.selected = button.tag == row
            if animated { IssueTransition.blend(button.layer) }
        }
        page.show(story, in: issue, animated: animated)
    }

    func choose(_ destination: OverviewLayout.Destination) {
        guard !closing else { return }
        cancelHover()
        switch destination {
        case .page(let n): onSelect?(issue, n)
        case .resume: onSelect?(issue, focus ?? 1)
        case .dropped: onDropped?()
        case .section(let name):
            if let i = plan.leaves.firstIndex(where: { $0.section == name }) { showLeaf(i) }
        }
    }

    override func scrollWheel(with event: NSEvent) {}

    func handle(_ event: NSEvent) {
        guard !closing else { return }
        cancelHover()
        if let key = event.charactersIgnoringModifiers, key == "[" || key == "]" {
            index.advance(key == "[" ? 1 : -1)
            return
        }
        guard let i = selectedRow else { return }
        switch event.keyCode {
        case 36, 76: if let target = plan.items[i].destination { choose(target) }
        case 125, 126: select(i + (event.keyCode == 125 ? 1 : -1))
        case 124: showLeaf(leaf+1)
        case 123: showLeaf(leaf-1)
        default: break
        }
    }

    static func prepareInk() {
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion, ink == nil else { return }
        Task {
            if let masks = await InkRenderer.contentsMasks(), !masks.isEmpty { ink = masks }
        }
    }

    func show() { develop(opening: true) }

    func dismiss(completion: @escaping () -> Void) {
        guard !closing else { return }
        closing = true
        cancelHover()
        develop(opening: false, completion: completion)
    }

    private func develop(opening: Bool, completion: (() -> Void)? = nil) {
        guard let z = volume.layer, let calendar = calendar.layer, let paper = printLayer.layer, let page = original.layer,
              !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            original.isHidden = true
            completion?()
            return
        }
        let startTime = CACurrentMediaTime()
        let retreat = 0.30
        let curve = CAMediaTimingFunction(controlPoints: 0.32, 0, 0.16, 1)
        func motion<T>(_ target: CALayer, key: String, from: T, to: T, length: Double, delay: Double = 0) {
            let animation = CABasicAnimation(keyPath: key)
            animation.fromValue = from
            animation.toValue = to
            animation.timingFunction = curve
            animation.duration = length
            animation.beginTime = target.convertTime(startTime, from: nil) + delay
            animation.fillMode = .both
            animation.isRemovedOnCompletion = opening
            target.add(animation, forKey: key)
        }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock { [weak self] in
            MainActor.assumeIsolated {
                if opening, let self, !self.closing { self.printLayer.layer?.mask = nil }
                completion?()
            }
        }
        func developInk(_ target: CALayer, appearing: Bool, length: Double, delay: Double = 0) {
            guard let ink = Self.ink else {
                let end: CGFloat = appearing ? 1 : 0
                motion(target, key: "opacity", from: 1 - end, to: end, length: length, delay: delay)
                return
            }
            let mask = target.mask ?? CALayer()
            mask.frame = plan.book
            let frames = CAKeyframeAnimation(keyPath: "contents")
            let current = mask.presentation()?.contents as AnyObject?
            let last = ink.firstIndex { $0 === current } ?? ink.count - 1
            frames.values = appearing ? ink : Array(ink[...last].reversed())
            frames.calculationMode = .discrete
            frames.duration = length
            frames.beginTime = target.convertTime(startTime, from: nil) + delay
            frames.fillMode = .backwards
            mask.contents = appearing ? ink.last : ink.first
            target.mask = mask
            mask.add(frames, forKey: "develop")
        }
        developInk(paper, appearing: opening, length: opening ? 1.0 : retreat)
        let ratio = geometry.zoom / plan.scale
        let x = geometry.size.width/2 - frame.minX - plan.book.midX
        var expanded = CATransform3DMakeScale(ratio, ratio, 1)
        expanded.m41 = x + (0.5 - z.anchorPoint.x) * z.bounds.width * (1-ratio)
        expanded.m42 = (0.5 - z.anchorPoint.y) * z.bounds.height * (1-ratio)
        let start = opening ? expanded : z.presentation()?.transform ?? CATransform3DIdentity
        motion(z, key: "transform", from: NSValue(caTransform3D: start),
               to: NSValue(caTransform3D: opening ? CATransform3DIdentity : expanded),
               length: opening ? 0.48 : 0.50, delay: opening ? 0 : 0.10)
        if opening {
            motion(calendar, key: "opacity", from: 0, to: 1, length: 0.21)
            page.opacity = 0
            motion(page, key: "opacity", from: 1, to: 0, length: 0.18)
        } else {
            motion(calendar, key: "opacity", from: calendar.presentation()?.opacity ?? 1, to: 0, length: retreat)
            page.removeAnimation(forKey: "opacity")
            page.opacity = 1
            developInk(page, appearing: true, length: 0.90, delay: retreat)
        }
        CATransaction.commit()
    }

    override func mouseDown(with event: NSEvent) {}
}
