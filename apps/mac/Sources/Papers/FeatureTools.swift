import AppKit

@MainActor
final class FeatureTools {
    unowned let reader: Reader
    private var refreshing = [String: Task<Void, Never>]()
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
        let archive = reader.archive
        let draft = FeatureDraft(issue, record: archive?[date] ?? FeatureRecord()) { [weak archive] arguments, progress in
            guard let archive else { throw MagazineError("本机书库不可用") }
            return try await FeatureJob(root: archive.root).run(arguments, progress: progress)
        }
        drafts[date] = draft
        if draft.editable { archive?[date] = draft.record }
        draft.onChange = { [weak self, weak draft] in
            guard let self, let draft else { return }
            reader.archive?[date] = draft.record
            if reader.issue.date == date { update() } else { sync() }
        }
        draft.onProgress = { [weak self] in
            guard let self, reader.issue.date == date else { return }
            renderFooter()
        }
        draft.onError = { [weak reader] error in reader?.presentError(error) }
        draft.onReload = { [weak self, weak draft] in
            if let draft { self?.reload(draft) }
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

    private func reload(_ draft: FeatureDraft) {
        guard let root = reader.archive?.root else { return }
        let date = draft.original.date
        let spaced = draft.original.spacedParagraphs
        refreshing.removeValue(forKey: date)?.cancel()
        pending[date] = nil
        refreshing[date] = Task { [weak self, weak draft] in
            do {
                let edition = try await Self.load(date, root: root, spaced: spaced)
                guard let self, let draft, !Task.isCancelled else { return }
                refreshing[date] = nil
                guard edition.dayRevision == draft.record.baseRevision else {
                    throw MagazineError("刊期已被其他任务更新，请重新打开本期。")
                }
                pending[date] = edition
                draft.original = edition
                if reader.issue.date == date { update() } else { sync() }
            } catch {
                guard let self, !Task.isCancelled else { return }
                refreshing[date] = nil
                waitingFor[date] = nil
                reader.presentError(error)
            }
        }
    }

    @concurrent private static func load(_ date: String, root: URL, spaced: Bool) async throws -> Magazine {
        let library = Library(folder: root)
        guard let book = try library.installed(only: date).first else { throw MagazineError("无法读取 \(date) 的正式刊物") }
        return try book.typeset(spaced: spaced, cache: library.paginationFolder)
    }

    var hasPicks: Bool { draft.editable && !draft.selected.isEmpty }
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
        if reader.editingAvailable, !reader.inLiveResize {
            for (date, edition) in pending where refreshing[date] == nil {
                if date == reader.issue.date, waitingFor[date] == nil,
                   edition.featuredCount > reader.issue.featuredCount,
                   !draft.record.unread.isEmpty { continue }
                pending[date] = nil
                let target = waitingFor.removeValue(forKey: date)
                reader.bindFeatures(edition, reading: target)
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
        reader.footer.install(bar: bar, dock: dock, nav: reader.nav, showingTools: reader.showsEditingTools)
        reader.window?.invalidateCursorRects(for: reader)
        sync()
    }

    func translate(_ id: String) { draft.translate(id) }

    private func placeMarks() {
        let targets = (draft.editable ? reader.interactiveSpread : nil).map {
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
        if let group = draft.group(of: id), !draft.canUndo(id) {
            select(group)
            if tray == nil { toggleDetails() }
        } else {
            dismissDetails()
            draft.toggle(id)
            if expanded { select(.active) }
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

    func showProgress(_ id: String) {
        if tray == nil { toggleDetails() }
        tray?.reveal(id)
    }

    func jump(_ id: String) {
        guard reader.editingAvailable else { return }
        if draft.group(of: id) == .completed { read(id) }
        else { reader.visitArticle(id) }
        reader.restoreFocus()
    }

    func perform(_ group: FeatureDraft.Group, undo: FeatureDraft.Countdown?) {
        guard group == state.group, reader.editingAvailable else { return }
        if group == .active && draft.publishing && draft.record.active.isEmpty {
            toggleDetails()
            return
        }
        dismissDetails()
        switch group {
        case .candidates: draft.generate()
        case .active:
            if let undo {
                guard draft.countdown?.deadline == undo.deadline, draft.countdown?.id == undo.id else { return }
                draft.toggle(undo.id)
            } else if draft.paused { draft.retryPublication() }
            else if !draft.record.active.isEmpty { draft.cancel() }
        case .completed: read()
        }
        reader.restoreFocus()
    }

    private func read(_ id: String? = nil) {
        guard reader.editingAvailable, draft.ready else { return }
        let firstNew = draft.record.completed.first { draft.record.unread.contains($0) }
        let target = id ?? firstNew ?? draft.record.completed.first
        if reader.issue.dayRevision != draft.record.baseRevision,
           refreshing[reader.issue.date] == nil && pending[reader.issue.date] == nil { reload(draft) }
        if refreshing[reader.issue.date] != nil || pending[reader.issue.date] != nil {
            waitingFor[reader.issue.date] = target
            sync()
        } else { reader.readFeatures(target) }
    }

    func shouldReveal(_ page: Int) -> Bool {
        guard let id = reader.issue.featuredID(on: page),
              reader.issue.featuredPages[id]?.lowerBound == page else { return false }
        return draft.record.unread.contains(id)
    }

    func didPresent(_ page: Int) {
        let visible = Set((page...page + 1).compactMap { reader.issue.featuredID(on: $0) })
        draft.markRead(visible)
    }

    func rebase(_ book: Magazine) {
        guard let draft = drafts[book.date] else { return }
        draft.original = book
        if refreshing[book.date] != nil || pending[book.date] != nil { reload(draft) }
    }

    func discard(_ date: String) {
        refreshing.removeValue(forKey: date)?.cancel()
        drafts.removeValue(forKey: date)?.suspend()
        pending[date] = nil
        states[date] = nil
        waitingFor.removeValue(forKey: date)
        if currentDate == date { currentDate = nil }
    }

    var busy: Bool { drafts.values.contains { $0.busy } }

    func confirmExit() -> [Task<Void, Never>]? {
        guard busy else { return [] }
        let running = drafts.values.reduce(0) { $0 + $1.runningCount }
        let releases = drafts.values.filter { $0.publishing }.count
        let alert = NSAlert()
        alert.messageText = [
            running > 0 ? "仍有 \(running) 篇论文正在生成或翻译" : nil,
            releases > 0 ? "\(releases) 期 Featured 正在发布" : nil
        ].compactMap { $0 }.joined(separator: "，")
        alert.informativeText = "退出将停止任务。已保存的稿件和译文会保留，未完成的任务可在下次打开时重试。"
        alert.addButton(withTitle: "取消退出").keyEquivalent = "\r"
        alert.addButton(withTitle: "停止并退出").hasDestructiveAction = true
        guard alert.runModal() == .alertSecondButtonReturn else { return nil }
        var jobs = [Task<Void, Never>]()
        for (date, draft) in drafts where draft.busy {
            jobs += draft.stopForExit()
            reader.archive?[date] = draft.record
        }
        return jobs
    }

    func stop() {
        for task in refreshing.values { task.cancel() }
        for draft in drafts.values { draft.suspend() }
        hideSlips()
    }
}
