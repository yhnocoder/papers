import AppKit

final class Reader: NSView, NSWindowDelegate {
    let issue: Magazine
    let meter = FrameMeter()
    private let studio = Studio()
    private lazy var turns = TurnPlayer(reader: self)
    private var work: Task<Void, Never>?
    private var requested: Frame?
    private var displayed: Frame?
    private var staged: (frame: Frame, image: CGImage)?
    private var page = 3
    private var scene: CGImage?
    private var enlarged: CGImage?

    override var isFlipped: Bool { true }
    override var isOpaque: Bool { true }
    override var acceptsFirstResponder: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(_ issue: Magazine) {
        self.issue = issue
        super.init(frame: .zero)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
        addSubview(meter)
        setAccessibilityRole(.group)
        setAccessibilityLabel("Papers · \(issue.date)")
    }

    required init?(coder: NSCoder) { nil }

    override func viewDidMoveToWindow() {
        refresh()
        if window != nil && scene == nil { turns.warm(page) }
    }
    override func viewDidChangeBackingProperties() { refresh() }
    override func layout() {
        super.layout()
        positionMeter()
        refresh()
    }

    func windowDidEnterFullScreen(_ notification: Notification) { refresh() }
    func windowDidExitFullScreen(_ notification: Notification) { refresh() }
    func windowDidChangeScreen(_ notification: Notification) {
        readerWindow?.fitDisplay()
        refresh()
    }

    private var readerWindow: ReaderWindow? { window as? ReaderWindow }

    private var presentation: Presentation {
        guard let window else { return .window(buttonBottom: 0) }
        if readerWindow?.isImmersive == true {
            return .immersive(safeTop: window.screen?.safeAreaInsets.top ?? 0)
        }
        if window.styleMask.contains(.fullScreen) { return .fullScreen }
        let buttons: [NSWindow.ButtonType] = [.closeButton, .miniaturizeButton, .zoomButton]
        let bottom = buttons.compactMap { window.standardWindowButton($0) }
            .filter { !$0.isHiddenOrHasHiddenAncestor }
            .map { convert($0.bounds, from: $0).maxY }
            .max() ?? 0
        return .window(buttonBottom: bottom)
    }

    var geometry: SpreadGeometry {
        SpreadGeometry(bounds.size, presentation: presentation)
    }

