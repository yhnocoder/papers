import AppKit

final class Reader: NSView, NSWindowDelegate, NSMenuItemValidation, NSViewToolTipOwner {
    private let editions: [Magazine]
    private let progress: ReadingProgress
    var issue: Magazine { path.issue }
    let meter = FrameMeter()
    private let studio = Studio()
    private lazy var turns = TurnPlayer(reader: self)
    private var work: Task<Void, Never>?
    private var requested: Frame?
    private var displayed: Frame?
    private var staged: (frame: Frame, image: CGImage)?
    private var path: ReadingPath
    private var opening: ReadingPath?
    private var page: Int { path.spread }
    private var overview: Overview?
    private var overviewOffsets = [String: CGFloat]()
    private var revealingPage = false
    private var pageJump: PageJump?
    private var footerArea: NSTrackingArea?
    private var hovered: Navigation.Destination? {
        didSet { if oldValue != hovered { setNeedsDisplay(footerRect) } }
    }
    private var footerRect: NSRect { NSRect(x: 0, y: bounds.height - 34, width: bounds.width, height: 34) }
    private var scene: CGImage?
    private var enlarged: FigureViewer?
    private var loading: Task<Void, Never>?

    override var isFlipped: Bool { true }
    override var isOpaque: Bool { true }
    override var acceptsFirstResponder: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(_ primary: Magazine, editions: [Magazine], progress: ReadingProgress) {
        self.editions = editions
        self.progress = progress
        path = progress.restore(primary: primary, editions: editions)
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
        let target = opening ?? path
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: target.spread, presentation: presentation)
        enlarged?.fit(frame)
        overview?.fit(frame.geometry)
        pageJump?.fit(bounds, anchor: nav.jumpRect)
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
        work = Task { [weak self, studio, issue = target.issue] in
            do {
                if preparing { try await Task.sleep(for: .milliseconds(125)) }
                else if resizing { try await Task.sleep(for: .milliseconds(85)) }
                let result = try await studio.render(frame, issue: issue)
                guard let self, !Task.isCancelled, frame == requested else { return }
                if preparing && turns.active && !turns.settling && !turns.inspecting {
                    staged = (frame, result)
                } else {
                    present(result, frame: frame)
                }
            } catch is CancellationError {
            } catch {
                if !Task.isCancelled, let self {
                    revealingPage = false
                    opening = nil
                    requested = nil
                    NSApp.presentError(error)
                }
            }
        }
        if !preparing { needsDisplay = true }
    }

    private func present(_ image: CGImage, frame: Frame) {
        if let next = opening {
            turns.changeIssue()
            path = next
            opening = nil
            let title = "Papers · \(issue.date)"
            readerWindow?.setIssueTitle(title)
            setAccessibilityLabel(title)
            updateFooter()
        }
        staged = nil
        scene = image
        displayed = frame
        if turns.settling { turns.stop() }
        rememberPosition()
        if revealingPage && frame.page == page { hideOverview() }
        if !inLiveResize { turns.warm(page) }
        needsDisplay = true
        window?.invalidateCursorRects(for: self)
    }

    private func rememberPosition() {
        guard opening == nil, !turns.active, displayed?.page == page else { return }
        progress.remember(path)
    }

    private var nav: Navigation {
        Navigation(issue: issue, page: page, size: bounds.size, previous: path.previous,
                   previousDate: path.previousDate, hovered: hovered, showingContents: overview != nil,
                   browsingEditions: overview?.indexOpen == true)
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
        let file = issue.resource(plate.file)
        loading = Task { [weak self] in
            defer { if !Task.isCancelled { self?.loading = nil } }
            do {
                let (original, paper) = try await Task.detached(priority: .userInitiated) {
                    (try image(file), try image("paper.webp"))
                }.value
                guard !Task.isCancelled, let self, let window, !turns.active else { return }
                let viewer = FigureViewer(plate: plate, side: side, original: original, originalURL: asset(file), paper: paper)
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
        guard enlarged != nil || loading != nil else { return }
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
        case #selector(toggleTurnPanel(_:)): return enlarged == nil && overview == nil && pageJump == nil
        case #selector(toggleOverview(_:)):
            item.state = overview == nil ? .off : .on
            return canNavigate && pageJump == nil
        case #selector(promptForPage(_:)): return canNavigate && overview?.indexOpen != true
        case #selector(goBack(_:)):
            item.title = path.previousDate.map { "返回 \($0)" } ??
                path.previous.map { "返回第 \(issue.rangeLabel($0)) 页" } ?? "返回上次阅读位置"
            return canNavigate && pageJump == nil && path.previous != nil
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

    private var canNavigate: Bool {
        enlarged == nil && !turns.inspecting && overview?.closing != true && !revealingPage && opening == nil
    }

    private func updateFooter() {
        setNeedsDisplay(footerRect)
        window?.invalidateCursorRects(for: self)
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard footerArea?.rect != footerRect else { return }
        if let footerArea { removeTrackingArea(footerArea) }
        let area = NSTrackingArea(rect: footerRect, options: [.activeInKeyWindow, .mouseEnteredAndExited, .mouseMoved],
                                  owner: self, userInfo: nil)
        addTrackingArea(area)
        footerArea = area
    }

    override func mouseEntered(with event: NSEvent) { mouseMoved(with: event) }
    override func mouseExited(with event: NSEvent) { hovered = nil }

    override func mouseMoved(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        hovered = nav.controls().first { $0.0.contains(p) }?.1
    }

    func view(_ view: NSView, stringForToolTip tag: NSView.ToolTipTag, point: NSPoint,
              userData data: UnsafeMutableRawPointer?) -> String {
        switch nav.controls().first(where: { $0.0.contains(point) })?.1 {
        case .contents: return overview?.indexOpen == true ? "回到正在读的文章 (Esc)" : "版面总览 (G)"
        case .fullscreen: return "切换全屏 (F)"
        case .jump: return "前往页码 (⌘G)"
        case .back: return "返回上次阅读位置 (⌫)"
        default: return ""
        }
    }

    private func prepareNavigation() {
        clearImage()
        if turns.active {
            turns.stop()
            refresh()
        }
    }

    @objc func toggleOverview(_ sender: Any?) {
        guard canNavigate, pageJump == nil else { return }
        if overview != nil { hideOverview(); return }
        prepareNavigation()
        let sheet = Overview(issue: issue, focus: path.focus, geometry: geometry,
                             offset: overviewOffsets[issue.date] ?? 0, editions: editions, positions: path.positions)
        sheet.onSelect = { [weak self] target, n in self?.navigate(.open(target, n)) }
        sheet.onDropped = { [weak self] in self?.showDropped() }
        sheet.onIndexChange = { [weak self] in self?.updateFooter() }
        overview = sheet
        addSubview(sheet)
        window?.makeFirstResponder(self)
        sheet.show()
        updateFooter()
    }

    private func hideOverview() {
        revealingPage = false
        guard let sheet = overview, !sheet.closing else { return }
        overviewOffsets[sheet.originalDate] = sheet.originalOffset
        sheet.dismiss { [weak self, weak sheet] in
            guard let self, let sheet, self.overview === sheet else { return }
            sheet.removeFromSuperview()
            self.overview = nil
            self.updateFooter()
        }
    }

    @objc func promptForPage(_ sender: Any?) {
        guard canNavigate, overview?.indexOpen != true else { return }
        if let pageJump { pageJump.focus(); return }
        prepareNavigation()
        overview?.hidePeek()
        let jump = PageJump(issue: issue, page: path.focus)
        jump.onFinish = { [weak self] n in
            self?.dismissJump()
            if let n { self?.navigate(.jump(n)) }
        }
        pageJump = jump
        addSubview(jump)
        jump.fit(bounds, anchor: nav.jumpRect)
        jump.show()
        updateFooter()
    }

    private func dismissJump() {
        guard let jump = pageJump else { return }
        pageJump = nil
        window?.makeFirstResponder(self)
        jump.removeFromSuperview()
        updateFooter()
    }

    func restoreFocus() {
        if let pageJump { pageJump.focus() }
        else { window?.makeFirstResponder(self) }
    }

    @objc func goBack(_ sender: Any?) {
        if path.previous != nil { navigate(.back) }
    }

    private func navigate(_ move: ReadingPath.Move) {
        guard canNavigate, pageJump == nil else { return }
        let from = page
        var next = path
        next.move(move)
        clearImage()
        if next.issue.date != issue.date {
            if turns.active { turns.stop() }
            work?.cancel()
            staged = nil
            requested = nil
            opening = next
            revealingPage = overview != nil
            refresh()
            return
        }
        path = next
        if from == page { rememberPosition() }
        updateFooter()
        if requested?.page != page {
            work?.cancel()
            requested = displayed
            staged = nil
        }
        if overview != nil {
            revealingPage = displayed?.page != page
            refresh()
            if !revealingPage { hideOverview() }
            return
        }
        guard from != page else { return }
        if scene != nil && !inLiveResize && turns.turn(from: from, to: page) {
            refresh(preparing: true)
        } else {
            land(page)
        }
    }

    func land(_ target: Int) {
        clearImage()
        if target != page { path.move(.turn(target)) }
        if displayed?.page == target {
            turns.stop()
            rememberPosition()
        }
        refresh()
        needsDisplay = true
    }

    private func showDropped() {
        let selected = overview?.issue ?? issue
        let menu = NSMenu()
        for paper in selected.dropped {
            let item = menu.addItem(withTitle: paper.title, action: #selector(openPaper(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = paper.id
        }
        let point = overview.map { CGPoint(x: $0.frame.maxX - 380, y: $0.frame.minY + 60) }
            ?? CGPoint(x: bounds.midX - 170, y: bounds.height - 28)
        menu.popUp(positioning: nil, at: point, in: self)
    }

    @objc private func openPaper(_ sender: NSMenuItem) {
        if let id = sender.representedObject as? String, let url = URL(string: "https://arxiv.org/abs/\(id)") {
            NSWorkspace.shared.open(url)
        }
    }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { cancelOperation(nil); return }
        if pageJump != nil { return }
        if enlarged != nil || loading != nil {
            if [49, 36, 76].contains(event.keyCode), !event.isARepeat { cancelOperation(nil) }
            return
        }
        let key = event.charactersIgnoringModifiers?.lowercased()
        if event.modifierFlags.intersection([.command, .control, .option]).isEmpty {
            if key == "g" {
                if !event.isARepeat { toggleOverview(nil) }
                return
            }
            if key == "f" {
                if !event.isARepeat { window?.toggleFullScreen(nil) }
                return
            }
            if event.keyCode == 51 {
                if !event.isARepeat { goBack(nil) }
                return
            }
        }
        if let overview { overview.handle(event); return }
        switch event.keyCode {
        case 123, 116: navigate(.turn(page - 2))
        case 124, 121, 49: navigate(.turn(page + 2))
        case 115: navigate(.jump(1))
        case 119: navigate(.jump(issue.pages))
        default: super.keyDown(with: event)
        }
    }

    override func cancelOperation(_ sender: Any?) {
        if opening != nil {
            work?.cancel()
            opening = nil
            revealingPage = false
            requested = displayed
            refresh()
            if overview != nil { hideOverview() }
            return
        }
        if pageJump != nil { dismissJump() }
        else if let enlarged { enlarged.dismiss() }
        else if loading != nil { clearImage() }
        else if overview != nil { hideOverview() }
        else if turns.inspecting { turns.panel?.close() }
        else if presentation.isFullScreen { window?.toggleFullScreen(sender) }
        else { super.cancelOperation(sender) }
    }

    override func resetCursorRects() {
        removeAllToolTips()
        guard enlarged == nil, pageJump == nil, opening == nil else { return }
        let geo = geometry
        for (frame, destination) in nav.controls() {
            addCursorRect(frame, cursor: .pointingHand)
            if [.contents, .fullscreen, .jump, .back].contains(destination) {
                addToolTip(frame, owner: self, userData: nil)
            }
        }
        guard overview == nil else { return }
        for offset in 0...1 {
            let n = (displayed?.page ?? page) + offset
            let boxes = (issue.links[n] ?? []).map(\.frame) + (issue.plates[n] ?? []).map(\.frame)
            for b in boxes {
                addCursorRect(geo.rect(b, side: offset), cursor: .pointingHand)
            }
        }
    }

    override func mouseDown(with event: NSEvent) {
        guard enlarged == nil, pageJump == nil, opening == nil else { return }
        let p = convert(event.locationInWindow, from: nil)
        for (box, action) in nav.controls() where box.contains(p) {
            switch action {
            case .contents: toggleOverview(nil)
            case .fullscreen: window?.toggleFullScreen(nil)
            case .dropped: showDropped()
            case .page(let n): navigate(.jump(n))
            case .jump: promptForPage(nil)
            case .back: goBack(nil)
            }
            return
        }
        if overview != nil { hideOverview(); return }
        let pos = geometry.position(p)
        if turns.active {
            if pos.y >= 0 && pos.y < 920 && abs(pos.x - 728) >= 690 { navigate(.turn(page + (pos.x >= 728 ? 2 : -2))) }
            return
        }
        if pos.y < 0 || pos.y >= 920 { dragWindow(event); return }
        let side = pos.x >= 728 ? 1 : 0
        let n = (displayed?.page ?? page) + side
        let point = CGPoint(x: pos.x - CGFloat(728 * side), y: pos.y)
        if let link = issue.links[n]?.first(where: { $0.frame.contains(point) }) { navigate(.jump(link.target)); return }
        if let plate = issue.plates[n]?.first(where: { $0.frame.contains(point) }) {
            openImage(plate, side: side)
        } else if abs(pos.x - 728) >= 690 {
            navigate(.turn(page + (side == 0 ? -2 : 2)))
        } else { dragWindow(event) }
    }

    private func dragWindow(_ event: NSEvent) {
        if !presentation.isFullScreen { window?.performDrag(with: event) }
    }
}
