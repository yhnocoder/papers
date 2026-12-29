import AppKit

private final class OverviewContents: NSView {
    override var isFlipped: Bool { true }
    var onDraw: ((CGContext) -> Void)?
    override func draw(_ dirtyRect: NSRect) {
        if let ctx = NSGraphicsContext.current?.cgContext { onDraw?(ctx) }
    }

}

private final class OverviewButton: NSButton {
    private static let pictures: NSCache<NSURL, CGImage> = {
        let cache = NSCache<NSURL, CGImage>()
        cache.totalCostLimit = 32 * 1024 * 1024
        return cache
    }()
    private static let decoding: OperationQueue = {
        let queue = OperationQueue()
        queue.maxConcurrentOperationCount = 4
        queue.qualityOfService = .userInitiated
        return queue
    }()
    private var picture: CGImage?
    private var requested = false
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
        isBordered = false
        title = ""
        target = self
        action = #selector(selectItem)
        focusRingType = .none
        setAccessibilityLabel(item.label)
    }

    required init?(coder: NSCoder) { nil }

    @objc private func selectItem() {
        overview?.choose(item.destination)
    }

    override func mouseDown(with event: NSEvent) {
        if let box = item.thumbnail, let plate = item.plate, box.contains(convert(event.locationInWindow, from: nil)),
           let zoom = overview?.onZoom {
            zoom(plate, convert(box, to: nil))
        } else {
            super.mouseDown(with: event)
        }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard area == nil else { return }
        let tracking = NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow, .mouseEnteredAndExited],
                                      owner: self, userInfo: nil)
        addTrackingArea(tracking)
        area = tracking
    }

    override func resetCursorRects() {
        addCursorRect(visibleRect, cursor: .pointingHand)
    }

    override func mouseEntered(with event: NSEvent) {
        hover = true
        needsDisplay = true
    }

    override func mouseExited(with event: NSEvent) {
        hover = false
        needsDisplay = true
    }

    func loadThumbnail() {
        guard !requested, let plate = item.plate, let overview else { return }
        requested = true
        let url = overview.issue.resource(plate.file)
        if let cached = Self.pictures.object(forKey: url as NSURL) {
            picture = cached
            needsDisplay = true
            return
        }
        Self.decoding.addOperation { [weak self] in
            guard self != nil, let bitmap = try? Papers.image(url, limit: 360) else { return }
            Task { @MainActor [weak self] in
                Self.pictures.setObject(bitmap, forKey: url as NSURL, cost: bitmap.bytesPerRow * bitmap.height)
                self?.picture = bitmap
                self?.needsDisplay = true
            }
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        if window == nil, picture == nil, let plate = item.plate, let overview {
            picture = try? Papers.image(overview.issue.resource(plate.file), limit: 360)
        }
        item.draw(in: ctx, current: current || selected, hover: hover || isHighlighted, picture: picture)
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
    private let paper = OverviewContents()
    private let contents = OverviewContents()
    private let articles = OverviewContents()
    private let scroll = NSScrollView()
    private let list = OverviewContents()
    private var header = [OverviewButton]()
    private var rows = [OverviewButton]()
    private var selectedRow: Int?
    private(set) static var ink: [CGImage]?
    private(set) var closing = false
    private var book: CALayer?
    private weak var previous: CALayer?
    var onZoom: ((Magazine.Plate, CGRect) -> Void)?
    var onSelect: ((Magazine, Int) -> Void)?
    var onDropped: (() -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(issue: Magazine, focus: Int, geometry: SpreadGeometry, row: Int?,
         editions: [Magazine], positions: [String: Int] = [:]) {
        self.issue = issue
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
        addSubview(paper)
        paper.wantsLayer = true
        paper.onDraw = { [weak self] ctx in
            guard let self else { return }
            Stationery.fill(bounds, in: ctx)
        }
        paper.addSubview(contents)
        contents.wantsLayer = true
        contents.addSubview(index)
        contents.addSubview(articles)
        articles.wantsLayer = true
        articles.onDraw = { [weak self] ctx in
            guard let frame = self?.plan.scrollFrame else { return }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(CGRect(x: frame.minX, y: frame.minY-1, width: frame.width, height: 1))
        }
        scroll.drawsBackground = false
        scroll.contentView.drawsBackground = false
        scroll.automaticallyAdjustsContentInsets = false
        list.canDrawSubviewsIntoLayer = true
        scroll.documentView = list
        scroll.contentView.postsBoundsChangedNotifications = true
        NotificationCenter.default.addObserver(self, selector: #selector(markSection), name: NSView.boundsDidChangeNotification,
                                               object: scroll.contentView)
        articles.addSubview(scroll)
        list.onDraw = { [weak self] ctx in self?.plan.drawHeadings(in: ctx) }
        index.onSelect = { [weak self] edition in self?.previewEdition(edition) }
        arrange(row: plan.current ?? row)
    }

    required init?(coder: NSCoder) { nil }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if window != nil { markSection() }
    }

    func fit(_ geometry: SpreadGeometry) {
        let rect = OverviewLayout.frame(for: geometry)
        guard !closing, frame != rect else { return }
        let first = plan.items.firstIndex { $0.frame.maxY > scroll.documentVisibleRect.minY }
        frame = rect
        plan = OverviewLayout(issue: issue, size: rect.size, resume: focus)
        arrange(row: selectedRow, anchor: first)
    }

    private func arrange(row: Int?, anchor: Int? = nil) {
        paper.frame = bounds
        contents.frame = bounds
        articles.frame = bounds
        let outline = CAShapeLayer()
        outline.frame = bounds
        outline.path = PaperStack.outline(bounds)
        paper.layer?.mask = outline
        Stationery.shadow(self, radius: 20, offset: 10, inset: 4)
        paper.needsDisplay = true
        articles.needsDisplay = true
        index.fit(width: plan.indexWidth, height: bounds.height)
        for button in header + rows { button.removeFromSuperview() }
        header = plan.header.map { OverviewButton($0, in: self) }
        for button in header { articles.addSubview(button) }
        scroll.frame = plan.scrollFrame
        list.frame = CGRect(x: 0, y: 0, width: scroll.contentSize.width, height: plan.height)
        selectedRow = row.flatMap { plan.items.indices.contains($0) ? $0 : nil }
        rows = plan.items.enumerated().map { i, item in
            let button = OverviewButton(item, in: self)
            button.selected = i == selectedRow
            list.addSubview(button)
            return button
        }
        let target = (anchor ?? selectedRow).flatMap { rows.indices.contains($0) ? rows[$0].frame : nil }
        move(to: target.map { anchor == nil ? $0.midY-scroll.contentSize.height/2 : $0.minY-1 } ?? 0)
        markSection()
        list.needsDisplay = true
        needsDisplay = true
    }

    private func move(to y: CGFloat, animated: Bool = false) {
        let target = CGPoint(x: 0, y: max(0, min(y, plan.height-scroll.contentSize.height)))
        guard animated, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            list.scroll(target)
            return
        }
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.32
            context.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
            scroll.contentView.animator().setBoundsOrigin(target)
        }
    }

    @objc private func markSection() {
        let visible = scroll.documentVisibleRect
        if window != nil {
            for row in rows where row.frame.intersects(visible) { row.loadThumbnail() }
        }
        let part = visible.maxY >= plan.height-1 && visible.minY > 0 ? plan.sections.last :
            plan.sections.last { $0.y <= visible.minY + 40*plan.scale }
        for button in header {
            if case .section(let name) = button.item.destination { button.current = name == part?.name }
        }
    }

    private func previewEdition(_ edition: Magazine) {
        guard !closing, issue.date != edition.date else { return }
        previous?.removeFromSuperlayer()
        let area = CGRect(x: plan.indexWidth, y: 0, width: bounds.width-plan.indexWidth, height: bounds.height)
        let snapshot = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion ? nil : articles.bitmapImageRepForCachingDisplay(in: area)
        if let snapshot { articles.cacheDisplay(in: area, to: snapshot) }
        bookmarks[issue.date] = selectedRow
        issue = edition
        plan = OverviewLayout(issue: edition, size: bounds.size, resume: focus)
        arrange(row: bookmarks[edition.date] ?? plan.current)
        guard let snapshot, let target = articles.layer else { return }
        let old = CALayer()
        old.frame = area
        old.contents = snapshot.cgImage
        contents.layer?.addSublayer(old)
        previous = old
        articles.displayIfNeeded()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock {
            MainActor.assumeIsolated { old.removeFromSuperlayer() }
        }
        develop(old, appearing: false, duration: 0.18)
        develop(target, appearing: true, duration: 0.30, delay: 0.14)
        CATransaction.commit()
    }

    func choose(_ destination: OverviewLayout.Destination) {
        guard !closing else { return }
        switch destination {
        case .page(let n): onSelect?(issue, n)
        case .resume: onSelect?(issue, focus ?? 1)
        case .dropped: onDropped?()
        case .section(let name):
            guard let section = plan.sections.first(where: { $0.name == name }) else { return }
            select(section.rows.lowerBound, reveal: false)
            move(to: section.y - 26*plan.scale, animated: true)
        }
    }

    private func select(_ i: Int, reveal: Bool = true) {
        guard rows.indices.contains(i) else { return }
        if let selectedRow { rows[selectedRow].selected = false }
        selectedRow = i
        rows[i].selected = true
        if reveal { list.scrollToVisible(rows[i].frame) }
    }

    func handle(_ event: NSEvent) {
        guard !closing else { return }
        if let key = event.charactersIgnoringModifiers, key == "[" || key == "]" {
            index.advance(key == "[" ? 1 : -1)
            return
        }
        guard let i = selectedRow, rows[i].frame.intersects(scroll.documentVisibleRect) else {
            if [123, 124, 125, 126].contains(event.keyCode),
               let first = rows.firstIndex(where: { $0.frame.intersects(scroll.documentVisibleRect) }) { select(first) }
            return
        }
        switch event.keyCode {
        case 36, 76: choose(plan.items[i].destination)
        case 125: select(min(rows.count-1, i+plan.columns))
        case 126: select(max(0, i-plan.columns))
        case 124: select(i+1)
        case 123: select(i-1)
        default: break
        }
    }

    static func prepareInk() {
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion, ink == nil else { return }
        Task {
            if let masks = await InkRenderer.contentsMasks(), !masks.isEmpty { ink = masks }
        }
    }

    private func develop(_ target: CALayer, appearing: Bool, duration: Double, delay: Double = 0) {
        let mask = CALayer()
        mask.frame = target.bounds
        mask.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        let animation: CAAnimation
        if let ink = Self.ink {
            let frames = CAKeyframeAnimation(keyPath: "contents")
            let current = target.mask?.presentation()?.contents as AnyObject?
            let start = ink.firstIndex { $0 === current } ?? (appearing ? 0 : ink.count-1)
            frames.values = appearing ? Array(ink[start...]) : Array(ink[...start].reversed())
            frames.calculationMode = .discrete
            mask.contents = appearing ? ink.last : ink.first
            animation = frames
        } else {
            let fade = CABasicAnimation(keyPath: "opacity")
            fade.fromValue = appearing ? 0 : 1
            fade.toValue = appearing ? 1 : 0
            mask.backgroundColor = NSColor.black.cgColor
            mask.opacity = appearing ? 1 : 0
            animation = fade
        }
        animation.duration = duration
        animation.beginTime = target.convertTime(CACurrentMediaTime(), from: nil) + delay
        animation.fillMode = .backwards
        CATransaction.begin()
        target.mask = mask
        CATransaction.setCompletionBlock {
            MainActor.assumeIsolated {
                if appearing, target.mask === mask { target.mask = nil }
            }
        }
        mask.add(animation, forKey: "develop")
        CATransaction.commit()
    }

    func show(over scene: CGImage?) {
        transition(scene) {}
    }

    func dismiss(to scene: CGImage?, completion: @escaping @MainActor () -> Void) {
        closing = true
        transition(scene, completion: completion)
    }

    private func transition(_ scene: CGImage?, completion: @escaping @MainActor () -> Void) {
        guard let scene, let parent = superview, let layer, let printLayer = contents.layer,
              !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            completion()
            return
        }
        displayIfNeeded()
        let spread = book ?? CALayer()
        spread.frame = convert(parent.bounds, from: parent)
        spread.contents = scene
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if book == nil { layer.addSublayer(spread) }
        book = spread
        let dismissing = closing
        CATransaction.setCompletionBlock { [weak self] in
            MainActor.assumeIsolated {
                if self?.book === spread, self?.closing == dismissing {
                    completion()
                    spread.removeFromSuperlayer()
                    self?.book = nil
                }
            }
        }
        develop(closing ? printLayer : spread, appearing: false, duration: 0.22)
        develop(closing ? spread : printLayer, appearing: true, duration: 0.36, delay: 0.18)
        CATransaction.commit()
    }

    override func mouseDown(with event: NSEvent) {}
}
