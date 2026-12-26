import AppKit

private final class SelectionOverlay: NSView {
    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

final class Reader: NSView, NSWindowDelegate, NSMenuItemValidation, NSViewToolTipOwner {
    private var editions: [Magazine]
    private let progress: ReadingProgress
    let archive: FeatureArchive?
    var issue: Magazine { path.issue }
    let meter = FrameMeter()
    private let studio = Studio()
    private lazy var turns = TurnPlayer(reader: self)
    private var work: Task<Void, Never>?
    private var requested: Frame?
    private var displayed: Frame?
    private var staged: (frame: Frame, spread: PrintedSpread)?
    private var ink: InkReveal?
    private lazy var features = FeatureTools(reader: self)
    private var path: ReadingPath
    private var opening: ReadingPath?
    private var page: Int { path.spread }
    private var overview: Overview?
    private var overviewOffsets = [String: CGFloat]()
    private var revealingPage = false
    private var pageJump: PageJump?
    private let searchIndex = SearchIndex()
    private var search: LibrarySearch?
    private var lastQuery = ""
    private var pendingMatch: SearchMatch?
    let footer = ReaderFooter()
    private var footerArea: NSTrackingArea?
    private var hovered: Navigation.Destination? {
        didSet { if oldValue != hovered { footer.hover(hovered) } }
    }
    private var selection: ReadingSelection?
    private let overlay = SelectionOverlay(frame: .zero)
    private let highlight = CAShapeLayer()
    private var press: (origin: CGPoint, link: Int?, action: TypesetPages.Target.Action?, dragged: Bool)?
    private var termCard: TermCard?
    private var termAnchor: CGRect?
    private var termTask: Task<Void, Never>?
    private var scene: CGImage?
    private var backdrop: CGImage?
    private var enlarged: FigureViewer?
    private var loading: Task<Void, Never>?

    override var isFlipped: Bool { true }
    override var isOpaque: Bool { true }
    override var acceptsFirstResponder: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(_ primary: Magazine, editions: [Magazine], progress: ReadingProgress, archive: FeatureArchive? = nil) {
        let restored = archive?.restoring(editions) ?? editions
        self.editions = restored
        self.progress = progress
        self.archive = archive
        let initial = restored.first { $0.date == primary.date } ?? primary
        path = progress.restore(primary: initial, editions: restored)
        super.init(frame: .zero)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
        overlay.wantsLayer = true
        overlay.autoresizingMask = [.width, .height]
        addSubview(overlay)
        overlay.layer?.addSublayer(highlight)
        highlight.fillColor = CGColor(srgbRed: 0.94, green: 0.61, blue: 0.16, alpha: 0.30)
        addSubview(footer)
        addSubview(meter)
        setAccessibilityRole(.group)
        setAccessibilityLabel("Papers · \(issue.date)")
        features.resume(restored)
    }

    required init?(coder: NSCoder) { nil }

    override func viewDidMoveToWindow() {
        refresh()
        if window != nil && scene == nil { turns.warm(page) }
    }
    override func viewDidChangeBackingProperties() { refresh() }
    override func viewDidEndLiveResize() {
        super.viewDidEndLiveResize()
        features.sync()
        refresh()
    }
    override func layout() {
        super.layout()
        positionMeter()
        if highlight.path != nil { paintSelection() }
        features.sync()
        refresh()
    }

    func windowWillClose(_ notification: Notification) {
        hideTerm()
        work?.cancel()
        stopInk()
        turns.stop()
        features.stop()
    }

