import AppKit

private actor OverviewImages {
    static let shared = OverviewImages()
    private let cache = NSCache<NSString, CGImage>()

    init() { cache.totalCostLimit = 12 * 1024 * 1024 }

    func picture(_ name: String, limit: Int) -> CGImage? {
        let key = "\(limit)-\(name)" as NSString
        if let hit = cache.object(forKey: key) { return hit }
        guard !Task.isCancelled, let picture = try? image("Pages/\(name)", limit: limit) else { return nil }
        cache.setObject(picture, forKey: key, cost: picture.bytesPerRow * picture.height)
        return picture
    }
}

private final class OverviewDocument: NSView {
    override var isFlipped: Bool { true }
    var focus: NSRect? {
        didSet {
            if let oldValue { setNeedsDisplay(oldValue.insetBy(dx: -1, dy: -1)) }
            if let focus { setNeedsDisplay(focus.insetBy(dx: -1, dy: -1)) }
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let focus else { return }
        NSColor.paperAccent.setStroke()
        NSBezierPath(roundedRect: focus, xRadius: 4, yRadius: 4).stroke()
    }
}

private final class OverviewButton: NSButton {
    private(set) var item: OverviewLayout.Item
    private var area: NSTrackingArea?
    private var hover = false
    private var overPlate = false
    weak var overview: Overview?
    var picture: CGImage? { didSet { needsDisplay = true } }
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
        if item.destination == nil {
            setAccessibilityRole(.staticText)
        }
        setAccessibilityLabel(item.label)
        if item.marker { toolTip = item.label }
    }

    required init?(coder: NSCoder) { nil }

    func update(_ item: OverviewLayout.Item) {
        self.item = item
        frame = item.frame
        needsDisplay = true
    }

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
        hover = true
        needsDisplay = true
        mouseMoved(with: event)
    }

    override func mouseMoved(with event: NSEvent) {
        guard item.rule > 0, let bed = item.bed, let name = item.figure else { return }
        let inside = bed.contains(convert(event.locationInWindow, from: nil))
        guard inside != overPlate else { return }
        overPlate = inside
        if inside, let overview { overview.peek(name, beside: convert(bed, to: overview)) }
        else { overview?.hidePeek() }
    }

    override func mouseExited(with event: NSEvent) {
        hover = false
        needsDisplay = true
        if overPlate {
            overPlate = false
            overview?.hidePeek()
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        if let bed = item.bed {
            ctx.saveGState()
            ctx.addPath(CGPath(roundedRect: bed, cornerWidth: 5, cornerHeight: 5, transform: nil))
            ctx.clip()
            Stationery.fill(bed, in: ctx)
            ctx.restoreGState()
        }
        item.draw(in: ctx, image: picture, current: current, hover: hover || isHighlighted)
    }
}

private final class OverviewPeek: NSView {
    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    let picture: CGImage
    let padding: CGFloat

    init(_ picture: CGImage, beside bed: CGRect, in sheet: OverviewLayout) {
        self.picture = picture
        let k = min(sheet.scale, sheet.size.width / 1494)
        padding = 14 * k
        let left = bed.minX - 28*k
        let right = sheet.size.width - bed.maxX - 28*k
        let width = CGFloat(picture.width), height = CGFloat(picture.height)
        let factor = min(680*k/width, 520*k/height, (max(left, right) - 48*k)/width,
                         (sheet.size.height - 76*k)/height)
        let w = width * factor + 48*k, h = height * factor + 48*k
        let x = right >= w ? bed.maxX + 12*k : bed.minX - 12*k - w
        let y = max(14*k, min(sheet.size.height - h - 14*k, bed.midY - h/2))
        super.init(frame: CGRect(x: x, y: y, width: w, height: h).integral)
        wantsLayer = true
        Stationery.shadow(self, radius: 18*k, offset: 14*k, inset: 1)
        setAccessibilityElement(false)
    }

    required init?(coder: NSCoder) { nil }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.addPath(CGPath(roundedRect: bounds, cornerWidth: 5, cornerHeight: 5, transform: nil))
        ctx.clip()
        Stationery.fill(bounds, in: ctx)
        let bed = bounds.insetBy(dx: padding, dy: padding)
        ctx.setFillColor(NSColor.plateTone.cgColor)
        ctx.addPath(CGPath(roundedRect: bed, cornerWidth: 6, cornerHeight: 6, transform: nil))
        ctx.fillPath()
        ctx.drawPlate(picture, in: bed.insetBy(dx: padding * 10/14, dy: padding * 10/14))
    }
}

