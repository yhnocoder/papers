import AppKit

@MainActor
final class FeatureTools {
    unowned let reader: Reader
    private var publishing = [String: Task<Void, Never>]()
    private var waitingFor = [String: String]()
    private var drafts = [String: FeatureDraft]()
    private var marks = [TitleMark]()
    private var states = [String: FeatureBarState]()
    private var state: FeatureBarState {
        get { states[reader.issue.date] ?? FeatureBarState() }
        set { states[reader.issue.date] = newValue }
    }
    private var bar: FeatureBar?
    private var tray: FeatureTray?
    private var progressTask: Task<Void, Never>?
    private var dock: FeatureDock?
    private var slips: [ProofSlip] { reader.subviews.compactMap { $0 as? ProofSlip } }
    private var pending = [String: Magazine]()
    private var currentDate: String?
    private var point: CGPoint?
    private var marked = Set<String>()

    init(reader: Reader) { self.reader = reader }

    private var draft: FeatureDraft { draft(for: reader.issue) }

    func resume(_ issues: [Magazine]) {
        for issue in issues where reader.archive?[issue.date].generating == true {
            _ = draft(for: issue)
        }
    }

    private func draft(for issue: Magazine) -> FeatureDraft {
        let date = issue.date
        if let draft = drafts[date] { return draft }
        let draft = FeatureDraft(issue, record: reader.archive?[date] ?? FeatureRecord())
        drafts[date] = draft
        var bound = issue.insert?.proofs.compactMap(\.article.id) ?? []
        draft.onChange = { [weak self, weak draft] in
            guard let self, let draft else { return }
            reader.archive?[date] = draft.record
            if bound != draft.record.completed {
                bound = draft.record.completed
                publish(draft)
            }
            if reader.issue.date == date { update() } else { sync() }
        }
        draft.onPrint = { [weak self] article, number, image in
            guard let self, reader.issue.date == date, tray == nil, reader.showsEditingTools else { return }
            let slip = ProofSlip(article, number: number, picture: image)
            reader.addSubview(slip)
            position()
        }
        draft.resume()
        return draft
    }

    private func publish(_ draft: FeatureDraft) {
        let date = draft.original.date
        publishing.removeValue(forKey: date)?.cancel()
        pending[date] = nil
        guard draft.ready, let publication = draft.original.publication else {
            pending[date] = draft.edition() ?? draft.original
            waitingFor[date] = nil
            return
        }
        let insert = FeaturedInsert(in: draft.original, proofs: draft.proofs)
        publishing[date] = Task { [weak self] in
            do {
                let edition = try await Self.reflow(publication, insert)
                guard let self, !Task.isCancelled else { return }
                publishing[date] = nil
                pending[date] = edition
                sync()
            } catch {
                guard let self, !Task.isCancelled else { return }
                publishing[date] = nil
                waitingFor[date] = nil
                reader.presentError(error)
            }
        }
    }

    @concurrent private static func reflow(_ publication: any NativePublication, _ insert: FeaturedInsert) async throws -> Magazine {
        try publication.publishing(insert)
    }

    var hasPicks: Bool { !draft.selected.isEmpty }
    var expanded: Bool { state.group != nil }
    var trailingSpace: CGFloat { dock.map { $0.frame.width + 23 } ?? 0 }

    func ribbons(on page: Int) -> [CGPoint] {
        let selected = draft.selected
        guard !selected.isEmpty else { return [] }
        return reader.issue.articles.compactMap { article in
            guard article.page == page, let id = article.id, selected.contains(id), let note = article.note else { return nil }
            return TitleTarget.anchor(at: note.heading)
        }
    }

    func track(_ point: CGPoint?) {
        self.point = point
        for mark in marks { mark.track(point) }
    }

    func sync() {
        if !pending.isEmpty, reader.editingAvailable, !reader.inLiveResize {
            let editions = pending.values
            pending.removeAll()
            for edition in editions {
                reader.bindFeatures(edition)
                if let id = waitingFor.removeValue(forKey: edition.date), reader.issue.date == edition.date {
                    reader.readFeatures(id)
                }
            }
        }
        if reader.issue.date != currentDate {
            dismissDetails()
            currentDate = reader.issue.date
            marked = draft.selected
            hideSlips()
            update()
            return
        }
        let hidden = !reader.showsEditingTools
        reader.footer.fit(reader.nav, showingTools: !hidden)
        tray?.isHidden = hidden
        for slip in slips { slip.isHidden = hidden }
        position()
        placeMarks()
    }

    private func position() {
        let size = reader.bounds.size
        if let dock {
            for (index, slip) in slips.reversed().enumerated() {
                let x = min(size.width - slip.frame.width - 26, max(24, dock.frame.midX - slip.frame.width * 0.67))
                slip.setFrameOrigin(CGPoint(x: x - CGFloat(index) * 21,
                                            y: size.height - 52 - slip.frame.height - CGFloat(index) * 8))
            }
        }
        tray?.fit(reader.geometry)
    }

    private func update() {
        let changed = draft.selected.symmetricDifference(marked)
        if !changed.isEmpty {
            marked = draft.selected
            let dirty = Set(reader.issue.articles.compactMap { article -> Int? in
                guard let id = article.id, article.note != nil, changed.contains(id) else { return nil }
                return article.page
            })
            reader.markedPagesChanged(dirty)
        }
        if !draft.generating { hideSlips() }
        state.update(draft.groups)
        renderFooter()
    }

