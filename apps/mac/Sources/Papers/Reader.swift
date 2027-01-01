import AppKit

private final class SelectionOverlay: NSView {
    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

final class Reader: NSView, NSWindowDelegate, NSMenuItemValidation, NSViewToolTipOwner {
    private var editions: [Magazine]
    private var reflow: Task<Void, Never>?
    var glossary: GlossaryStore?
    var revisions: [String: Library.Revision] {
        Dictionary(uniqueKeysWithValues: editions.compactMap { book in
            book.revision.map { (book.date, .init(day: book.dayRevision, magazine: $0)) }
        })
    }
    private let progress: ReadingProgress
    let archive: FeatureArchive?
    var issue: Magazine { path.issue }
    let meter = FrameMeter()
    private let studio: Studio
    private lazy var turns = TurnPlayer(reader: self)
    private var work: Task<Void, Never>?
    private var requested: Frame?
    private var displayed: Frame?
    private var staged: (frame: Frame, spread: PrintedSpread)?
    private var ink: InkReveal?
    private var openingBook: OpeningBook?
    private var unshown = Set<String>()
    private lazy var features = FeatureTools(reader: self)
    private var path: ReadingPath
    private var opening: ReadingPath?
    private var page: Int { path.spread }
    private var overview: Overview?
    private var overviewRows = [String: Int]()
    private var revealingPage = false
    private weak var passageMenu: PassageMenu?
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
    private let notes: ReadingNotes
    private let overlay = SelectionOverlay(frame: .zero)
    private let highlight = CAShapeLayer()
    private var guideHover: (page: Int, frames: [CGRect], layers: [CALayer])?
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

    init(_ primary: Magazine, editions: [Magazine], progress: ReadingProgress, notebook: Notebook,
         archive: FeatureArchive?, studio: Studio, preview: OpeningBook?) {
        self.studio = studio
        openingBook = preview
        notes = ReadingNotes(notebook)
        self.editions = editions
        self.progress = progress
        self.archive = archive
        path = progress.restore(primary: primary, editions: editions)
        (path.issue.publication as? TypesetPages)?.prepareSpread(path.spread)
        super.init(frame: .zero)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
        notes.autoresizingMask = [.width, .height]
        notes.onChange = { [weak self] in self?.updateFooter() }
        notes.clearSelection = { [weak self] in self?.clearSelection() }
        addSubview(notes)
        overlay.wantsLayer = true
        overlay.autoresizingMask = [.width, .height]
        addSubview(overlay)
        overlay.layer?.addSublayer(highlight)
        highlight.fillColor = CGColor(srgbRed: 0.94, green: 0.61, blue: 0.16, alpha: 0.30)
        addSubview(footer)
        addSubview(meter)
        setAccessibilityRole(.group)
        setAccessibilityLabel("Papers · \(issue.date)")
        features.resume(editions)
    }

    required init?(coder: NSCoder) { nil }

    override func viewDidMoveToWindow() {
        if window != nil, let openingBook, openingBook.superview == nil { attach(openingBook) }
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
        notes.fit()
        if inLiveResize { notes.hideTools() }
        features.sync()
        refresh()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard features.busy else { return notes.notebook.flush() }
        NSApp.terminate(nil)
        return false
    }

    func confirmFeatureExit() -> [Task<Void, Never>]? { features.confirmExit() }

    func windowWillClose(_ notification: Notification) {
        hideTerm()
        work?.cancel()
        requested = nil
        stopInk()
        turns.stop()
        stopFeatures()
    }

    func stopFeatures() { features.stop() }

    func windowDidResignKey(_ notification: Notification) { passageMenu?.dismiss(); hideTerm(); clearGuideHover(); features.track(nil) }

    func windowDidEnterFullScreen(_ notification: Notification) { refresh() }
    func windowDidExitFullScreen(_ notification: Notification) { refresh() }
    func windowDidChangeScreen(_ notification: Notification) {
        readerWindow?.fitDisplay()
        refresh()
    }

    private var readerWindow: ReaderWindow? { window as? ReaderWindow }

