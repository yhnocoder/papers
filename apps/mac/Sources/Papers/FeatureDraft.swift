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

    var original: Magazine
    private let articles: [String: Magazine.Article]
    private let plates: [Magazine.Plate]
    private(set) var record: FeatureRecord
    private var layouts = [String: FeatureProof]()
    private var tasks = [String: Task<String?, Never>]()
    private var reviews = [UUID: Task<Void, Never>]()
    private var translations = [String: Task<Void, Never>]()
    private let job: FeatureJob?
    var onError: ((Error) -> Void)?
    var onProofChange: (() -> Void)?
    private var printing: Task<Void, Never>?
    var onChange: (() -> Void)?
    var onPrint: ((Magazine.Article, Int, CGImage?) -> Void)?

    init(_ issue: Magazine, record: FeatureRecord = FeatureRecord(), root: URL? = nil) {
        job = root.map(FeatureJob.init)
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
            var proof = FeatureProof(article: article, note: note, source: picture(for: article))
            if let root {
                guard let version = note.version, record.versions[id] == version,
                      let content = try? FeatureContent.read("\(id)v\(version)", in: root, revision: record.revisions[id]) else {
                    self.record.retry(id)
                    continue
                }
                self.record.pin(id, revision: content.revision)
                proof.content = content
                proof.translation = .saved(content.reference, in: root)
            }
            layouts[id] = proof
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
        translations.removeValue(forKey: id)?.cancel()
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
        guard let job else { return }
        let selection = record.active.filter { tasks[$0] == nil }
        for id in selection {
            guard let article = articles[id], let note = article.note, let version = note.version else {
                record.retry(id)
                onError?(MagazineError("找不到 \(id) 的论文版本"))
                onChange?()
                continue
            }
            let reference = "\(id)v\(version)"
            let picture = picture(for: article)
            translate(id)
            tasks[id] = Task { [weak self] in
                defer {
                    if !Task.isCancelled {
                        self?.tasks[id] = nil
                        self?.onChange?()
                    }
                }
                do {
                    try await job.run("feature", references: [reference])
                    let content = try FeatureContent.read(reference, in: job.root)
                    var proof = await Self.prepare(article, note: note, picture: picture)
                    guard let self, !Task.isCancelled else { return nil }
                    proof.content = content
                    proof.translation = translations[id] == nil ? .saved(reference, in: job.root) : .working
                    layouts[id] = proof
                    record.complete(id, version: version, revision: content.revision)
                    return id
                } catch {
                    guard let self, !Task.isCancelled else { return nil }
                    record.retry(id)
                    onError?(error)
                    return nil
                }
            }
        }
        let writers = selection.compactMap { tasks[$0] }
        guard !writers.isEmpty else { return }
        let batch = UUID()
        reviews[batch] = Task { [weak self] in
            var finished = [String]()
            for writer in writers {
                if let id = await writer.value { finished.append(id) }
            }
            guard let self, !Task.isCancelled else { return }
            defer { reviews[batch] = nil }
            let references = finished.compactMap { layouts[$0]?.content?.reference }
            guard !references.isEmpty else { return }
            do {
                try await job.run("feature-glossary", references: references)
                var changed = false
                for id in finished {
                    guard let old = layouts[id]?.content else { continue }
                    let content = try FeatureContent.read(old.reference, in: job.root)
                    if content.revision != old.revision || content.contexts != old.contexts || content.terms != old.terms {
                        record.pin(id, revision: content.revision)
                        layouts[id]?.content = content
                        changed = true
                    }
                }
                if changed { onChange?(); onProofChange?() }
            } catch {
                if !Task.isCancelled { onError?(MagazineError("词典整理失败，深读稿仍可阅读。\(error.localizedDescription)")) }
            }
        }
    }

    func translate(_ id: String) {
        guard let job, translations[id] == nil, let version = articles[id]?.note?.version else { return }
        let reference = "\(id)v\(version)"
        if layouts[id] != nil {
            layouts[id]?.translation = .working
            onProofChange?()
        }
        translations[id] = Task { [weak self] in
            do {
                try await job.run("translate", references: [reference])
            } catch {
                if !Task.isCancelled { self?.onError?(MagazineError("中文全译失败，深读稿可独立阅读。\(error.localizedDescription)")) }
            }
            guard let self, !Task.isCancelled else { return }
            translations[id] = nil
            if layouts[id] != nil {
                layouts[id]?.translation = .saved(reference, in: job.root)
                onProofChange?()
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
        for task in translations.values { task.cancel() }
        translations.removeAll()
        for review in reviews.values { review.cancel() }
        reviews.removeAll()
    }

    func cancel() {
        for id in record.active {
            tasks.removeValue(forKey: id)?.cancel()
            translations.removeValue(forKey: id)?.cancel()
        }
        printing?.cancel()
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

    func edition() -> Magazine? {
        guard ready else { return nil }
        let insert = FeaturedInsert(in: original, proofs: proofs)
        if let publication = original.publication {
            do { return try publication.publishing(insert) }
            catch { NSLog("Featured layout failed: %@", String(describing: error)); return nil }
        }
        return insert.publish()
    }
}
