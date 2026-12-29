import Foundation
import CGlossary

struct GlossaryTerm: Identifiable, Equatable {
    var id = ""
    var name = ""
    var english = ""
    var definition = ""
    var aliases = [String]()
    var related = [String]()
    var locked = false
    var archived = false
    var redirect: String?

    init() {}

    init(_ row: LibraryDatabase.Row) throws {
        func list(_ key: String) throws -> [String] {
            try JSONDecoder().decode([String].self, from: Data((row[key] ?? "[]").utf8))
        }
        id = row["id"]!
        name = row["name"]!
        english = row["english"]!
        definition = row["definition"]!
        aliases = try list("aliases")
        related = try list("related_to")
        locked = row["locked"] != nil
        archived = row["archived_at"] != nil
        redirect = row["redirect_to"]
    }

    var card: EditionSource.Term {
        EditionSource.Term(name: name, english: english, definition: definition)
    }

    func normalized() throws -> Self {
        var entry = self
        entry.name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        entry.english = english.trimmingCharacters(in: .whitespacesAndNewlines)
        entry.definition = definition.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !entry.name.isEmpty, !entry.english.isEmpty, !entry.definition.isEmpty else {
            throw MagazineError("请填写常用名、英文全称和定义。")
        }
        if entry.id.isEmpty {
            entry.id = entry.english.lowercased().matches(of: /[a-z0-9]+/).map { String($0.output) }.joined(separator: "-")
        }
        guard entry.id.wholeMatch(of: /[a-z0-9]+(-[a-z0-9]+)*/) != nil else {
            throw MagazineError("词条标识只使用小写英文字母、数字和分隔用的短横线。")
        }
        var seen: Set = [entry.name, entry.english, ""]
        entry.aliases = aliases.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { seen.insert($0).inserted }
        entry.related = Set(related).sorted()
        return entry
    }
}

final class GlossarySearch {
    private let index: OpaquePointer

    init(_ terms: [GlossaryTerm]) throws {
        let keys = Dictionary(uniqueKeysWithValues: terms.map { ($0.id, [$0.name, $0.english] + $0.aliases) })
        guard let index = glossary_index_new(try jsonText(keys)) else { throw MagazineError("无法建立词典索引。") }
        self.index = index
    }

    deinit { glossary_index_free(index) }

    func search(_ query: String, limit: Int) -> [String] {
        guard let result = glossary_search(index, query, limit) else { return [] }
        defer { glossary_results_free(result) }
        let bytes = Data(bytes: result, count: strlen(result))
        return (try? JSONDecoder().decode([String].self, from: bytes)) ?? []
    }
}

struct GlossaryLink: Equatable {
    let term: String
    let paper: String?
    let revision: String?
    let entry: EditionSource.Term
    let context: String?
}

struct GlossaryStore {
    let db: LibraryDatabase
    private let query = "SELECT t.*, l.term_id AS locked FROM terms t LEFT JOIN term_locks l ON l.term_id=t.id"

    func terms() throws -> [GlossaryTerm] {
        try db.rows(query + " ORDER BY t.name COLLATE NOCASE, t.id").map(GlossaryTerm.init)
    }

    private func find(_ id: String) throws -> GlossaryTerm? {
        try db.rows(query + " WHERE t.id=?", [id]).first.map(GlossaryTerm.init)
    }

    private func active(_ id: String) throws -> GlossaryTerm {
        guard let entry = try find(id), !entry.archived else { throw MagazineError("词条 \(id) 不存在或已归档。") }
        return entry
    }

    func resolve(_ link: GlossaryLink) throws -> GlossaryLink {
        guard var entry = try find(link.term) else { return link }
        if let redirect = entry.redirect { entry = try activeOrArchived(redirect) }
        var context = link.context
        if let paper = link.paper, let revision = link.revision {
            if let row = try db.rows("SELECT context FROM context_edits WHERE paper=? AND revision=? AND term_id=?",
                                     [paper, revision, entry.id]).first {
                context = row["context"]
            } else if entry.id != link.term, let row = try db.rows("""
                SELECT context FROM paper_terms
                WHERE paper=? AND term_id=? AND revision=?
                """, [paper, entry.id, revision]).first {
                context = row["context"]
            }
        }
        return GlossaryLink(term: entry.id, paper: link.paper, revision: link.revision, entry: entry.card, context: context)
    }

    private func activeOrArchived(_ id: String) throws -> GlossaryTerm {
        guard let entry = try find(id) else { throw MagazineError("找不到词条 \(id)") }
        return entry
    }

    func editContext(_ text: String, paper: String, revision: String, term: String) throws {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let context = value.isEmpty ? nil : value
        try db.transaction {
            _ = try active(term)
            let updated = try db.rows("""
                UPDATE paper_terms SET context=? WHERE paper=? AND revision=? AND term_id=? RETURNING paper
                """, [context, paper, revision, term])
            guard !updated.isEmpty else { throw MagazineError("词条引用已变化，请重新打开词典。") }
            try db.execute("INSERT OR REPLACE INTO context_edits(paper,revision,term_id,context) VALUES(?,?,?,?)",
                           [paper, revision, term, context])
        }
    }

    private func link(_ key: String, _ neighbors: [String]) throws {
        guard !neighbors.contains(key) else { throw MagazineError("不能关联词条自身。") }
        for neighbor in neighbors { _ = try active(neighbor) }
        try db.execute(db.sql("glossary/neighbors"), [key, jsonText(neighbors)])
    }

    func setLocked(_ locked: Bool, for term: GlossaryTerm) throws {
        try db.transaction {
            guard try active(term.id) == term else { throw MagazineError("词条已有变化，请刷新后再操作。") }
            try db.script(locked ? "glossary/lock" : "glossary/unlock", [term.id])
        }
    }