    private func refresh(preparing: Bool = false) {
        guard let window, !bounds.isEmpty else { return }
        turns.resized()
        if !preparing && turns.active && !turns.inspecting && !turns.settling { return }
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: page, presentation: presentation)
        if !preparing, let staged, staged.frame == frame {
            present(staged.image, frame: frame)
            return
        }
        guard frame != requested else { return }
        staged = nil
        work?.cancel()
        requested = frame
        let resizing = inLiveResize
        work = Task { [weak self, studio, issue] in
            do {
                if preparing { try await Task.sleep(for: .milliseconds(125)) }
                else if resizing { try await Task.sleep(for: .milliseconds(85)) }
                let result = try await studio.render(frame, issue: issue)
                guard let self, !Task.isCancelled else { return }
                if preparing && turns.active && !turns.settling && !turns.inspecting {
                    staged = (frame, result)
                } else {
                    present(result, frame: frame)
                }
            } catch is CancellationError {
            } catch {
                if !Task.isCancelled { NSApp.presentError(error) }
            }
        }
        if !preparing { needsDisplay = true }
    }

    private func present(_ image: CGImage, frame: Frame) {
        staged = nil
        scene = image
        displayed = frame
        if turns.settling { turns.stop() }
        if !inLiveResize { turns.warm(page) }
        needsDisplay = true
        window?.invalidateCursorRects(for: self)
    }

    private var nav: Navigation {
        Navigation(issue: issue, page: displayed?.page ?? page, size: bounds.size)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.setFillColor(CGColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1))
        ctx.fill(bounds)
        guard let scene, let displayed else { return }
        let old = displayed.geometry
        let new = geometry
        let scale = new.zoom / old.zoom
        let frame = CGRect(x: new.origin.x - old.origin.x * scale, y: new.origin.y - old.origin.y * scale,
                           width: old.size.width * scale, height: old.size.height * scale)
        ctx.paint(scene, at: frame)
        _ = nav.controls(in: ctx)
        if let enlarged {
            ctx.setFillColor(CGColor(gray: 0.05, alpha: 0.62))
            ctx.fill(bounds)
            let w = CGFloat(enlarged.width)
            let h = CGFloat(enlarged.height)
            var area = bounds
            if case .immersive(let top) = presentation {
                area = bounds.divided(atDistance: top, from: .minYEdge).remainder
            }
            let fit = min((area.width - 152) / w, (area.height - 140) / h, 1.5)
            let imageFrame = CGRect(x: area.midX - w*fit/2, y: area.midY - h*fit/2,
                                    width: w*fit, height: h*fit)
            ctx.setFillColor(CGColor(srgbRed: 0.97, green: 0.96, blue: 0.93, alpha: 1))
            ctx.addPath(CGPath(roundedRect: imageFrame.insetBy(dx: -25, dy: -25), cornerWidth: 6, cornerHeight: 6, transform: nil))
            ctx.fillPath()
            ctx.setBlendMode(.multiply)
            ctx.paint(enlarged, at: imageFrame)
        }
    }

    private func positionMeter() {
        var top: CGFloat = 12
        if case .immersive(let inset) = presentation { top += inset }
        meter.setFrameOrigin(CGPoint(x: bounds.width - meter.frame.width - 12, y: top))
    }

    @objc func toggleMeter(_ sender: NSMenuItem) {
        positionMeter()
        meter.isHidden.toggle()
        sender.state = meter.isHidden ? .off : .on
    }

    @objc func toggleTurnPanel(_ sender: Any?) {
        if turns.panel == nil { turns.panel = TurnPanel(player: turns) }
        if let panel = turns.panel, panel.isVisible { panel.close() }
        else { turns.panel?.open(at: page) }
    }

    private func go(_ target: Int) {
        let next = issue.spread(target)
        guard next != page else { return }
        let from = page
        enlarged = nil
        page = next
        if scene != nil && !inLiveResize {
            work?.cancel()
            requested = displayed
            staged = nil
            if turns.turn(from: from, to: page) {
                refresh(preparing: true)
                return
            }
        }
        land(page)
    }

    func land(_ target: Int) {
        page = target
        if displayed?.page == target { turns.stop() }
        refresh()
        needsDisplay = true
    }

    private func showMenu(dropped: Bool) {
        let menu = NSMenu()
        if dropped {
            for (i, paper) in issue.dropped.enumerated() {
                let item = menu.addItem(withTitle: paper.title, action: #selector(openPaper(_:)), keyEquivalent: "")
                item.target = self
                item.tag = i
            }
        } else {
            for number in stride(from: 1, through: issue.pages, by: 2) {
                let article = issue.articles.first { issue.spread($0.page) == number }
                let section = issue.sections.first { issue.spread($0.value) == number }?.key
                let label = section ?? article?.title ?? ""
                let item = menu.addItem(withTitle: "\(number)–\(number + 1)    \(label.prefix(32))",
                                        action: #selector(selectPage(_:)), keyEquivalent: "")
                item.tag = number
                item.target = self
                item.state = page == number ? .on : .off
            }
        }
        menu.popUp(positioning: nil, at: CGPoint(x: bounds.midX - 170, y: bounds.height - 28), in: self)
    }

    @objc private func selectPage(_ sender: NSMenuItem) { go(sender.tag) }
    @objc private func openPaper(_ sender: NSMenuItem) {
        if let url = URL(string: "https://arxiv.org/abs/\(issue.dropped[sender.tag].id)") { NSWorkspace.shared.open(url) }
    }

    override func keyDown(with event: NSEvent) {
        if enlarged != nil { closeImage(); return }
        switch event.keyCode {
        case 53: cancelOperation(nil)
        case 123, 116: go(page - 2)
        case 124, 121, 49: go(page + 2)
        case 115: go(1)
        case 119: go(issue.pages)
        default:
            if event.charactersIgnoringModifiers?.lowercased() == "g" { showMenu(dropped: false) }
            else if event.charactersIgnoringModifiers?.lowercased() == "f",
                    event.modifierFlags.intersection([.command, .option, .control]).isEmpty {
                if !event.isARepeat { window?.toggleFullScreen(nil) }
            }
            else { super.keyDown(with: event) }
        }
    }

    override func cancelOperation(_ sender: Any?) {
        if enlarged != nil { closeImage() }
        else if turns.inspecting { turns.panel?.close() }
        else if presentation.isFullScreen { window?.toggleFullScreen(sender) }
        else { super.cancelOperation(sender) }
    }

    private func closeImage() {
        enlarged = nil
        needsDisplay = true
        window?.invalidateCursorRects(for: self)
    }

    override func resetCursorRects() {
        if enlarged != nil { addCursorRect(bounds, cursor: .pointingHand); return }
        let geo = geometry
        for (frame, _) in nav.controls() { addCursorRect(frame, cursor: .pointingHand) }
        for offset in 0...1 {
            let n = (displayed?.page ?? page) + offset
            let boxes = (issue.links[n] ?? []).map(\.frame) + (issue.plates[n] ?? []).map(\.frame)
            for b in boxes {
                addCursorRect(CGRect(x: geo.origin.x + (CGFloat(offset * 728) + b.minX) * geo.zoom,
                    y: geo.origin.y + b.minY * geo.zoom, width: b.width * geo.zoom, height: b.height * geo.zoom),
                    cursor: .pointingHand)
            }
        }
    }

    override func mouseDown(with event: NSEvent) {
        if enlarged != nil { closeImage(); return }
        let p = convert(event.locationInWindow, from: nil)
        for (box, action) in nav.controls() where box.contains(p) {
            switch action {
            case .contents: showMenu(dropped: false)
            case .fullscreen: window?.toggleFullScreen(nil)
            case .dropped: showMenu(dropped: true)
            case .page(let n): go(n)
            }
            return
        }
        let pos = geometry.position(p)
        if turns.active {
            if pos.y >= 0 && pos.y < 920 && abs(pos.x - 728) >= 690 { go(page + (pos.x >= 728 ? 2 : -2)) }
            return
        }
        if pos.y < 0 || pos.y >= 920 { dragWindow(event); return }
        let side = pos.x >= 728 ? 1 : 0
        let n = (displayed?.page ?? page) + side
        let point = CGPoint(x: pos.x - CGFloat(728 * side), y: pos.y)
        if let link = issue.links[n]?.first(where: { $0.frame.contains(point) }) { go(link.target); return }
        if let plate = issue.plates[n]?.first(where: { $0.frame.contains(point) }) {
            enlarged = try? image("Pages/\(plate.file)")
            needsDisplay = true
            window?.invalidateCursorRects(for: self)
        } else if abs(pos.x - 728) >= 690 {
            go(page + (side == 0 ? -2 : 2))
        } else { dragWindow(event) }
    }

    private func dragWindow(_ event: NSEvent) {
        if !presentation.isFullScreen { window?.performDrag(with: event) }
    }
}