    private var presentation: Presentation { readerWindow?.presentation ?? .window(buttonBottom: 0) }

    var geometry: SpreadGeometry {
        SpreadGeometry(bounds.size, presentation: presentation)
    }

    private func refresh(preparing: Bool = false) {
        guard let window, !bounds.isEmpty else { return }
        let target = opening ?? path
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: target.spread,
                          presentation: presentation)
        if frame != displayed { hideTerm(); clearGuideHover() }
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
        let paperReady = openingHandler(frame)
        let developing = overview == nil && scene != nil && unshown.contains(target.issue.date) && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        work = Task { [weak self, studio, issue = target.issue, reveal = turns.concealedSpread?.lowerBound == frame.page] in
            do {
                if preparing { try await Task.sleep(for: .milliseconds(125)) }
                else if resizing { try await Task.sleep(for: .milliseconds(85)) }
                let result = try await studio.render(frame, issue: issue, reveal: reveal, developing: developing, paperReady: paperReady)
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
        let firstSpread = scene == nil
        scene = result.image
        displayed = frame
        needsDisplay = true
        unshown.remove(issue.date)
        if let paper = result.paper {
            stopInk()
            let book = OpeningBook(frame: bounds)
            attach(book)
            book.show(paper, backdrop: result.backdrop, scale: frame.scale)
        }
        if firstSpread || result.paper != nil {
            if let book = openingBook {
                displayIfNeeded()
                book.reveal { [weak self, weak book] in
                    book?.removeFromSuperview()
                    if self?.openingBook === book { self?.openingBook = nil }
                }
            } else if firstSpread {
                readerWindow?.showBook()
            }
        }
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
        if selection == nil, let publication = issue.publication as? TypesetPages {
            selection = publication.readingSelection(on: frame.page)
        }
        notes.display(selection, in: issue)
        features.didPresent(frame.page)
        revealMatch()
        if revealingPage && frame.page == page { hideOverview() }
        if !inLiveResize { turns.warm(page) }
        features.sync()
        window?.invalidateCursorRects(for: self)
    }

    private func attach(_ book: OpeningBook) {
        book.frame = bounds
        book.autoresizingMask = [.width, .height]
        addSubview(book, positioned: .below, relativeTo: nil)
        openingBook = book
    }

    private func openingHandler(_ frame: Frame) -> (@MainActor @Sendable (PrintedSpread) -> Void)? {
        guard scene == nil, openingBook == nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return nil }
        return { [weak self] paper in
            guard let self, requested == frame, scene == nil, openingBook == nil, let readerWindow else { return }
            let book = OpeningBook(frame: bounds)
            attach(book)
            book.show(paper.image, backdrop: paper.backdrop, scale: frame.scale)
            readerWindow.showBook()
        }
    }

    private func stopInk() {
        openingBook?.removeFromSuperview()
        openingBook = nil
        ink?.stop()
    }

    private func prepareFeatureReveal() -> Int? {
        guard features.shouldReveal(page), !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return nil }
        if ink == nil {
            do { ink = InkReveal(renderer: try InkRenderer()) }
            catch { NSLog("Featured: %@", String(describing: error)) }
        }
        return ink == nil ? nil : page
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
        navigate(.jump(id.flatMap { issue.featuredPages[$0]?.lowerBound } ?? start))
    }

    func applyStyle(_ spaced: Bool) async throws {
        guard issue.spacedParagraphs != spaced else { return }
        let updated = try await Self.typeset(issue, spaced: spaced)
        replaceLayout(updated)
        UserDefaults.standard.set(spaced, forKey: "spacedParagraphs")
        reflow?.cancel()
        reflow = Task {
            for old in editions where old.spacedParagraphs != spaced {
                do {
                    let book = try await Self.typeset(old, spaced: spaced)
                    guard !Task.isCancelled else { return }
                    if editions.contains(where: { $0.sameLayout(as: old) }) {
                        replaceLayout(book)
                    }
                } catch { if !Task.isCancelled { presentError(error) } }
            }
        }
    }

