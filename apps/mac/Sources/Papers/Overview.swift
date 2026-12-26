import AppKit

private actor OverviewImages {
    static let shared = OverviewImages()
    private let cache = NSCache<NSString, CGImage>()

    init() { cache.totalCostLimit = 12 * 1024 * 1024 }

    @concurrent private static func decode(_ name: String, limit: Int) async -> CGImage? {
        guard !Task.isCancelled else { return nil }
        return try? image(name, limit: limit)
    }

    func picture(_ name: String, limit: Int) async -> CGImage? {
        let key = "\(limit)-\(name)" as NSString
        if let hit = cache.object(forKey: key) { return hit }
        guard let picture = await Self.decode(name, limit: limit), !Task.isCancelled else { return nil }
        cache.setObject(picture, forKey: key, cost: picture.bytesPerRow * picture.height)
        return picture
    }

    func pictures(_ requests: [OverviewLayout.Thumbnail]) async -> [Int: CGImage] {
        await withTaskGroup(of: (Int, CGImage?).self) { group in
            var result = [Int: CGImage]()
            var queue = requests.makeIterator()
            func enqueue() {
                guard !Task.isCancelled, let request = queue.next() else { return }
                group.addTask { (request.row, await self.picture(request.file, limit: request.limit)) }
            }
            for _ in 0..<3 { enqueue() }
            for await (row, picture) in group {
                result[row] = picture
                enqueue()
            }
            return result
        }
    }
}

