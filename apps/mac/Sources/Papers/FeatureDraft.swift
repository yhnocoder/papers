import AppKit

struct FeatureBarState {
    typealias Group = FeatureDraft.Group
    private var groups: [Group] = []
    private(set) var group: Group?

    mutating func update(_ available: [Group]) {
        let hadQueue = groups.contains { $0 != .completed }
        let hasQueue = available.contains { $0 != .completed }
        let firstCandidate = !groups.contains(.candidates) && available.contains(.candidates)
        groups = available
        if hasQueue != hadQueue {
            group = hasQueue ? groups.first : nil
        } else if let group, firstCandidate || !groups.contains(group) {
            self.group = groups.first
        }
    }

    mutating func toggle() {
        group = group == nil ? groups.first : nil
    }

    mutating func select(_ item: Group) {
        if groups.contains(item) { group = item }
    }
}

@MainActor
final class FeatureDraft {
    enum Group: String, CaseIterable {
        case candidates = "待重试"
        case active = "处理中"
        case completed = "已发布"
    }

    typealias Command = @MainActor ([String], FeatureProgress) async throws -> String

    var original: Magazine
    private(set) var record: FeatureRecord
    private let run: Command
    private let grace: Duration
    private var tasks = [String: Task<Void, Never>]()
    struct Countdown {
        let id: String
        let deadline: ContinuousClock.Instant
        let duration: Duration

        var remaining: Double { max(0, ContinuousClock.now.duration(to: deadline) / .seconds(1)) }
    }

    private var delayed = [String: Countdown]()
    var countdown: Countdown? { record.batch.last(where: { delayed[$0] != nil }).flatMap { delayed[$0] } }
    private var publisher: Task<Void, Never>?
    private var printing: Task<Void, Never>?
    private var translations = [String: Task<Void, Never>]()
    private var progress = [String: FeatureProgress]()
    private var release: FeatureProgress?
    var onProgress: (() -> Void)?
    var runningCount: Int { tasks.count + translations.count }
    var busy: Bool { runningCount > 0 || publishing }

    func detail(_ id: String) -> String {
        if delayed[id] != nil { return "即将生成，可撤销" }
        if let job = progress[id] { return job.detail }
        if paused { return "待重新发布" }
        if let release, publishingIDs.contains(id) { return release.publication }
        return "已就绪，等待同批稿件"
    }

    private var publishingIDs = Set<String>()
    var onChange: (() -> Void)?
    var onReload: (() -> Void)?
    var onError: ((Error) -> Void)?
    var onPrint: ((Magazine.Article, Int, CGImage?) -> Void)?

    init(_ issue: Magazine, record: FeatureRecord, grace: Duration = .seconds(5), run: @escaping Command) {
        original = issue
        self.record = record
        self.record.reconcile(issue)
        self.grace = grace
        self.run = run
    }

    var editable: Bool { record.baseRevision != nil }
    var generating: Bool { record.generating }
    var publishing: Bool { publisher != nil }
    var translating: Bool { !translations.isEmpty }
    var ready: Bool { !record.completed.isEmpty }
    var remaining: Int { record.candidates.count }
    var selected: Set<String> { Set(record.selected) }
    var counter: String { "\(record.batch.count - record.active.count)/\(record.batch.count)" }
    var paused: Bool { record.needsRetry && record.active.isEmpty }
    var status: String {
        if paused { return "待发布" }
        if record.active.isEmpty { return release?.publication ?? "发布中" }
        if record.active.allSatisfy({ delayed[$0] != nil }) { return "即将生成" }
        if record.active.count == 1, let id = record.active.first, let job = progress[id] {
            let stage = job.stage
            return "\(stage) \(counter)"
        }
        return "生成深读 \(counter)"
    }

    func ids(_ group: Group) -> [String] {
        switch group {
        case .candidates: record.candidates
        case .active: record.batch + record.removals
        case .completed: record.completed.filter { !record.removals.contains($0) }
        }
    }

    var groups: [Group] { Group.allCases.filter { !ids($0).isEmpty } }
    func group(of id: String) -> Group? { Group.allCases.first { ids($0).contains(id) } }
    func articles(in group: Group) -> [Magazine.Article] {
        ids(group).compactMap { id in original.articles.first { $0.id == id } }
    }

    func canUndo(_ id: String) -> Bool {
        delayed[id] != nil || record.candidates.contains(id) || (paused && ids(.active).contains(id))
    }

    func toggle(_ id: String) {
        guard editable else { return }
        if canUndo(id) {
            tasks.removeValue(forKey: id)?.cancel()
            delayed[id] = nil
            record.forget(id)
        } else if !selected.contains(id) {
            enqueue(id, delay: grace)
        }
        changed()
    }

    func removeCompleted(_ id: String) {
        guard editable, !generating, let paper = original.source?.papers.first(where: { $0.id == id }) else { return }
        record.restore(id, version: paper.version)
        changed()
    }

    func generate() {
        guard editable else { return }
        for id in record.candidates { enqueue(id, delay: .zero) }
        changed()
    }