    @discardableResult
    func save(_ draft: GlossaryTerm, replacing original: GlossaryTerm?) throws -> GlossaryTerm {
        let entry = try draft.normalized()
        return try db.transaction {
            let fields = [entry.name, entry.english, entry.definition, try jsonText(entry.aliases), entry.id]
            if let original {
                guard original.id == entry.id, try active(original.id) == original else {
                    throw MagazineError("词条已有变化，请重新打开后再编辑。")
                }
                try db.execute("""
                    UPDATE terms SET name=?, english=?, definition=?, aliases=?,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?
                    """, fields)
            } else {
                guard try find(entry.id) == nil else { throw MagazineError("标识 \(entry.id) 已被使用，请选择另一个标识。") }
                try db.execute("INSERT INTO terms(name,english,definition,aliases,id) VALUES(?,?,?,?,?)", fields)
            }
            if entry.related != (original?.related ?? []) { try link(entry.id, entry.related) }
            try db.script("glossary/lock", [entry.id])
            return try active(entry.id)
        }
    }

    private func retire(_ id: String, redirect: String?) throws {
        try link(id, [])
        try db.execute("""
            UPDATE terms SET archived_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),redirect_to=?,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?
            """, [redirect, id])
    }

    func archive(_ id: String) throws {
        try db.transaction {
            _ = try active(id)
            try retire(id, redirect: nil)
        }
    }

    func restore(_ id: String) throws {
        try db.execute("""
            UPDATE terms SET archived_at=NULL, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id=? AND redirect_to IS NULL
            """, [id])
    }

    func merge(_ id: String, into target: String) throws {
        guard id != target else { throw MagazineError("请选择另一个词条。") }
        try db.transaction {
            let source = try active(id)
            var destination = try active(target)
            if let paper = try db.rows(db.sql("glossary/conflicts"), [id, target]).first?["paper"] {
                throw MagazineError("\(paper) 中的两条本文解释不同，请先处理分歧再合并。")
            }
            try db.script("glossary/merge", named: [":source": id, ":target": target])
            try retire(id, redirect: target)
            destination.aliases += [source.name, source.english, id] + source.aliases
            destination.related = Array(Set(destination.related + source.related).subtracting([id, target]))
            destination = try destination.normalized()
            try db.execute("UPDATE terms SET aliases=? WHERE id=?", [jsonText(destination.aliases), target])
            try link(target, destination.related)
            try db.script("glossary/lock", [target])
        }
    }
}

extension GlossaryStore {
    func include(_ source: EditionSource) throws {
        for (id, term) in source.terms {
            guard id.wholeMatch(of: /[a-z0-9]+(-[a-z0-9]+)*/) != nil else { throw MagazineError("词条标识无效。") }
            try db.execute("""
                INSERT INTO terms(id,name,english,definition,aliases) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO NOTHING
                """, [id, term.name, term.english, term.definition, jsonText(term.aliases ?? [])])
        }
        if let edges = source.relations, !edges.isEmpty {
            try db.execute(db.sql("glossary/edges"), [jsonText(edges)])
        }
        var refs = [[String?]]()
        for paper in source.papers {
            guard let revision = paper.revision else { continue }
            try db.execute("DELETE FROM paper_terms WHERE paper=? AND revision=?", [paper.reference, revision])
            for (key, context) in paper.contexts {
                guard source.terms[key] != nil else { throw MagazineError("引用了未知词条 " + key) }
                refs.append([paper.reference, key, paper.revision, context])
            }
        }
        if !refs.isEmpty { try db.execute(db.sql("glossary/references"), [jsonText(refs)]) }
    }
}

struct GlossaryCitation: Identifiable {
    let paper: String
    let tier: String
    var id: String { date + "/" + paper + "/" + revision }
    let date: String
    let page: Int
    let title: String
    let revision: String
    let context: String?
}

struct GlossaryShelf {
    let entries: [GlossaryTerm]
    let byID: [String: GlossaryTerm]
    let search: GlossarySearch
    private(set) var citations = [String: [GlossaryCitation]]()

    init(_ store: GlossaryStore, books: [Magazine]) throws {
        let all = try store.terms()
        byID = Dictionary(uniqueKeysWithValues: all.map { ($0.id, $0) })
        entries = all.filter { $0.redirect == nil }
        search = try GlossarySearch(entries)
        let refs = try store.db.rows("""
            SELECT r.paper, r.term_id, r.revision,
                CASE WHEN e.revision IS NULL THEN r.context ELSE e.context END AS context
            FROM paper_terms r
            LEFT JOIN context_edits e ON e.paper=r.paper AND e.revision=r.revision AND e.term_id=r.term_id
            """)
        let byPaper = Dictionary(grouping: refs) { $0["paper"]! }
        for book in books.sorted(by: { $0.date > $1.date }) {
            var seen = Set<String>()
            for edition in book.insert == nil ? [book] : [book, book.original] {
                for p in edition.source?.papers ?? [] {
                    guard let revision = p.revision, seen.insert(revision).inserted,
                          let page = edition.paperPages?[p.id] else { continue }
                    for row in byPaper[p.reference] ?? [] where row["revision"] == revision {
                        let link = GlossaryCitation(paper: p.reference, tier: p.tier, date: edition.date, page: page,
                                                    title: p.title, revision: revision, context: row["context"])
                        citations[row["term_id"]!, default: []].append(link)
                    }
                }
            }
        }
    }

    func matches(_ input: String, archived: Bool = false) -> [GlossaryTerm] {
        let query = input.trimmingCharacters(in: .whitespacesAndNewlines)
        let found = query.isEmpty ? entries : search.search(query, limit: entries.count).compactMap { byID[$0] }
        return found.filter { $0.archived == archived }
    }
}