    @concurrent private static func typeset(_ book: Magazine, spaced: Bool) async throws -> Magazine {
        try book.typeset(spaced: spaced)
    }

    private func replaceLayout(_ book: Magazine) {
        features.rebase(book)
        bindFeatures(book)
    }

    func addEdition(_ book: Magazine) {
        guard !editions.contains(where: { $0.date == book.date }) else { return }
        if let pages = book.publication as? TypesetPages, !pages.restoredPagination { unshown.insert(book.date) }
        let edition = book
        editions.append(edition)
        editions.sort { $0.date > $1.date }
        if let saved = progress.page(in: edition) { path.remember(saved, for: edition.date) }
        features.resume([edition])
        search?.update(searchBooks)
    }

    func install(_ book: Magazine, open: Bool) {
        if let previous = editions.first(where: { $0.date == book.date }) {
            if previous.revision != book.revision { unshown.insert(book.date) }
            features.discard(book.date)
            bindFeatures(book)
            features.resume([book])
        } else {
            unshown.insert(book.date)
            addEdition(book)
        }
        if open, issue.date != book.date, let edition = editions.first(where: { $0.date == book.date }) {
            navigate(.open(edition, progress.page(in: edition) ?? 1))
        }
    }

    func bindFeatures(_ edition: Magazine, reading id: String? = nil) {
        guard let index = editions.firstIndex(where: { $0.date == edition.date }) else { return }
        let previous = editions[index]
        editions[index] = edition
        search?.update(searchBooks)
        if pendingMatch?.date == edition.date { pendingMatch = nil }
        let restored = progress.relocate(path.positions[edition.date], from: previous, to: edition)
        path.replaceIssue(edition, replacing: previous, restored: restored)
        opening?.replaceIssue(edition, replacing: previous)
        overviewRows.removeValue(forKey: edition.date)
        guard issue.date == edition.date else { return }
        clearSelection(discard: true)
        work?.cancel()
        staged = nil
        requested = nil
        stopInk()
        var reveal: Int?
        if let id, let target = edition.featuredPages[id]?.lowerBound {
            features.dismissDetails()
            clearGuideHover()
            hideTerm()
            path.move(.jump(target))
            reveal = prepareFeatureReveal()
        }
        turns.changeIssue(concealing: reveal)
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
                   trailingSpace: features.trailingSpace,
                   selecting: features.expanded && !turns.inspecting)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.setFillColor(CGColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1))
        ctx.fill(bounds)
        if let backdrop { ctx.paint(backdrop, at: bounds) }
        guard let scene, let displayed else { return }
        if overview != nil { return }
        let old = displayed.geometry
        let new = geometry
        let scale = new.zoom / old.zoom
        let frame = CGRect(x: new.origin.x - old.origin.x * scale, y: new.origin.y - old.origin.y * scale,
                           width: old.size.width * scale, height: old.size.height * scale)
        ctx.paint(scene, at: frame)
    }

    private func openImage(_ plate: Magazine.Plate, side: Int, source: Magazine? = nil) {
        stopInk()
        loading?.cancel()
        let file = (source ?? issue).resource(plate.file)
        loading = Task { [weak self] in
            defer { if !Task.isCancelled { self?.loading = nil } }
            do {
                let (original, paper) = try await Task.detached(priority: .userInitiated) {
                    (try image(file), try image("paper.webp"))
                }.value
                guard !Task.isCancelled, let self, let window, !turns.active else { return }
                let viewer = FigureViewer(plate: plate, side: side, original: original, originalURL: file, paper: paper)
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

    @objc func copyMarkdown(_ sender: Any?) {
        guard interactiveSpread != nil, enlarged == nil else { return }
        selection?.copy(to: .general, markdown: true)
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
        case #selector(personalNotes(_:)):
            item.state = notes.editing ? .on : .off
            return editingAvailable || notes.editing
        case #selector(markPassage(_:)), #selector(annotatePassage(_:)):
            return interactiveSpread != nil && selection?.passage != nil
        case #selector(showReadingSettings(_:)), #selector(openGlossary(_:)): return editingAvailable
        case #selector(findInLibrary(_:)): return search != nil || (canNavigate && overview == nil && pageJump == nil)
        case #selector(selectAll(_:)): return readingText()?.areas.isEmpty == false
        case #selector(copyArticle(_:)): return interactiveSpread != nil
        case #selector(copyMarkdown(_:)): return enlarged == nil && interactiveSpread != nil && highlight.path != nil
        case #selector(copy(_:)):
            item.title = enlarged == nil ? "复制" : "复制原图"
            return enlarged != nil || (interactiveSpread != nil && highlight.path != nil)
        case #selector(zoomIn(_:)): return (enlarged?.zoom ?? 6) < 6
        case #selector(zoomOut(_:)), #selector(resetZoom(_:)): return (enlarged?.zoom ?? 1) > 1
        case #selector(toggleTurnPanel(_:)): return enlarged == nil && overview == nil && pageJump == nil && search == nil
        case #selector(toggleOverview(_:)):
            item.state = overview == nil ? .off : .on
            return canNavigate && pageJump == nil
        case #selector(promptForPage(_:)): return canNavigate && overview?.previewing != true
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
        if let passageMenu { return passageMenu.performKeyEquivalent(with: event) }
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
        scene != nil && !notes.editing && window?.attachedSheet == nil && search == nil && enlarged == nil && !turns.inspecting && overview?.closing != true && !revealingPage && opening == nil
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
        clearGuideHover(animated: true)
        features.track(nil)
        hovered = nil
    }

    override func mouseMoved(with event: NSEvent) {
        guard passageMenu == nil else { return }
        let p = convert(event.locationInWindow, from: nil)
        features.track(p)
        trackTerm(p)
        trackGuide(p)
        hovered = footer.frame.contains(p) ? nav.controls().first { $0.0.contains(p) }?.1 : nil
    }

    private func trackGuide(_ point: CGPoint) {
        guard let spread = interactiveSpread, let publication = issue.publication as? TypesetPages,
              !notes.showingTools, press == nil, termCard == nil else { clearGuideHover(); return }
        let geo = geometry
        let pos = geo.position(point)
        let side = pos.x >= 728 ? 1 : 0
        let page = spread + side
        let inset: CGFloat = side == 0 ? 36 : 64
        let local = CGPoint(x: pos.x - CGFloat(side * 728) - inset, y: pos.y)
        guard let frames = publication.guideLinks(on: page).first(where: { line in line.contains { $0.contains(local) } }) else {
            clearGuideHover(animated: true)
            return
        }
        if guideHover?.page == page && guideHover?.frames == frames { return }
        clearGuideHover(animated: true)
        let scale = geo.zoom * (window?.backingScaleFactor ?? 2)
        let layers = frames.map { rect in
            let layer = CALayer()
            layer.frame = geo.rect(rect.offsetBy(dx: inset, dy: 0), side: side)
            layer.contents = publication.guideInk(page: page, rect: rect, scale: scale)
            if !publication.isIndex(page) {
                layer.mask = CALayer()
                layer.mask?.backgroundColor = NSColor.black.cgColor
            }
            overlay.layer?.addSublayer(layer)
            return layer
        }
        guideHover = (page, frames, layers)
        animateGuide(layers, showing: true)
    }

    private func clearGuideHover(animated: Bool = false) {
        guard let hover = guideHover else { return }
        guideHover = nil
        if animated { animateGuide(hover.layers, showing: false) }
        else { hover.layers.forEach { $0.removeFromSuperlayer() } }
    }

    private func animateGuide(_ layers: [CALayer], showing: Bool) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if !showing { CATransaction.setCompletionBlock { layers.forEach { $0.removeFromSuperlayer() } } }
        for layer in layers {
            guard let mask = layer.mask else {
                let fade = CABasicAnimation(keyPath: "opacity")
                fade.fromValue = showing ? 0 : (layer.presentation()?.opacity ?? 0)
                layer.opacity = showing ? 1 : 0
                fade.toValue = layer.opacity
                fade.duration = showing ? 0.16 : 0.22
                fade.timingFunction = CAMediaTimingFunction(name: .easeOut)
                if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                    layer.add(fade, forKey: "ink")
                }
                continue
            }
            let height = layer.bounds.height
            let reveal = CABasicAnimation(keyPath: "bounds.size.height")
            reveal.fromValue = showing ? 0 : (mask.presentation()?.bounds.height ?? height)
            reveal.toValue = showing ? height : 0
            reveal.duration = 0.4
            reveal.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.7, 0.2, 1)
            mask.anchorPoint = CGPoint(x: 0, y: 1)
            mask.position = CGPoint(x: 0, y: height)
            mask.bounds = CGRect(x: 0, y: 0, width: layer.bounds.width, height: showing ? height : 0)
            if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                mask.add(reveal, forKey: "ink")
            }
        }
        CATransaction.commit()
    }

    private func target(at position: CGPoint) -> TypesetPages.Target? {
        guard let spread = interactiveSpread, let publication = issue.publication as? TypesetPages else { return nil }
        let side = position.x >= 728 ? 1 : 0
        let point = CGPoint(x: position.x - CGFloat(side * 728), y: position.y)
        return publication.targets(on: spread + side).first { $0.frame.contains(point) }
    }

    private func hideTerm() {
        termTask?.cancel()
        termTask = nil
        termAnchor = nil
        termCard?.removeFromSuperview()
        termCard = nil
    }

    private func trackTerm(_ p: CGPoint) {
        if let termCard, termCard.frame.insetBy(dx: 0, dy: -11).contains(p) { return }
        let position = geometry.position(p)
        guard !notes.showingTools, press == nil, let target = target(at: position), case .term(let link) = target.action else {
            hideTerm()
            return
        }
        let anchor = geometry.rect(target.frame, side: position.x >= 728 ? 1 : 0)
        if anchor == termAnchor { return }
        hideTerm()
        termAnchor = anchor
        termTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(280))
            guard !Task.isCancelled, let self, interactiveSpread != nil, window?.isKeyWindow == true else { return }
            let current = (try? glossary?.resolve(link)) ?? link
            let card = TermCard(current.entry, context: current.context, anchor: anchor, bounds: bounds)
            card.onOpen = { [weak self] in self?.presentGlossary(term: current.term) }
            termCard = card
            addSubview(card)
        }
    }

    func view(_ view: NSView, stringForToolTip tag: NSView.ToolTipTag, point: NSPoint,
              userData data: UnsafeMutableRawPointer?) -> String {
        switch nav.controls().first(where: { $0.0.contains(point) })?.1 {
        case .contents: return overview?.previewing == true ? "回到正在读的文章 (Esc)" : "版面总览 (G)"
        case .fullscreen: return "切换全屏 (F)"
        case .jump: return "前往页码 (⌘G)"
        case .back: return "返回上次阅读位置 (⌫)"
        default: return ""
        }
    }

    private func prepareNavigation() {
        clearGuideHover()
        notes.hideTools()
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
                             row: overviewRows[issue.date], editions: editions, positions: path.positions)
        sheet.onSelect = { [weak self] target, n in self?.navigate(.open(target, n)) }
        sheet.onZoom = { [weak self, weak sheet] plate, rect in
            guard let self, let sheet else { return }
            let box = convert(rect, from: nil)
            let frame = CGRect(origin: geometry.position(box.origin), size: CGSize(width: box.width / geometry.zoom,
                                                                                height: box.height / geometry.zoom))
            let source = Magazine.Plate(file: plate.file, frame: frame, label: plate.label, caption: plate.caption)
            openImage(source, side: 0, source: sheet.issue)
        }
        sheet.onDropped = { [weak self] in self?.showDropped() }
        overview = sheet
        notes.isHidden = true
        needsDisplay = true
        addSubview(sheet)
        window?.makeFirstResponder(self)
        sheet.show(over: scene)
        updateFooter()
    }

    private func hideOverview() {
        revealingPage = false
        guard let sheet = overview, !sheet.closing else { return }
        overviewRows[sheet.originalDate] = sheet.originalRow
        sheet.dismiss(to: scene) { [weak self, weak sheet] in
            if let sheet { self?.finishOverview(sheet) }
        }
    }

    private func finishOverview(_ sheet: Overview) {
        guard overview === sheet else { return }
        overview = nil
        needsDisplay = true
        displayIfNeeded()
        sheet.removeFromSuperview()
        notes.isHidden = false
        updateFooter()
    }

    private var searchBooks: [Magazine] {
        [issue] + editions.filter { $0.date != issue.date }
    }

    @objc func personalNotes(_ sender: Any?) {
        if notes.editing { notes.close(); return }
        guard interactiveSpread != nil else { return }
        prepareNavigation()
        let id = (sender as? NSMenuItem)?.representedObject as? String ??
            readingText()?.current(at: nil, right: path.focus > page)
        notes.open(id)
    }

    @objc func markPassage(_ sender: Any?) {
        guard let passage = readingText()?.passage else { return }
        notes.mark(passage)
    }

    @objc func annotatePassage(_ sender: Any?) {
        guard let passage = readingText()?.passage else { return }
        prepareNavigation()
        notes.open(passage.article, passage: passage)
    }

    @objc func openGlossary(_ sender: Any?) {
        let query = (sender as? NSMenuItem)?.representedObject as? String ?? ""
        presentGlossary(query: query)
    }

    private func presentGlossary(term: String? = nil, query: String = "") {
        guard editingAvailable, let window, let glossary else { return }
        prepareNavigation()
        do {
            try GlossaryPanel.present(in: window, store: glossary, books: editions, term: term, query: query) { [weak self] ref in
                guard let self else { return }
                self.window?.makeFirstResponder(self)
                guard let ref, let book = self.editions.first(where: { $0.date == ref.date }) else { return }
                guard book.source?.papers.contains(where: { $0.reference == ref.paper && $0.revision == ref.revision }) == true else { return }
                self.navigate(.open(book, ref.page))
            }
        } catch { NSApp.presentError(error) }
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
        guard let match, let book = searchBooks.first(where: { $0.date == match.date }) else { return }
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
        guard canNavigate, overview?.previewing != true else { return }
        if let pageJump { pageJump.focus(); return }
        prepareNavigation()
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
        if let overview, overview.closing { finishOverview(overview) }
        guard canNavigate, pageJump == nil else { return }
        pendingMatch = nil
        clearGuideHover()
        hideTerm()
        features.dismissDetails()
        let from = page
        defer { features.sync() }
        var next = path
        next.move(move)
        if next.spread != page || !next.issue.sameLayout(as: issue) {
            clearSelection(discard: true)
            stopInk()
            turns.uncover()
        }
        clearImage()
        if !next.issue.sameLayout(as: issue) {
            overviewRows.removeValue(forKey: next.issue.date)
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
        if from != page, let reveal = prepareFeatureReveal() {
            turns.changeIssue(concealing: reveal)
        }
        if from == page { rememberPosition() }
        updateFooter()
        if requested?.page != page {
            work?.cancel()
            requested = displayed
            staged = nil
        }
        if overview != nil {
            if from != page { turns.discardSurface() }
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
        if pageJump != nil || search != nil || notes.editing { return }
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
        if let overview, !overview.closing { overview.handle(event); return }
        switch event.keyCode {
        case 123, 116: navigate(.turn(page - 2))
        case 124, 121: navigate(.turn(page + 2))
        case 115: navigate(.jump(1))
        case 119: navigate(.jump(issue.pages))
        default: super.keyDown(with: event)
        }
    }

    override func cancelOperation(_ sender: Any?) {
        if notes.editing { notes.close(); return }
        if notes.showingTools { clearSelection(); return }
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
        guard scene != nil, enlarged == nil, pageJump == nil, opening == nil, search == nil else { return }
        let geo = geometry
        for (frame, destination) in nav.controls() {
            addCursorRect(frame, cursor: .pointingHand)
            if [.contents, .fullscreen, .jump, .back].contains(destination) {
                addToolTip(frame, owner: self, userData: nil)
            }
        }
        guard overview == nil, !notes.editing else { return }
        if let selection = readingText() {
            for run in selection.runs {
                for box in run.frames { addCursorRect(geo.rect(box, side: 0), cursor: .iBeam) }
            }
        }
        for offset in 0...1 {
            let n = (displayed?.page ?? page) + offset
            if let publication = issue.publication as? TypesetPages {
                for target in publication.targets(on: n) {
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
        guard scene != nil else { return }
        clearGuideHover()
        guard enlarged == nil, pageJump == nil, opening == nil, search == nil else { return }
        let p = convert(event.locationInWindow, from: nil)
        hideTerm()
        notes.hideTools()
        if notes.editing {
            if !notes.containsPaper(event) { notes.close() }
            return
        }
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
            if !dismissed, pos.y < 0, !presentation.isFullScreen {
                window?.performDrag(with: event)
            }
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
        }
    }

    private func readingText() -> ReadingSelection? {
        guard let spread = interactiveSpread, let publication = issue.publication as? TypesetPages else { return nil }
        if selection == nil {
            selection = publication.readingSelection(on: spread)
            notes.display(selection, in: issue)
        }
        return selection
    }

    private func clearSelection(discard: Bool = false) {
        press = nil
        notes.hideTools()
        selection?.clear()
        if discard {
            hideTerm()
            selection = nil
            notes.display(nil, in: issue)
        }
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
        if highlight.path != nil {
            notes.offerTools()
            return
        }
        guard !press.dragged, hypot(p.x - press.origin.x, p.y - press.origin.y) < 3 else { return }
        if notes.tap(at: geometry.position(p)) { return }
        if let link = press.link { navigate(.jump(link)) }
        else if let action = press.action, target(at: geometry.position(p))?.action == action {
            switch action {
            case .paper(let url): NSWorkspace.shared.open(url)
            case .translate(let id): features.translate(id)
            case .term(let link): presentGlossary(term: link.term)
            }
        }
    }

    func showPassageMenu(for event: NSEvent) -> Bool {
        let p = convert(event.locationInWindow, from: nil)
        guard p.y >= geometry.origin.y, p.y < footer.frame.minY, let selection = readingText() else { return false }
        let position = geometry.position(p)
        let hasSelection = !selection.rects.isEmpty
        let article = hasSelection ? selection.current(at: position, right: position.x >= 728) : selection.article(at: position)
        let menu = NSMenu()
        func item(_ title: String, _ symbol: String, _ action: Selector, key: String = "", value: String? = nil) {
            let entry = menu.addItem(withTitle: title, action: action, keyEquivalent: key)
            entry.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
            entry.target = self
            entry.representedObject = value
        }
        if hasSelection {
            if let passage = selection.passage {
                item("高亮", "highlighter", #selector(markPassage(_:)))
                let annotated = notes.hasAnnotation(passage)
                item(annotated ? "编辑批注…" : "批注…", annotated ? "pencil.circle.fill" : "pencil",
                     #selector(annotatePassage(_:)))
                menu.addItem(.separator())
            }
            item("复制", "doc.on.doc", #selector(copy(_:)), key: "c")
            item("复制 Markdown", "text.badge.plus", #selector(copyMarkdown(_:)), key: "C")
            item("在词典中查询", "book", #selector(openGlossary(_:)), value: selection.text)
        }
        if let article {
            if !menu.items.isEmpty { menu.addItem(.separator()) }
            item("个人笔记…", "note.text", #selector(personalNotes(_:)), key: "n", value: article)
            item("复制全文", "doc.on.doc", #selector(copyArticle(_:)), value: article)
        }
        guard !menu.items.isEmpty else { return false }
        press = nil
        hideTerm()
        notes.hideTools()
        passageMenu?.dismiss()
        let panel = PassageMenu(menu, at: p, frame: bounds)
        passageMenu = panel
        addSubview(panel)
        window?.makeFirstResponder(panel)
        return true
    }
}
