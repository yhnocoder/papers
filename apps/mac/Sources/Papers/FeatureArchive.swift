import Foundation

struct FeatureRecord: Codable, Equatable, Sendable {
    var candidates = [String]()
    private(set) var batch = [String]()
    private(set) var completed = [String]()
    private(set) var unread = Set<String>()
    private(set) var versions = [String: Int]()
    private(set) var revisions = [String: String]()
    private(set) var removals = [String]()
    private(set) var baseRevision: String?
    var needsRetry = false

    var active: [String] { batch.filter { revisions[$0] == nil } }
    var selected: [String] { completed + batch + candidates }
    var generating: Bool { !batch.isEmpty || !removals.isEmpty }

    init() {}

    init(from decoder: Decoder) throws {
        let data = try decoder.container(keyedBy: CodingKeys.self)
        candidates = try data.decode([String].self, forKey: .candidates)
        completed = try data.decode([String].self, forKey: .completed)
        batch = try data.decode([String].self, forKey: .batch)
        unread = try data.decode(Set<String>.self, forKey: .unread)
        versions = try data.decode([String: Int].self, forKey: .versions)
        revisions = try data.decodeIfPresent([String: String].self, forKey: .revisions) ?? [:]
        removals = try data.decodeIfPresent([String].self, forKey: .removals) ?? []
        baseRevision = try data.decodeIfPresent(String.self, forKey: .baseRevision)
        needsRetry = try data.decodeIfPresent(Bool.self, forKey: .needsRetry) ?? false
    }

    mutating func reconcile(_ issue: Magazine) {
        let published = issue.articles.prefix(issue.featuredCount).compactMap(\.id)
        let interested = Set(issue.articles.compactMap { $0.note != nil ? $0.id : nil })
        let recovered = batch.filter { published.contains($0) }
        if baseRevision == nil {
            candidates += completed.filter { interested.contains($0) && !candidates.contains($0) }
        }
        completed = published
        unread.formUnion(recovered)
        unread.formIntersection(completed)
        candidates.removeAll { !interested.contains($0) }
        removals.removeAll { !published.contains($0) }
        batch.removeAll { !interested.contains($0) || candidates.contains($0) }
        for id in batch where issue.articles.first(where: { $0.id == id })?.note?.version != versions[id] {
            retry(id)
        }
        revisions = revisions.filter { batch.contains($0.key) }
        versions = versions.filter { batch.contains($0.key) || removals.contains($0.key) }
        if generating && issue.dayRevision != baseRevision { needsRetry = true }
        baseRevision = issue.dayRevision
        if !generating { needsRetry = false }
    }

    mutating func enqueue(_ id: String, version: Int) {
        guard !batch.contains(id), !completed.contains(id) else { return }
        candidates.removeAll { $0 == id }
        batch.append(id)
        versions[id] = version
    }

    mutating func written(_ id: String, revision: String) {
        if active.contains(id) { revisions[id] = revision }
    }

    mutating func forget(_ id: String) {
        batch.removeAll { $0 == id }
        candidates.removeAll { $0 == id }
        removals.removeAll { $0 == id }
        revisions[id] = nil
        versions[id] = nil
        if !generating { needsRetry = false }
    }

    mutating func retry(_ id: String) {
        forget(id)
        candidates.append(id)
    }

    mutating func restore(_ id: String, version: Int) {
        guard completed.contains(id), !removals.contains(id) else { return }
        removals.append(id)
        versions[id] = version
    }

    mutating func published(_ snapshot: Self, revision: String) {
        baseRevision = revision
        for id in snapshot.batch {
            completed.append(id)
            unread.insert(id)
            forget(id)
        }
        for id in snapshot.removals {
            completed.removeAll { $0 == id }
            unread.remove(id)
            forget(id)
        }
        needsRetry = false
    }

    mutating func markRead(_ ids: Set<String>) { unread.subtract(ids) }

    func reference(_ id: String) throws -> String {
        guard let version = versions[id], version > 0, id.wholeMatch(of: /[0-9]{4}\.[0-9]{4,5}/) != nil else {
            throw MagazineError("找不到 \(id) 的论文版本")
        }
        return "\(id)v\(version)"
    }

    func publication(for date: String) throws -> [String] {
        guard let baseRevision, generating, active.isEmpty else { throw MagazineError("稿件尚未就绪") }
        var arguments = ["magazine", "publish-featured", date, "--base", baseRevision]
        for id in batch {
            guard let revision = revisions[id] else { throw MagazineError("\(id) 尚未交稿") }
            arguments += ["--add", try reference(id) + "@" + revision]
        }
        for id in removals { arguments += ["--remove", try reference(id)] }
        return arguments
    }
}

@MainActor
final class FeatureArchive {
    let root: URL
    private let writer = DispatchQueue(label: "Papers.FeatureArchive", qos: .utility)
    private var records = [String: FeatureRecord]()

    init(_ db: LibraryDatabase) throws {
        root = db.root
        for row in try db.rows("SELECT day, record FROM feature_selections") {
            guard let day = row["day"], let json = row["record"] else { continue }
            records[day] = try JSONDecoder().decode(FeatureRecord.self, from: Data(json.utf8))
        }
    }

    subscript(date: String) -> FeatureRecord {
        get { records[date] ?? FeatureRecord() }
        set {
            let saved = newValue.selected.isEmpty ? nil : newValue
            guard records[date] != saved else { return }
            records[date] = saved
            writer.async { [root, record = saved] in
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
