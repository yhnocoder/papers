import Foundation

struct FeatureRecord: Codable, Equatable, Sendable {
    struct Job: Codable, Equatable {
        let id: String
        // A finished paper keeps its place until the whole batch settles.
        var interval: DateInterval?
    }

    var candidates = [String]()
    private var finished = [String]()
    private(set) var batch = [Job]()
    private(set) var unread = Set<String>()

    var active: [String] { batch.compactMap { $0.interval == nil ? nil : $0.id } }
    var completed: [String] { finished + batch.compactMap { $0.interval == nil ? $0.id : nil } }
    var selected: [String] { finished + batch.map(\.id) + candidates }
    var generating: Bool { !batch.isEmpty }

    init() {}

    init(from decoder: Decoder) throws {
        let data = try decoder.container(keyedBy: CodingKeys.self)
        candidates = try data.decode([String].self, forKey: .candidates)
        if data.contains(.batch) {
            finished = try data.decode([String].self, forKey: .finished)
            batch = try data.decode([Job].self, forKey: .batch)
            unread = try data.decode(Set<String>.self, forKey: .unread)
        } else {
            // Older archives tracked a completed prefix and a single running timer.
            enum OldKey: CodingKey { case batches, mockInterval }
            struct OldBatch: Decodable { let papers: [String]; let finished: Int }
            let old = try decoder.container(keyedBy: OldKey.self)
            let groups = try old.decode([OldBatch].self, forKey: .batches)
            var first = try old.decodeIfPresent(DateInterval.self, forKey: .mockInterval)
            let now = Date()
            for group in groups {
                let count = min(group.papers.count, max(0, group.finished))
                finished += group.papers.prefix(count)
                for id in group.papers.dropFirst(count) {
                    let interval = first ?? DateInterval(start: now, duration: Self.mockDuration())
                    batch.append(Job(id: id, interval: interval))
                    first = nil
                }
            }
        }
    }

    static func mockDuration() -> TimeInterval { .random(in: 60...180) }

    mutating func confirm(at now: Date = Date(), duration: () -> TimeInterval = Self.mockDuration) {
        for id in candidates {
            batch.append(Job(id: id, interval: DateInterval(start: now, duration: duration())))
        }
        candidates.removeAll()
    }

    func batchProgress(at now: Date) -> Double? {
        guard generating else { return nil }
        let total = batch.reduce(0.0) { sum, job in
            guard let interval = job.interval, interval.duration > 0 else { return sum + 1 }
            return sum + min(1, max(0, now.timeIntervalSince(interval.start) / interval.duration))
        }
        return total / Double(batch.count)
    }

    mutating func complete(_ id: String) {
        guard let index = batch.firstIndex(where: { $0.id == id && $0.interval != nil }) else { return }
        batch[index].interval = nil
        unread.insert(id)
        settle()
    }

    mutating func finishElapsed(at now: Date) {
        for job in batch {
            if let end = job.interval?.end, end <= now { complete(job.id) }
        }
    }

    mutating func markRead() { unread.removeAll() }

    mutating func stop() {
        candidates = active + candidates
        finished = completed
        batch.removeAll()
    }

    private mutating func settle() {
        if batch.allSatisfy({ $0.interval == nil }) {
            finished += batch.map(\.id)
            batch.removeAll()
        }
    }

    mutating func retain(_ ids: Set<String>) {
        var available = ids
        finished = finished.filter { available.remove($0) != nil }
        batch = batch.filter { available.remove($0.id) != nil }
        candidates = candidates.filter { available.remove($0) != nil }
        unread.formIntersection(completed)
        settle()
    }
}

@MainActor
final class FeatureArchive {
    private let file: URL
    private let writer = DispatchQueue(label: "Papers.FeatureArchive", qos: .utility)
    private var records: [String: FeatureRecord]

    init(file: URL) {
        self.file = file
        records = (try? JSONDecoder().decode([String: FeatureRecord].self, from: Data(contentsOf: file))) ?? [:]
    }

    func restoring(_ editions: [Magazine], at now: Date = Date()) -> [Magazine] {
        var resuming = false
        let restored = editions.map { issue in
            guard var record = records[issue.date] else { return issue }
            if record.generating {
                record.finishElapsed(at: now)
                records[issue.date] = record
                resuming = true
            }
            guard !record.completed.isEmpty else { return issue }
            return FeatureDraft(issue, record: record).edition() ?? issue
        }
        // Persist elapsed jobs and the new deadlines assigned to legacy queued papers.
        if resuming { save() }
        return restored
    }

    subscript(date: String) -> FeatureRecord {
        get { records[date] ?? FeatureRecord() }
        set {
            guard records[date] != newValue else { return }
            records[date] = newValue.selected.isEmpty ? nil : newValue
            save()
        }
    }

    private func save() {
        writer.async { [file, records] in
            do {
                try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
                try JSONEncoder().encode(records).write(to: file, options: .atomic)
            } catch {
                NSLog("无法保存选稿：%@", error.localizedDescription)
            }
        }
    }

    func flush() { writer.sync {} }
}
