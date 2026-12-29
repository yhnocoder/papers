import Foundation

struct FeatureRecord: Codable, Equatable, Sendable {
    var candidates = [String]()
    private(set) var batch = [String]()
    private(set) var completed = [String]()
    private(set) var unread = Set<String>()
    private(set) var versions = [String: Int]()

    private(set) var revisions = [String: String]()

    var active: [String] { batch.filter { !completed.contains($0) } }
    var selected: [String] { completed + active + candidates }
    var generating: Bool { !batch.isEmpty }

    init() {}

    init(from decoder: Decoder) throws {
        let data = try decoder.container(keyedBy: CodingKeys.self)
        candidates = try data.decode([String].self, forKey: .candidates)
        completed = try data.decode([String].self, forKey: .completed)
        batch = try data.decode([String].self, forKey: .batch)
        unread = try data.decode(Set<String>.self, forKey: .unread)
        versions = try data.decode([String: Int].self, forKey: .versions)
        revisions = try data.decodeIfPresent([String: String].self, forKey: .revisions) ?? [:]
        stop()
    }

    mutating func confirm() {
        batch += candidates
        candidates.removeAll()
    }

    mutating func complete(_ id: String, version: Int? = nil, revision: String? = nil) {
        guard active.contains(id) else { return }
        revisions[id] = revision
        versions[id] = version
        let done = Set(completed + [id])
        completed = completed.filter { !batch.contains($0) } + batch.filter { done.contains($0) }
        unread.insert(id)
        if active.isEmpty { batch.removeAll() }
    }

    mutating func include(_ paper: EditionSource.Paper) {
        completed.append(paper.id)
        versions[paper.id] = paper.version
        revisions[paper.id] = paper.revision
    }

    mutating func pin(_ id: String, revision: String) {
        if completed.contains(id) { revisions[id] = revision }
    }

    mutating func retry(_ id: String) {
        batch.removeAll { $0 == id }
        completed.removeAll { $0 == id }
        unread.remove(id)
        revisions[id] = nil
        versions[id] = nil
        if !candidates.contains(id) { candidates.append(id) }
        if active.isEmpty { batch.removeAll() }
    }

    mutating func markRead() { unread.removeAll() }

    mutating func stop() {
        candidates = active + candidates
        batch.removeAll()
    }

    mutating func retain(_ ids: Set<String>) {
        completed.removeAll { !ids.contains($0) }
        batch.removeAll { !ids.contains($0) }
        candidates.removeAll { !ids.contains($0) }
        revisions = revisions.filter { ids.contains($0.key) }
        versions = versions.filter { ids.contains($0.key) }
        unread.formIntersection(completed)
        if active.isEmpty { batch.removeAll() }
    }
}

@MainActor
final class FeatureArchive {
    let root: URL
    private let writer = DispatchQueue(label: "Papers.FeatureArchive", qos: .utility)
    private var records = [String: FeatureRecord]()
    private var published = [String: [EditionSource.Paper]]()

    init(_ db: LibraryDatabase) throws {
        root = db.root
        for row in try db.rows("SELECT day, record FROM feature_selections") {
            guard let day = row["day"], let json = row["record"] else { continue }
            records[day] = try JSONDecoder().decode(FeatureRecord.self, from: Data(json.utf8))
        }
    }

    func restoring(_ editions: [Magazine]) -> [Magazine] {
        editions.map { issue in
            guard let record = records[issue.date] else { return issue }
            published[issue.date] = issue.source?.papers.filter {
                $0.tier == "featured" && record.versions[$0.id] == $0.version && record.revisions[$0.id] == $0.revision
            }
            let draft = FeatureDraft(issue, record: record, root: root)
            self[issue.date] = draft.record
            return draft.edition() ?? issue
        }
    }

    subscript(date: String) -> FeatureRecord {
        get { records[date] ?? FeatureRecord() }
        set {
            var saved = newValue
            for paper in published[date] ?? [] where !saved.completed.contains(paper.id) {
                saved.include(paper)
            }
            guard records[date] != saved else { return }
            records[date] = saved.selected.isEmpty ? nil : saved
            writer.async { [root, record = records[date]] in
                do {
                    let db = try LibraryDatabase(root)
                    if let record {
                        let value = String(decoding: try JSONEncoder().encode(record), as: UTF8.self)
                        try db.execute("""
                            INSERT INTO feature_selections(day, record) VALUES (?, ?)
                            ON CONFLICT(day) DO UPDATE SET record=excluded.record
                            """, [date, value])
                    } else {
                        try db.execute("DELETE FROM feature_selections WHERE day=?", [date])
                    }
                } catch {
                    NSLog("无法保存选稿：%@", error.localizedDescription)
                }
            }
        }
    }

    func flush() { writer.sync {} }
}