    private func renderFooter() {
        bar = nil
        dock = nil
        if hasPicks {
            let control = FeatureDock(draft, expanded: expanded,
                                      toggle: { [weak self] in self?.toggle() }, read: { [weak self] in self?.read() })
            dock = control
        }
        if let group = state.group {
            let strip = FeatureBar(draft, group: group, tools: self)
            bar = strip
            tray?.update(group)
            strip.showingList = tray != nil
        } else {
            dismissDetails()
        }
        trackProgress()
        reader.footer.install(bar: bar, dock: dock, nav: reader.nav, showingTools: reader.showsEditingTools)
        reader.window?.invalidateCursorRects(for: reader)
        sync()
    }

    private func trackProgress() {
        progressTask?.cancel()
        guard draft.generating, !expanded || state.group == .active else { return }
        let jobs = draft.record.batch.compactMap(\.interval)
        guard let end = jobs.map(\.end).max() else { return }
        let interval = max(1, (jobs.map(\.duration).min() ?? 60) / (expanded ? 42 : 120))
        progressTask = Task { [weak self] in
            while Date() < end {
                do { try await Task.sleep(for: .seconds(interval), tolerance: .milliseconds(200)) }
                catch { return }
                guard let self else { return }
                if reader.showsEditingTools {
                    if let bar {
                        bar.needsDisplay = true
                        tray?.redrawProgress()
                    } else { dock?.needsDisplay = true }
                }
            }
        }
    }

    private func placeMarks() {
        let targets = reader.interactiveSpread.map {
            TitleTarget.visible(in: reader.issue, spread: $0, geometry: reader.geometry)
        } ?? []
        if marks.map(\.article) != targets {
            for mark in marks { mark.removeFromSuperview() }
            marks = targets.map { target in
                let mark = TitleMark(target, picked: marked.contains(target.id))
                mark.target = self
                mark.action = #selector(selectArticle(_:))
                reader.addSubview(mark)
                mark.track(point)
                return mark
            }
        } else {
            for mark in marks { mark.pick(marked.contains(mark.article.id)) }
        }
    }

    @objc private func selectArticle(_ sender: TitleMark) {
        guard reader.interactiveSpread != nil else { return }
        let id = sender.article.id
        if let group = draft.group(of: id), group != .candidates {
            select(group)
            if tray == nil { toggleDetails() }
        } else {
            dismissDetails()
            if expanded { state.select(.candidates) }
            draft.toggle(id)
        }
        reader.restoreFocus()
    }

    private func hideSlips() {
        for slip in slips { slip.removeFromSuperview() }
    }

    func toggle() {
        guard hasPicks, reader.showsEditingTools else { return }
        state.toggle()
        renderFooter()
        reader.restoreFocus()
    }

    func select(_ group: FeatureDraft.Group) {
        guard group != state.group, draft.groups.contains(group) else { return }
        state.select(group)
        renderFooter()
        reader.restoreFocus()
    }

    func toggleDetails() {
        if dismissDetails() { return }
        guard let group = state.group, reader.editingAvailable else { return }
        hideSlips()
        let panel = FeatureTray(draft, group: group, tools: self)
        tray = panel
        bar?.showingList = true
        reader.addSubview(panel)
        position()
        panel.enter()
        reader.restoreFocus()
    }

    @discardableResult
    func dismissDetails() -> Bool {
        guard let tray else { return false }
        self.tray = nil
        bar?.showingList = false
        tray.removeFromSuperview()
        return true
    }

    func escape() {
        if !dismissDetails() { toggle() }
    }

    func jump(_ id: String) {
        guard reader.editingAvailable else { return }
        if draft.group(of: id) == .completed { read(id) }
        else { reader.visitArticle(id) }
        reader.restoreFocus()
    }

    func perform(_ group: FeatureDraft.Group) {
        guard group == state.group, reader.editingAvailable else { return }
        dismissDetails()
        switch group {
        case .candidates:
            reader.prepareInk()
            draft.generate()
        case .active: draft.cancel()
        case .completed: read()
        }
        reader.restoreFocus()
    }

    private func read(_ id: String? = nil) {
        guard reader.editingAvailable, draft.ready else { return }
        let firstNew = draft.record.completed.first { draft.record.unread.contains($0) }
        let target = id ?? firstNew ?? draft.record.completed.first
        if publishing[reader.issue.date] != nil || pending[reader.issue.date] != nil {
            waitingFor[reader.issue.date] = target
            sync()
        } else { reader.readFeatures(target) }
    }

    func shouldReveal(_ page: Int) -> Bool {
        guard page == reader.issue.sections["Featured"],
              let id = reader.issue.featuredID(on: page) else { return false }
        return draft.record.unread.contains(id)
    }

    func didPresent(_ page: Int) {
        let unread = draft.record.unread
        guard !unread.isEmpty else { return }
        for visible in page...page + 1 {
            if let id = reader.issue.featuredID(on: visible), unread.contains(id) {
                draft.markRead()
                return
            }
        }
    }

    func discard(_ date: String) {
        publishing.removeValue(forKey: date)?.cancel()
        drafts.removeValue(forKey: date)?.suspend()
        pending[date] = nil
        states[date] = nil
        waitingFor.removeValue(forKey: date)
        if currentDate == date { currentDate = nil }
    }

    func stop() {
        progressTask?.cancel()
        for task in publishing.values { task.cancel() }
        for draft in drafts.values { draft.suspend() }
        hideSlips()
    }
}