final class Overview: NSView {
    private let issue: Magazine
    private let focus: Int
    private var plan: OverviewLayout
    private let scroll = NSScrollView()
    private let document = OverviewDocument()
    private var header = [OverviewButton]()
    private var rows = [OverviewButton]()
    private var preview: OverviewPeek?
    private var peekWork: Task<Void, Never>?
    private var load: Task<Void, Never>?
    private var nearby = IndexSet()
    private var keyboard: OverviewButton? {
        didSet { document.focus = keyboard?.frame.insetBy(dx: -4, dy: -4) }
    }
    private(set) var closing = false
    var onSelect: ((Int) -> Void)?
    var onDropped: (() -> Void)?
    var offset: CGFloat { scroll.contentView.bounds.minY }
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(issue: Magazine, focus: Int, geometry: SpreadGeometry, offset: CGFloat) {
        self.issue = issue
        self.focus = focus
        let rect = OverviewLayout.frame(for: geometry)
        plan = OverviewLayout(issue: issue, size: rect.size)
        super.init(frame: rect)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
        setAccessibilityRole(.group)
        setAccessibilityLabel("版面总览")
        scroll.drawsBackground = false
        scroll.automaticallyAdjustsContentInsets = false
        scroll.scrollerStyle = .overlay
        scroll.scrollerKnobStyle = .dark
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.horizontalScrollElasticity = .none
        scroll.documentView = document
        addSubview(scroll)
        header = plan.header.map { OverviewButton($0, in: self) }
        rows = plan.items.map { OverviewButton($0, in: self) }
        for button in header { addSubview(button) }
        for button in rows { document.addSubview(button) }
        scroll.contentView.postsBoundsChangedNotifications = true
        NotificationCenter.default.addObserver(self, selector: #selector(scrolled),
                                               name: NSView.boundsDidChangeNotification, object: scroll.contentView)
        arrange(offset: offset)
        if let current = currentItem() {
            current.current = true
            reveal(current, animated: false)
        }
    }

    required init?(coder: NSCoder) { nil }

    private func prepareImages() {
        let viewport = scroll.documentVisibleRect.insetBy(dx: 0, dy: -180 * plan.scale)
        let wanted = IndexSet(rows.indices.filter { rows[$0].item.figure != nil && rows[$0].frame.intersects(viewport) })
        guard wanted != nearby else { return }
        load?.cancel()
        for i in nearby.subtracting(wanted) { rows[i].picture = nil }
        nearby = wanted
        load = Task { [weak self] in
            for i in wanted {
                guard !Task.isCancelled else { return }
                guard let button = self?.rows[i], button.picture == nil, let file = button.item.figure else { continue }
                let picture = await OverviewImages.shared.picture(file, limit: button.item.rule == 0 ? 1440 : 320)
                if !Task.isCancelled { button.picture = picture }
            }
        }
    }

    private func currentItem() -> OverviewButton? {
        let start = issue.sections.filter { $0.value <= focus }.map(\.value).max() ?? 1
        if let last = issue.relatedLast, focus > last { return nil }
        return rows.last {
            if case .page(let page) = $0.item.destination { return page >= start && page <= focus }
            return false
        }
    }

    func fit(_ geometry: SpreadGeometry) {
        let rect = OverviewLayout.frame(for: geometry)
        guard !closing, frame != rect else { return }
        let y = offset
        let anchor = rows.first { $0.frame.maxY > y }
        let selection = keyboard
        let delta = (anchor?.frame.minY ?? 0) - y
        frame = rect
        if plan.size != rect.size {
            plan = OverviewLayout(issue: issue, size: rect.size)
            for (button, item) in zip(rows, plan.items) { button.update(item) }
            for (button, item) in zip(header, plan.header) { button.update(item) }
        }
        arrange(offset: (anchor?.frame.minY ?? 0) - delta)
        if let selection {
            reveal(selection, animated: false)
            keyboard = selection
        }
    }

    private func arrange(offset: CGFloat) {
        hidePeek()
        Stationery.shadow(self, radius: 14, offset: 8, inset: 4)
        scroll.frame = plan.scrollFrame
        document.frame = CGRect(origin: .zero, size: CGSize(width: scroll.contentSize.width, height: plan.height))
        scrollTo(offset, animated: false)
        scrolled()
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        plan.drawSheet(in: ctx)
    }

    func show() { slide(opening: true) }

    func dismiss(completion: @escaping () -> Void) {
        guard !closing else { return }
        closing = true
        load?.cancel()
        hidePeek()
        slide(opening: false, completion: completion)
    }

