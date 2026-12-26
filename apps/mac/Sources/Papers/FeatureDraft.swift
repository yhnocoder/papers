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
        case candidates = "待生成"
        case active = "生成中"
        case completed = "已完成"
    }

    let original: Magazine
    private let articles: [String: Magazine.Article]
    private let plates: [Magazine.Plate]
    private(set) var record: FeatureRecord
    private var layouts = [String: FeatureProof]()
    private var tasks = [String: Task<Void, Never>]()
    private var printing: Task<Void, Never>?
    var onChange: (() -> Void)?
    var onPrint: ((Magazine.Article, Int, CGImage?) -> Void)?

    init(_ issue: Magazine, record: FeatureRecord = FeatureRecord()) {
        original = issue.original
        plates = original.plates.values.flatMap { $0 }
        var notes = [String: Magazine.Article]()
        for article in original.articles where article.note != nil {
            if let id = article.id { notes[id] = article }
        }
        articles = notes
        self.record = record
        self.record.retain(Set(notes.keys))
        for proof in issue.insert?.proofs ?? [] {
            if let id = proof.article.id { layouts[id] = proof }
        }
        for id in self.record.completed where layouts[id] == nil {
            guard let article = articles[id], let note = article.note else { continue }
            layouts[id] = FeatureProof(article: article, note: note, source: picture(for: article))
        }
    }

    var generating: Bool { record.generating }
    var ready: Bool { !record.completed.isEmpty }
    var proofs: [FeatureProof] { record.completed.compactMap { layouts[$0] } }
    var remaining: Int { record.candidates.count }
    var selected: Set<String> { Set(record.selected) }
    var counter: String {
        let count = record.batch.count
        return count == 0 ? "" : "\(count - record.active.count)/\(count)"
    }

    func ids(_ group: Group) -> [String] {
        switch group {
        case .candidates: record.candidates
        case .active: record.active
        case .completed: record.completed
        }
    }

    var groups: [Group] { Group.allCases.filter { !ids($0).isEmpty } }
    func group(of id: String) -> Group? { Group.allCases.first { ids($0).contains(id) } }
    func articles(in group: Group) -> [Magazine.Article] { ids(group).compactMap { articles[$0] } }

    func toggle(_ id: String) {
        guard articles[id] != nil else { return }
        if let index = record.candidates.firstIndex(of: id) {
            record.candidates.remove(at: index)
        } else if !selected.contains(id) {
            record.candidates.append(id)
        } else { return }
        onChange?()
    }

    func removeCompleted(_ id: String) {
        guard !generating, record.completed.contains(id) else { return }
        record.retain(selected.subtracting([id]))
        layouts[id] = nil
        onChange?()
    }

    func generate() {
        guard remaining > 0 else { return }
        let added = record.candidates
        record.confirm()
        onChange?()
        resume()
        if onPrint != nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            printSlips(for: added)
        }
    }

    private func picture(for article: Magazine.Article) -> Magazine.Plate? {
        plates.first { $0.file == article.figure }
    }

    func resume() {
        for job in record.batch where tasks[job.id] == nil {
            let id = job.id
            guard let interval = job.interval, let article = articles[id], let note = article.note else { continue }
            let picture = picture(for: article)
            tasks[id] = Task { [weak self] in
                let remaining = interval.end.timeIntervalSinceNow
                if remaining > 0 {
                    do { try await Task.sleep(for: .seconds(remaining)) }
                    catch { return }
                }
                guard !Task.isCancelled else { return }
                let proof = await Self.prepare(article, note: note, picture: picture)
                guard let self, !Task.isCancelled else { return }
                tasks[id] = nil
                layouts[id] = proof
                record.complete(id)
                onChange?()
            }
        }
    }

    private func printSlips(for ids: [String]) {
        let order = record.selected
        printing?.cancel()
        printing = Task { [weak self] in
            for id in ids.prefix(3) {
                guard let self, !Task.isCancelled, tasks[id] != nil,
                      let article = articles[id], let index = order.firstIndex(of: id) else { return }
                let file = picture(for: article).map { original.resource($0.file) }
                let thumb = await Task.detached(priority: .userInitiated) {
                    file.flatMap { try? image($0, limit: 320) }
                }.value
                guard !Task.isCancelled, tasks[id] != nil else { return }
                onPrint?(article, index + 1, thumb)
            }
        }
    }

    func suspend() {
        printing?.cancel()
        printing = nil
        for task in tasks.values { task.cancel() }
        tasks.removeAll()
    }

    func cancel() {
        suspend()
        record.stop()
        onChange?()
    }

    func markRead() {
        guard !record.unread.isEmpty else { return }
        record.markRead()
        onChange?()
    }

    @concurrent private static func prepare(_ article: Magazine.Article, note: Magazine.Note,
                                            picture: Magazine.Plate?) async -> FeatureProof {
        FeatureProof(article: article, note: note, source: picture)
    }

    var promoted: Set<String> {
        Set(record.completed).subtracting(record.unread)
    }

    func edition() -> Magazine? {
        guard ready else { return nil }
        let insert = FeaturedInsert(in: original, proofs: proofs)
        if let publication = original.publication {
            do { return try publication.publishing(insert, removing: promoted) }
            catch { NSLog("Featured layout failed: %@", String(describing: error)); return nil }
        }
        return insert.publish()
    }
}