    func windowDidResignKey(_ notification: Notification) { hideTerm(); features.track(nil) }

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
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: target.spread,
                          presentation: presentation)
        if frame != displayed { hideTerm() }
        if frame != displayed, turns.concealedSpread == nil, displayed != nil { stopInk() }
        enlarged?.fit(frame)
        overview?.fit(frame.geometry)
        pageJump?.fit(bounds, anchor: nav.jumpRect)
        search?.fit(bounds)
        turns.resized()
        if !preparing && turns.active && !turns.inspecting && !turns.settling { return }
        if !preparing, let staged, staged.frame == frame {
            present(staged.spread, frame: frame)
            return
        }
        guard frame != requested else { return }
        staged = nil
        work?.cancel()
        requested = frame
        let resizing = inLiveResize
        work = Task { [weak self, studio, issue = target.issue, reveal = turns.concealedSpread?.lowerBound == frame.page] in
            do {
                if preparing { try await Task.sleep(for: .milliseconds(125)) }
                else if resizing { try await Task.sleep(for: .milliseconds(85)) }
                let result = try await studio.render(frame, issue: issue, reveal: reveal)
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
                    turns.uncover()
                    opening = nil
                    requested = nil
                    features.sync()
                    NSApp.presentError(error)
                }
            }
        }
        if !preparing { needsDisplay = true }
    }

    private func present(_ result: PrintedSpread, frame: Frame) {
        if let next = opening {
            turns.changeIssue()
            clearSelection(discard: true)
            path = next
            opening = nil
            let title = "Papers · \(issue.date)"
            readerWindow?.setIssueTitle(title)
            setAccessibilityLabel(title)
            updateFooter()
        }
        staged = nil
        backdrop = result.backdrop
        scene = result.image
        displayed = frame
        needsDisplay = true
        if turns.settling {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            displayIfNeeded()
            turns.stop()
            CATransaction.commit()
        }
        if frame.page == turns.concealedSpread?.lowerBound {
            turns.uncover()
            if let exposure = result.exposure {
                ink?.show(result.image, exposure: exposure, in: self, scale: frame.scale)
            }
        }
        rememberPosition()
        features.didPresent(frame.page)
        revealMatch()
        if revealingPage && frame.page == page { hideOverview() }
        if !inLiveResize { turns.warm(page) }
        features.sync()
        window?.invalidateCursorRects(for: self)
    }

    private func stopInk() {
        ink?.stop()
    }

    func prepareInk() {
        guard ink == nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        do { ink = InkReveal(renderer: try InkRenderer()) }
        catch { NSLog("Featured: %@", String(describing: error)) }
    }

    var showsEditingTools: Bool {
        canNavigate && pageJump == nil && overview == nil && loading == nil
    }
    var editingAvailable: Bool { showsEditingTools && !turns.active }
    var interactiveSpread: Int? {
        editingAvailable && displayed?.page == page && !inLiveResize ? page : nil
    }

    @objc func toggleFeatureTray(_ sender: Any?) { features.toggle() }

    func ribbons(on page: Int) -> [CGPoint] { features.ribbons(on: page) }

    func markedPagesChanged(_ pages: Set<Int>) {
        turns.invalidate(pages)
        turns.warm(page)
    }

    func visitArticle(_ id: String) {
        if let article = issue.articles.first(where: { $0.id == id && $0.note != nil }) {
            navigate(.jump(article.page))
        }
    }

    func readFeatures(_ id: String?) {
        guard editingAvailable, let start = issue.sections["Featured"] else { return }
        navigate(.jump(id.flatMap { issue.insert?.start(of: $0) } ?? start))
    }

    func addEdition(_ book: Magazine) {
        guard !editions.contains(where: { $0.date == book.date }) else { return }
        let edition = archive?.restoring([book]).first ?? book
        editions.append(edition)
        editions.sort { $0.date > $1.date }
        if let saved = progress.page(in: edition) { path.remember(saved, for: edition.date) }
        features.resume([edition])
        search?.update(searchBooks)
    }

    func bindFeatures(_ edition: Magazine) {
        guard let index = editions.firstIndex(where: { $0.date == edition.date }) else { return }
        let previous = editions[index]
        editions[index] = edition
        search?.update(searchBooks)
        if pendingMatch?.date == edition.date { pendingMatch = nil }
        path.replaceIssue(edition, replacing: previous)
        overviewOffsets.removeValue(forKey: edition.date)
        guard issue.date == edition.date else { return }
        clearSelection(discard: true)
        work?.cancel()
        staged = nil
        requested = nil
        turns.changeIssue()
        refresh()
        footer.fit(nav, showingTools: showsEditingTools)
        window?.invalidateCursorRects(for: self)
    }

    private func rememberPosition() {
        guard opening == nil, !turns.active, displayed?.page == page else { return }
        progress.remember(path)
    }

    var nav: Navigation {
        Navigation(issue: issue, page: page, size: bounds.size, previous: path.previous,
                   previousDate: path.previousDate, hovered: hovered, showingContents: overview != nil,
                   browsingEditions: overview?.indexOpen == true, trailingSpace: features.trailingSpace,
                   selecting: features.expanded && !turns.inspecting)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.setFillColor(CGColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1))
        ctx.fill(bounds)
        guard let scene, let displayed else { return }
        if let backdrop { ctx.paint(backdrop, at: bounds) }
        let old = displayed.geometry
        let new = geometry
        let scale = new.zoom / old.zoom
        let frame = CGRect(x: new.origin.x - old.origin.x * scale, y: new.origin.y - old.origin.y * scale,
                           width: old.size.width * scale, height: old.size.height * scale)
        ctx.paint(scene, at: frame)
    }

    private func openImage(_ plate: Magazine.Plate, side: Int) {
        stopInk()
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
                features.sync()
                viewer.fit(Frame(size: bounds.size, scale: window.backingScaleFactor, page: page,
                                 presentation: presentation))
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
        features.sync()
        window?.invalidateCursorRects(for: self)
    }

    override func selectAll(_ sender: Any?) {
        guard let selection = readingText() else { return }
        let point = window.map { geometry.position(convert($0.mouseLocationOutsideOfEventStream, from: nil)) }
        guard let id = selection.current(at: point, right: path.focus > page) else { return }
        selection.selectArticle(id)
        paintSelection()
    }

    @objc private func copyArticle(_ sender: NSMenuItem) {
        guard let id = sender.representedObject as? String, let selection = readingText(),
              selection.areas.contains(where: { $0.id == id }) else { return }
        selection.copy(to: .general, article: id)
    }

    @objc func copy(_ sender: Any?) {
        if let enlarged { enlarged.copyOriginal(to: .general) }
        else if interactiveSpread != nil { selection?.copy(to: .general) }
    }
    @objc func zoomIn(_ sender: Any?) { if let enlarged { enlarged.setZoom(enlarged.zoom * 1.5) } }
    @objc func zoomOut(_ sender: Any?) { if let enlarged { enlarged.setZoom(enlarged.zoom / 1.5) } }
    @objc func resetZoom(_ sender: Any?) { enlarged?.setZoom(1) }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(findInLibrary(_:)): return search != nil || (canNavigate && overview == nil && pageJump == nil)
        case #selector(selectAll(_:)): return readingText()?.areas.isEmpty == false
        case #selector(copyArticle(_:)): return interactiveSpread != nil
        case #selector(copy(_:)):
            item.title = enlarged == nil ? "复制" : "复制原图"
            return enlarged != nil || (interactiveSpread != nil && highlight.path != nil)
        case #selector(zoomIn(_:)): return (enlarged?.zoom ?? 6) < 6
        case #selector(zoomOut(_:)), #selector(resetZoom(_:)): return (enlarged?.zoom ?? 1) > 1
        case #selector(toggleTurnPanel(_:)): return enlarged == nil && overview == nil && pageJump == nil && search == nil
        case #selector(toggleOverview(_:)):
            item.state = overview == nil ? .off : .on
            return canNavigate && pageJump == nil
        case #selector(promptForPage(_:)): return canNavigate && overview?.indexOpen != true
        case #selector(toggleFeatureTray(_:)):
            item.state = features.expanded ? .on : .off
            return editingAvailable && features.hasPicks
        case #selector(goBack(_:)):
            item.title = path.previousDate.map { "返回 \($0)" } ??
                path.previous.map { "返回第 \(issue.rangeLabel($0)) 页" } ?? "返回上次阅读位置"
            return canNavigate && pageJump == nil && path.previous != nil
        default: return true
        }
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if let search, search.handleEditing(event) { return true }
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
        clearSelection()
        stopInk()
        features.dismissDetails()
        if turns.panel == nil { turns.panel = TurnPanel(player: turns) }
        if let panel = turns.panel, panel.isVisible { panel.close() }
        else { turns.panel?.open(at: page) }
    }

    private var canNavigate: Bool {
        search == nil && enlarged == nil && !turns.inspecting && overview?.closing != true && !revealingPage && opening == nil
    }

    private func updateFooter() {
        window?.invalidateCursorRects(for: self)
        features.sync()
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard footerArea?.rect != bounds else { return }
        if let footerArea { removeTrackingArea(footerArea) }
        let area = NSTrackingArea(rect: bounds, options: [.activeInKeyWindow, .mouseEnteredAndExited, .mouseMoved],
                                  owner: self, userInfo: nil)
        addTrackingArea(area)
        footerArea = area
    }

    override func mouseEntered(with event: NSEvent) { mouseMoved(with: event) }
    override func mouseExited(with event: NSEvent) {
        hideTerm()
        features.track(nil)
        hovered = nil
    }

    override func mouseMoved(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        features.track(p)
        trackTerm(p)
        hovered = footer.frame.contains(p) ? nav.controls().first { $0.0.contains(p) }?.1 : nil
    }

    private func target(at position: CGPoint) -> TypesetPages.Target? {
        guard let spread = interactiveSpread, let publication = issue.publication as? TypesetPages else { return nil }
        let side = position.x >= 728 ? 1 : 0
        let point = CGPoint(x: position.x - CGFloat(side * 728), y: position.y)
        return publication.targets[spread + side]?.first { $0.frame.contains(point) }
    }

    private func hideTerm() {
        termTask?.cancel()
        termTask = nil
        termAnchor = nil
        termCard?.removeFromSuperview()
        termCard = nil
    }

    private func trackTerm(_ p: CGPoint, immediate: Bool = false) {
        let position = geometry.position(p)
        guard press == nil, let target = target(at: position), case .term(let entry) = target.action else {
            hideTerm()
            return
        }
        let anchor = geometry.rect(target.frame, side: position.x >= 728 ? 1 : 0)
        if anchor == termAnchor && !immediate { return }
        hideTerm()
        termAnchor = anchor
        termTask = Task { [weak self] in
            if !immediate { try? await Task.sleep(for: .milliseconds(280)) }
            guard !Task.isCancelled, let self, interactiveSpread != nil, window?.isKeyWindow == true else { return }
            let card = TermCard(entry, anchor: anchor, bounds: bounds)
            termCard = card
            addSubview(card)
        }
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
        hideTerm()
        stopInk()
        turns.uncover()
        features.dismissDetails()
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

    private var searchBooks: [Magazine] {
        [issue] + editions.filter { $0.date != issue.date }
    }

    @objc func findInLibrary(_ sender: Any?) {
        if let search { search.focus(); return }
        guard canNavigate, pageJump == nil, overview == nil else { return }
        prepareNavigation()
        let sheet = LibrarySearch(index: searchIndex, editions: searchBooks, query: lastQuery)
        sheet.onFinish = { [weak self] match in self?.finishSearch(match) }
        search = sheet
        sheet.fit(bounds)
        addSubview(sheet)
        sheet.show()
        updateFooter()
    }

    private func finishSearch(_ match: SearchMatch?) {
        guard let sheet = search else { return }
        lastQuery = sheet.query
        search = nil
        window?.makeFirstResponder(self)
        sheet.close()
        updateFooter()
        guard let match, let book = editions.first(where: { $0.date == match.date }) else { return }
        navigate(.open(book, match.page))
        pendingMatch = match
        revealMatch()
    }

    private func revealMatch() {
        guard let match = pendingMatch, match.date == issue.date, interactiveSpread == issue.spread(match.page),
              let selection = readingText() else { return }
        pendingMatch = nil
        selection.selectMatch(match)
        paintSelection()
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
        if let search { search.focus() }
        else if let pageJump { pageJump.focus() }
        else { window?.makeFirstResponder(self) }
    }

    @objc func goBack(_ sender: Any?) {
        if path.previous != nil { navigate(.back) }
    }

    private func navigate(_ move: ReadingPath.Move) {
        guard canNavigate, pageJump == nil else { return }
        pendingMatch = nil
        hideTerm()
        features.dismissDetails()
        let from = page
        defer { features.sync() }
        var next = path
        next.move(move)
        if next.spread != page || next.issue.date != issue.date {
            clearSelection(discard: true)
            stopInk()
            turns.uncover()
        }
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
        if from != page, features.shouldReveal(page), !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            prepareInk()
            if ink != nil { turns.changeIssue(concealing: page) }
        }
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
        if target != page {
            clearSelection(discard: true)
            path.move(.turn(target))
        }
        if displayed?.page == target {
            turns.stop()
            rememberPosition()
        }
        refresh()
        features.sync()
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
        if pageJump != nil || search != nil { return }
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
        if search != nil { finishSearch(nil); return }
        if opening != nil {
            pendingMatch = nil
            work?.cancel()
            opening = nil
            revealingPage = false
            requested = displayed
            refresh()
            if overview != nil { hideOverview() }
            return
        }
        if termCard != nil { hideTerm() }
        else if pageJump != nil { dismissJump() }
        else if let enlarged { enlarged.dismiss() }
        else if loading != nil { clearImage() }
        else if overview != nil { hideOverview() }
        else if turns.inspecting { turns.panel?.close() }
        else if highlight.path != nil { clearSelection() }
        else if features.expanded { features.escape() }
        else if presentation.isFullScreen { window?.toggleFullScreen(sender) }
        else { super.cancelOperation(sender) }
    }

    override func resetCursorRects() {
        removeAllToolTips()
        guard enlarged == nil, pageJump == nil, opening == nil, search == nil else { return }
        let geo = geometry
        for (frame, destination) in nav.controls() {
            addCursorRect(frame, cursor: .pointingHand)
            if [.contents, .fullscreen, .jump, .back].contains(destination) {
                addToolTip(frame, owner: self, userData: nil)
            }
        }
        guard overview == nil else { return }
        if let selection = readingText() {
            for run in selection.runs {
                for box in run.frames { addCursorRect(geo.rect(box, side: 0), cursor: .iBeam) }
            }
        }
        for offset in 0...1 {
            let n = (displayed?.page ?? page) + offset
            if let publication = issue.publication as? TypesetPages {
                for target in publication.targets[n] ?? [] {
                    addCursorRect(geo.rect(target.frame, side: offset), cursor: .pointingHand)
                }
            }
            let boxes = (issue.links[n] ?? []).map(\.frame) + (issue.plates[n] ?? []).map(\.frame)
            for b in boxes {
                addCursorRect(geo.rect(b, side: offset), cursor: .pointingHand)
            }
        }
    }

    override func mouseDown(with event: NSEvent) {
        guard enlarged == nil, pageJump == nil, opening == nil, search == nil else { return }
        let p = convert(event.locationInWindow, from: nil)
        hideTerm()
        let dismissed = features.dismissDetails()
        for (box, action) in nav.controls() where box.contains(p) {
            switch action {
            case .contents: toggleOverview(nil)
            case .fullscreen: window?.toggleFullScreen(nil)
            case .dropped: showDropped()
            case .page(let n): navigate(.jump(n))
            case .turn(let n): navigate(.turn(n))
            case .jump: promptForPage(nil)
            case .back: goBack(nil)
            }
            return
        }
        if overview != nil { hideOverview(); return }
        guard !turns.active else { return }
        let pos = geometry.position(p)
        if pos.y < 0 || pos.y >= 920 {
            clearSelection()
            if !dismissed { dragWindow(event) }
            return
        }
        let side = pos.x >= 728 ? 1 : 0
        let n = (displayed?.page ?? page) + side
        let point = CGPoint(x: pos.x - CGFloat(728 * side), y: pos.y)
        if let plate = issue.plates[n]?.first(where: { $0.frame.contains(point) }) {
            clearSelection()
            openImage(plate, side: side)
            return
        }
        let link = issue.links[n]?.first(where: { $0.frame.contains(point) })?.target
        let shift = event.modifierFlags.contains(.shift)
        let action = target(at: pos)?.action
        if let selection = readingText(), selection.begin(pos, clicks: event.clickCount, extending: shift) {
            restoreFocus()
            press = (p, shift || event.clickCount > 1 ? nil : link, shift || event.clickCount > 1 ? nil : action, false)
            paintSelection()
        } else {
            clearSelection()
            if link != nil || action != nil { press = (p, link, action, false) }
            else if !dismissed { dragWindow(event) }
        }
    }

    private func readingText() -> ReadingSelection? {
        guard let spread = interactiveSpread, let publication = issue.publication as? TypesetPages else { return nil }
        if selection == nil { selection = publication.readingSelection(on: spread) }
        return selection
    }

    private func clearSelection(discard: Bool = false) {
        press = nil
        selection?.clear()
        if discard { hideTerm(); selection = nil }
        paintSelection()
    }

    private func paintSelection() {
        let geo = geometry
        let path = CGMutablePath()
        for rect in selection?.rects ?? [] where rect.width > 0 {
            let box = geo.rect(rect, side: 0)
            path.addRoundedRect(in: box, cornerWidth: 1.5, cornerHeight: 1.5)
        }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        highlight.frame = overlay.bounds
        highlight.path = path.isEmpty ? nil : path
        CATransaction.commit()
    }

    override func mouseDragged(with event: NSEvent) {
        guard let press, interactiveSpread != nil else { return }
        let p = convert(event.locationInWindow, from: nil)
        guard press.dragged || hypot(p.x - press.origin.x, p.y - press.origin.y) >= 3 else { return }
        self.press?.dragged = true
        selection?.extend(geometry.position(p))
        paintSelection()
    }

    override func mouseUp(with event: NSEvent) {
        guard let press else { return }
        self.press = nil
        let p = convert(event.locationInWindow, from: nil)
        guard !press.dragged, hypot(p.x - press.origin.x, p.y - press.origin.y) < 3 else { return }
        if let link = press.link { navigate(.jump(link)) }
        else if let action = press.action, target(at: geometry.position(p))?.action == action {
            switch action {
            case .paper(let url): NSWorkspace.shared.open(url)
            case .term: trackTerm(p, immediate: true)
            }
        }
    }

    override func menu(for event: NSEvent) -> NSMenu? {
        hideTerm()
        let p = convert(event.locationInWindow, from: nil)
        guard let selection = readingText() else { return nil }
        let position = geometry.position(p)
        let article = selection.article(at: position)
        let inside = selection.rects.contains { $0.insetBy(dx: -4, dy: -2).contains(position) }
        let menu = NSMenu()
        if inside || selection.begin(position, clicks: 2, extending: false) {
            if !inside { paintSelection() }
            if highlight.path != nil {
                menu.addItem(withTitle: "复制", action: #selector(copy(_:)), keyEquivalent: "c").target = self
            }
        }
        if let article {
            let item = menu.addItem(withTitle: "复制全文", action: #selector(copyArticle(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = article
        }
        return menu.items.isEmpty ? nil : menu
    }

    private func dragWindow(_ event: NSEvent) {
        if !presentation.isFullScreen { window?.performDrag(with: event) }
    }
}