private final class OverviewContents: NSView {
    override var isFlipped: Bool { true }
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
    private(set) var loadedLimit = 0
    var picture: CGImage? {
        didSet {
            loadedLimit = picture == nil ? 0 : item.imageLimit
            needsDisplay = true
        }
    }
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
        if item.marker || item.destination == .editions { toolTip = item.label }
    }

    required init?(coder: NSCoder) { nil }

    func update(_ item: OverviewLayout.Item) {
        self.item = item
        frame = item.frame
        setAccessibilityLabel(item.label)
        toolTip = item.marker || item.destination == .editions ? item.label : nil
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
    private let original: Magazine
    private let editions: [Magazine]
    private let positions: [String: Int]
    private var index: IssueIndex?
    private var savedOffset: CGFloat = 0
    private var previewOffsets = [String: CGFloat]()
    private var previousLayout: (date: String, layout: OverviewLayout)?
    private var pending: (issue: Magazine, work: Task<Void, Never>)?
    private(set) var issue: Magazine
    private var focus: Int? { positions[issue.date] }
    var indexOpen: Bool { index != nil }
    var originalDate: String { original.date }
    var originalOffset: CGFloat { indexOpen ? savedOffset : offset }
    private var plan: OverviewLayout
    private let contentsPane = OverviewContents()
    private let scroll = NSScrollView()
    private let document = OverviewDocument()
    private var header = [OverviewButton]()
    private var rows = [OverviewButton]()
    private var preview: OverviewPeek?
    private var peekWork: Task<Void, Never>?
    private var load: Task<Void, Never>?
    private var nearby = [OverviewLayout.Thumbnail]()
    private var keyboard: OverviewButton? {
        didSet { document.focus = keyboard?.frame.insetBy(dx: -4, dy: -4) }
    }
    private(set) var closing = false
    var onSelect: ((Magazine, Int) -> Void)?
    var onDropped: (() -> Void)?
    var onIndexChange: (() -> Void)?
    var offset: CGFloat { scroll.contentView.bounds.minY }
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(issue: Magazine, focus: Int, geometry: SpreadGeometry, offset: CGFloat,
         editions: [Magazine] = [], positions: [String: Int] = [:]) {
        self.issue = issue
        original = issue
        self.editions = editions.isEmpty ? [issue] : editions
        self.positions = positions.merging([issue.date: focus]) { _, new in new }
        let rect = OverviewLayout.frame(for: geometry)
        plan = OverviewLayout(issue: issue, size: rect.size, resume: focus)
        super.init(frame: rect)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
        setAccessibilityRole(.group)
        setAccessibilityLabel("版面总览")
        contentsPane.wantsLayer = true
        addSubview(contentsPane)
        scroll.drawsBackground = false
        scroll.automaticallyAdjustsContentInsets = false
        scroll.scrollerStyle = .overlay
        scroll.scrollerKnobStyle = .dark
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.horizontalScrollElasticity = .none
        scroll.documentView = document
        contentsPane.addSubview(scroll)
        installButtons()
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

    private func installButtons(pictures: [Int: CGImage] = [:]) {
        header = plan.header.map { OverviewButton($0, in: self) }
        rows = plan.items.map { OverviewButton($0, in: self) }
        for (i, picture) in pictures { rows[i].picture = picture }
        for button in header { contentsPane.addSubview(button) }
        for button in rows { document.addSubview(button) }
    }

    private func toggleIndex() {
        if indexOpen {
            showContents(original, at: savedOffset, indexOpen: false)
        } else {
            savedOffset = offset
            let rail = IssueIndex(editions: editions, reading: original.date, positions: positions)
            rail.onSelect = { [weak self] issue in self?.previewEdition(issue) }
            rail.onCollapse = { [weak self] in self?.toggleIndex() }
            index = rail
            addSubview(rail)
            showContents(original, at: nil, indexOpen: true)
            if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                let motion = CABasicAnimation(keyPath: "transform.translation.x")
                motion.fromValue = -24
                motion.toValue = 0
                motion.duration = 0.18
                motion.timingFunction = CAMediaTimingFunction(name: .easeOut)
                rail.layer?.add(motion, forKey: "index")
            }
        }
    }

    private func previewEdition(_ edition: Magazine) {
        guard !closing, indexOpen else { return }
        showContents(edition, at: previewOffsets[edition.date], indexOpen: true)
    }

    private func showContents(_ edition: Magazine, at y: CGFloat?, indexOpen: Bool) {
        pending?.work.cancel()
        pending = nil
        let changed = issue.date != edition.date
        guard changed || (plan.indexWidth > 0) != indexOpen else { return }
        keyboard = nil
        hidePeek()
        let resume = positions[edition.date]
        if !changed {
            let next = OverviewLayout(issue: edition, size: bounds.size, indexOpen: indexOpen, resume: resume)
            apply(edition, layout: next, offset: next.initialOffset(y), pictures: [:])
            return
        }
        let cached = indexOpen && previousLayout?.date == edition.date ? previousLayout?.layout : nil
        let work = Task { [weak self] in
            guard !Task.isCancelled, let size = self?.bounds.size else { return }
            let next: OverviewLayout
            if let cached, cached.size == size { next = cached }
            else { next = OverviewLayout(issue: edition, size: size, indexOpen: indexOpen, resume: resume) }
            let top = next.initialOffset(y)
            let pictures = await OverviewImages.shared.pictures(next.thumbnails(at: top))
            guard !Task.isCancelled, let self, !closing else { return }
            pending = nil
            if size != bounds.size {
                showContents(edition, at: y, indexOpen: indexOpen)
                return
            }
            apply(edition, layout: next, offset: top, pictures: pictures)
        }
        pending = (edition, work)
    }

    private func apply(_ edition: Magazine, layout: OverviewLayout, offset y: CGFloat, pictures: [Int: CGImage]) {
        let changed = issue.date != edition.date
        let toggled = plan.indexWidth != layout.indexWidth
        if layout.indexWidth == 0 {
            index?.removeFromSuperview()
            index = nil
            previewOffsets.removeAll()
            previousLayout = nil
        } else if changed {
            previewOffsets[issue.date] = offset
            previousLayout = (issue.date, plan)
        }
        issue = edition
        plan = layout
        if changed {
            load?.cancel()
            nearby.removeAll()
            for button in header + rows { button.removeFromSuperview() }
            installButtons(pictures: pictures)
        } else {
            updateButtons()
        }
        arrange(offset: y, redrawPaper: toggled)
        currentItem()?.current = true
        if toggled {
            contentsPane.layer?.removeAnimation(forKey: "transition")
            onIndexChange?()
        } else if changed {
            IssueTransition.blend(contentsPane.layer)
        }
    }

    private func updateButtons() {
        for (button, item) in zip(rows, plan.items) { button.update(item) }
        for (button, item) in zip(header, plan.header) { button.update(item) }
    }

    private func prepareImages() {
        let wanted = plan.thumbnails(at: offset, padding: 180 * plan.scale)
        guard wanted != nearby else { return }
        load?.cancel()
        let retained = IndexSet(wanted.map(\.row))
        for old in nearby where !retained.contains(old.row) { rows[old.row].picture = nil }
        nearby = wanted
        load = Task { [weak self] in
            for request in wanted {
                guard !Task.isCancelled else { return }
                guard let button = self?.rows[request.row], button.loadedLimit < request.limit else { continue }
                if let picture = await OverviewImages.shared.picture(request.file, limit: request.limit),
                   !Task.isCancelled { button.picture = picture }
            }
        }
    }

    private func currentItem() -> OverviewButton? {
        plan.current.map { rows[$0] }
    }

    func fit(_ geometry: SpreadGeometry) {
        let rect = OverviewLayout.frame(for: geometry)
        guard !closing, frame != rect else { return }
        contentsPane.layer?.removeAnimation(forKey: "transition")
        let y = offset
        let anchor = rows.first { $0.frame.maxY > y }
        let selection = keyboard
        let delta = (anchor?.frame.minY ?? 0) - y
        frame = rect
        if plan.size != rect.size {
            plan = OverviewLayout(issue: issue, size: rect.size, indexOpen: indexOpen, resume: focus)
            updateButtons()
        }
        arrange(offset: (anchor?.frame.minY ?? 0) - delta)
        if let selection {
            reveal(selection, animated: false)
            keyboard = selection
        }
    }

    private func arrange(offset: CGFloat, redrawPaper: Bool = true) {
        hidePeek()
        if redrawPaper {
            Stationery.shadow(self, radius: 14, offset: 8, inset: 4)
            let pane = CGRect(x: plan.indexWidth, y: 0, width: plan.contentWidth, height: bounds.height)
            contentsPane.frame = pane
            contentsPane.bounds = pane
            needsDisplay = true
        }
        index?.fit(width: plan.indexWidth, height: bounds.height, top: plan.headerHeight)
        scroll.frame = plan.scrollFrame
        document.frame = CGRect(origin: .zero, size: CGSize(width: scroll.contentSize.width, height: plan.height))
        scrollTo(offset, animated: false)
        scrolled()
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        plan.drawSheet(in: ctx)
    }

    func show() { slide(opening: true) }

    func dismiss(completion: @escaping () -> Void) {
        guard !closing else { return }
        closing = true
        pending?.work.cancel()
        pending = nil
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
        if let pending {
            if destination == .resume { onSelect?(pending.issue, positions[pending.issue.date] ?? 1) }
            return
        }
        switch destination {
        case .page(let n): onSelect?(issue, n)
        case .editions: toggleIndex()
        case .resume: onSelect?(issue, focus ?? 1)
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
        let y = plan.scrollOffset(position)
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
        let y = plan.scrollOffset(offset, revealing: button.frame)
        if y != offset { scrollTo(y, animated: animated) }
    }

    func handle(_ event: NSEvent) {
        guard !closing else { return }
        if event.modifierFlags.intersection([.command, .option, .control]).isEmpty,
           let key = event.charactersIgnoringModifiers, key == "[" || key == "]" {
            if index == nil { toggleIndex() }
            index?.advance(key == "[" ? 1 : -1)
            return
        }
        if let index {
            if keyboard == nil {
                switch event.keyCode {
                case 125, 126: index.advance(event.keyCode == 125 ? 1 : -1); return
                case 36, 76: choose(.resume); return
                case 123: toggleIndex(); return
                case 124, 48:
                    guard pending == nil else { return }
                    if let first = rows.first(where: { $0.item.destination != nil && scroll.documentVisibleRect.intersects($0.frame) }) {
                        reveal(first, animated: true)
                        keyboard = first
                    }
                    return
                default: break
                }
            } else if event.keyCode == 123, let selected = keyboard,
                      selected.frame.minX == plan.margin {
                keyboard = nil
                return
            }
        }
        guard pending == nil else { return }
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
        guard !closing, pending == nil else { return }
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