    func retryPublication() {
        guard paused else { return }
        record.needsRetry = false
        changed()
    }

    func resume() {
        guard editable else { return }
        for id in record.active where tasks[id] == nil { start(id, delay: .zero) }
        publishIfIdle()
    }

    private func enqueue(_ id: String, delay: Duration) {
        guard let version = original.articles.first(where: { $0.id == id })?.note?.version else {
            onError?(MagazineError("找不到 \(id) 的论文版本"))
            return
        }
        record.enqueue(id, version: version)
        start(id, delay: delay)
    }

    private func start(_ id: String, delay: Duration) {
        let deadline = ContinuousClock.now + delay
        if delay > .zero { delayed[id] = Countdown(id: id, deadline: deadline, duration: delay) }
        tasks[id] = Task { [weak self, run, record] in
            do {
                if delay > .zero { try await Task.sleep(until: deadline, clock: .continuous) }
                try Task.checkCancellation()
                let job = FeatureProgress()
                job.changed = { [weak self] in self?.onProgress?() }
                self?.progress[id] = job
                self?.began(id)
                let path = try await run(["papers", "feature", record.reference(id)], job)
                guard let self, !Task.isCancelled else { return }
                let revision = URL(filePath: path).lastPathComponent
                guard revision.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw MagazineError("\(id) 缺少稿件版本") }
                tasks[id] = nil
                progress[id] = nil
                self.record.written(id, revision: revision)
                changed()
            } catch {
                guard let self, !Task.isCancelled else { return }
                tasks[id] = nil
                progress[id] = nil
                self.record.retry(id)
                changed()
                onError?(error)
            }
        }
    }

    private func began(_ id: String) {
        delayed[id] = nil
        if onPrint != nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            printSlip(for: id)
        }
        onChange?()
    }

    private func changed() {
        publishIfIdle()
        onChange?()
    }

    private func publishIfIdle() {
        guard editable, generating, !record.needsRetry, record.active.isEmpty, publisher == nil else { return }
        let snapshot = record
        let date = original.date
        let publication = FeatureProgress()
        publication.changed = { [weak self] in self?.onProgress?() }
        release = publication
        publishingIDs = Set(snapshot.batch + snapshot.removals)
        publisher = Task { [weak self, run] in
            do {
                try Task.checkCancellation()
                let revision = try await run(snapshot.publication(for: date), publication)
                guard let self, !Task.isCancelled else { return }
                guard revision.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw MagazineError("缺少发布版本") }
                release = nil
                publisher = nil
                record.published(snapshot, revision: revision)
                onReload?()
                changed()
            } catch {
                guard let self, !Task.isCancelled else { return }
                release = nil
                publisher = nil
                record.needsRetry = true
                onChange?()
                onError?(MagazineError("Featured 未确认发布，已保留稿件。\(error.localizedDescription)"))
            }
        }
    }

    func translate(_ id: String) {
        guard translations[id] == nil, let paper = original.source?.papers.first(where: { $0.id == id }) else { return }
        translations[id] = Task { [weak self, run] in
            defer {
                if !Task.isCancelled {
                    self?.translations[id] = nil
                    self?.onChange?()
                }
            }
            do {
                _ = try await run(["papers", "translate", paper.reference], FeatureProgress())
                if !Task.isCancelled { self?.onReload?() }
            } catch {
                if !Task.isCancelled { self?.onError?(error) }
            }
        }
        onChange?()
    }

    private func printSlip(for id: String) {
        guard let article = original.articles.first(where: { $0.id == id }),
              let index = record.selected.firstIndex(of: id) else { return }
        let file = article.figure.map { original.resource($0) }
        printing?.cancel()
        printing = Task { [weak self] in
            let thumb = await Task.detached(priority: .userInitiated) {
                file.flatMap { try? image($0, limit: 320) }
            }.value
            guard let self, !Task.isCancelled, tasks[id] != nil else { return }
            onPrint?(article, index + 1, thumb)
        }
    }

    func stopForExit() -> [Task<Void, Never>] {
        let jobs = Array(tasks.values) + Array(translations.values) + [publisher].compactMap { $0 }
        suspend()
        for id in record.active { record.retry(id) }
        if record.generating { record.needsRetry = true }
        return jobs
    }

    func suspend() {
        printing?.cancel()
        printing = nil
        for task in tasks.values { task.cancel() }
        progress.removeAll()
        release = nil
        tasks.removeAll()
        for task in translations.values { task.cancel() }
        translations.removeAll()
        publisher?.cancel()
        publisher = nil
        delayed.removeAll()
    }

    func cancel() {
        for id in record.active {
            delayed[id] = nil
            tasks.removeValue(forKey: id)?.cancel()
            progress[id] = nil
            record.retry(id)
        }
        printing?.cancel()
        changed()
    }

    func markRead(_ ids: Set<String>) {
        guard !record.unread.isDisjoint(with: ids) else { return }
        record.markRead(ids)
        onChange?()
    }
}
