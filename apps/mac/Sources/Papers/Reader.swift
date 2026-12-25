import AppKit

final class Reader: NSView, NSWindowDelegate, NSMenuItemValidation {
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
    private var enlarged: FigureViewer?
    private var loading: Task<Void, Never>?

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
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: page, presentation: presentation)
        enlarged?.fit(frame)
        turns.resized()
        if !preparing && turns.active && !turns.inspecting && !turns.settling { return }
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
    }

    private func openImage(_ plate: Magazine.Plate, side: Int) {
        loading?.cancel()
        loading = Task { [weak self] in
            defer { if !Task.isCancelled { self?.loading = nil } }
            do {
                let (original, paper) = try await Task.detached(priority: .userInitiated) {
                    (try image("Pages/\(plate.file)"), try image("paper.webp"))
                }.value
                guard !Task.isCancelled, let self, let window, !turns.active else { return }
                let viewer = FigureViewer(plate: plate, side: side, original: original, paper: paper)
                viewer.onDismiss = { [weak self] in self?.clearImage() }
                enlarged = viewer
                addSubview(viewer)
                viewer.fit(Frame(size: bounds.size, scale: window.backingScaleFactor, page: page, presentation: presentation))
                window.invalidateCursorRects(for: self)
            } catch {
                if !Task.isCancelled { NSApp.presentError(error) }
            }
        }
    }

    private func clearImage() {
        loading?.cancel()
        loading = nil
        enlarged?.removeFromSuperview()
        enlarged = nil
        window?.invalidateCursorRects(for: self)
    }

    @objc func copyFigure(_ sender: Any?) { enlarged?.copyOriginal(to: .general) }
    @objc func zoomIn(_ sender: Any?) { if let enlarged { enlarged.setZoom(enlarged.zoom * 1.5) } }
    @objc func zoomOut(_ sender: Any?) { if let enlarged { enlarged.setZoom(enlarged.zoom / 1.5) } }
    @objc func resetZoom(_ sender: Any?) { enlarged?.setZoom(1) }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(copyFigure(_:)): return enlarged != nil
        case #selector(zoomIn(_:)): return (enlarged?.zoom ?? 6) < 6
        case #selector(zoomOut(_:)), #selector(resetZoom(_:)): return (enlarged?.zoom ?? 1) > 1
        case #selector(toggleTurnPanel(_:)): return enlarged == nil
        default: return true
        }
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if enlarged != nil, event.modifierFlags.intersection([.command, .control, .option]) == .command,
           ["=", "+"].contains(event.charactersIgnoringModifiers) {
            zoomIn(nil)
            return true
        }
        return super.performKeyEquivalent(with: event)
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
        clearImage()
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
        if enlarged != nil || loading != nil { clearImage() }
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
        if enlarged != nil || loading != nil {
            if [53, 49, 36, 76].contains(event.keyCode), !event.isARepeat { cancelOperation(nil) }
            return
        }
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
        if let enlarged { enlarged.dismiss() }
        else if loading != nil { clearImage() }
        else if turns.inspecting { turns.panel?.close() }
        else if presentation.isFullScreen { window?.toggleFullScreen(sender) }
        else { super.cancelOperation(sender) }
    }

    override func resetCursorRects() {
        guard enlarged == nil else { return }
        let geo = geometry
        for (frame, _) in nav.controls() { addCursorRect(frame, cursor: .pointingHand) }
        for offset in 0...1 {
            let n = (displayed?.page ?? page) + offset
            let boxes = (issue.links[n] ?? []).map(\.frame) + (issue.plates[n] ?? []).map(\.frame)
            for b in boxes {
                addCursorRect(geo.rect(b, side: offset), cursor: .pointingHand)
            }
        }
    }

    override func mouseDown(with event: NSEvent) {
        guard enlarged == nil else { return }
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
            openImage(plate, side: side)
        } else if abs(pos.x - 728) >= 690 {
            go(page + (side == 0 ? -2 : 2))
        } else { dragWindow(event) }
    }

    private func dragWindow(_ event: NSEvent) {
        if !presentation.isFullScreen { window?.performDrag(with: event) }
    }
}