    private func slide(opening: Bool, completion: (() -> Void)? = nil) {
        guard let layer, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            completion?()
            return
        }
        let rest = layer.position.y
        let below = rest + (superview?.bounds.height ?? bounds.height)
        let animation = CABasicAnimation(keyPath: "position.y")
        animation.fromValue = opening ? below : layer.presentation()?.position.y ?? rest
        animation.toValue = opening ? rest : below
        animation.duration = opening ? 0.28 : 0.24
        animation.timingFunction = opening ? CAMediaTimingFunction(controlPoints: 0.2, 0.7, 0.2, 1) :
                                             CAMediaTimingFunction(controlPoints: 0.5, 0, 0.8, 0.4)
        CATransaction.begin()
        if let completion {
            animation.fillMode = .forwards
            animation.isRemovedOnCompletion = false
            CATransaction.setCompletionBlock(completion)
        }
        layer.add(animation, forKey: "slide")
        CATransaction.commit()
    }

    @objc private func scrolled() {
        guard !closing else { return }
        prepareImages()
        hidePeek()
        scroll.contentView.layer?.removeAnimation(forKey: "section")
        if let keyboard, !scroll.documentVisibleRect.intersects(keyboard.frame) { self.keyboard = nil }
        let end = offset > 1 && offset + scroll.contentSize.height >= plan.height - 2
        let name = end ? plan.sections.last?.name : plan.sections.last { $0.y <= offset + 140 * plan.scale }?.name
        mark(name)
    }

    private func mark(_ name: String?) {
        for button in header {
            if case .section(let part) = button.item.destination { button.current = name == part }
        }
    }

    func choose(_ destination: OverviewLayout.Destination) {
        guard !closing else { return }
        hidePeek()
        switch destination {
        case .page(let n): onSelect?(n)
        case .dropped: onDropped?()
        case .section(let name):
            keyboard = nil
            if let section = plan.sections.first(where: { $0.name == name }) {
                scrollTo(section.y)
                mark(name)
            }
        }
    }

    private func scrollTo(_ position: CGFloat, animated: Bool = true) {
        let clip = scroll.contentView
        let y = max(0, min(position, plan.height - scroll.contentSize.height))
        let from = clip.layer?.presentation()?.bounds.minY ?? offset
        clip.layer?.removeAnimation(forKey: "section")
        clip.scroll(to: CGPoint(x: 0, y: y))
        scroll.reflectScrolledClipView(clip)
        guard animated, abs(from - offset) > 1, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let animation = CABasicAnimation(keyPath: "bounds.origin.y")
        animation.fromValue = from
        animation.toValue = offset
        animation.duration = 0.24
        animation.timingFunction = CAMediaTimingFunction(name: .easeOut)
        clip.layer?.add(animation, forKey: "section")
    }

    private func reveal(_ button: OverviewButton, animated: Bool) {
        let frame = button.frame
        let height = scroll.contentSize.height
        if frame.minY < offset || frame.maxY > offset + height {
            scrollTo(frame.minY - max(12, (height - frame.height) / 2), animated: animated)
        }
    }

    func handle(_ event: NSEvent) {
        guard !closing else { return }
        let buttons = rows.filter { $0.item.destination != nil }
        guard !buttons.isEmpty else { return }
        let base = (keyboard ?? currentItem()).flatMap { scroll.documentVisibleRect.intersects($0.frame) ? $0 : nil }
        let i = base.flatMap { buttons.firstIndex(of: $0) }
        let next: OverviewButton
        switch event.keyCode {
        case 36, 76:
            if let destination = base?.item.destination { choose(destination) }
            return
        case 49, 121: scrollTo(offset + scroll.contentSize.height * 0.85); return
        case 116: scrollTo(offset - scroll.contentSize.height * 0.85); return
        case 115: scrollTo(0); return
        case 119: scrollTo(plan.height); return
        case 125, 126:
            let down = event.keyCode == 125
            if let base {
                let y = base.frame.minY
                let row = down ? buttons.first { $0.frame.minY > y } : buttons.last { $0.frame.minY < y }
                guard let row else { return }
                let candidates = buttons.filter { $0.frame.minY == row.frame.minY }
                next = candidates.min { abs($0.frame.midX - base.frame.midX) < abs($1.frame.midX - base.frame.midX) } ?? row
            } else {
                let visible = buttons.filter { scroll.documentVisibleRect.intersects($0.frame) }
                guard let first = down ? visible.first : visible.last else { return }
                next = first
            }
        case 123, 124, 48:
            let reverse = event.keyCode == 123 || (event.keyCode == 48 && event.modifierFlags.contains(.shift))
            let index = (i ?? (reverse ? 0 : -1)) + (reverse ? -1 : 1)
            next = buttons[(index + buttons.count) % buttons.count]
        default: return
        }
        hidePeek()
        reveal(next, animated: true)
        keyboard = next
    }

    func peek(_ name: String, beside bed: CGRect) {
        guard !closing else { return }
        peekWork?.cancel()
        peekWork = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(180))
            guard !Task.isCancelled, let picture = await OverviewImages.shared.picture(name, limit: 1440),
                  !Task.isCancelled, let self, !closing else { return }
            preview?.removeFromSuperview()
            let peek = OverviewPeek(picture, beside: bed, in: plan)
            addSubview(peek)
            preview = peek
            if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                let fade = CABasicAnimation(keyPath: "opacity")
                fade.fromValue = 0
                fade.toValue = 1
                fade.duration = 0.14
                peek.layer?.add(fade, forKey: "fade")
            }
        }
    }

    func hidePeek() {
        peekWork?.cancel()
        peekWork = nil
        preview?.removeFromSuperview()
        preview = nil
    }

    override func mouseDown(with event: NSEvent) {}
}
