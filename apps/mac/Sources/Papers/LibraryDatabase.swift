import Foundation
import SQLite3

final class LibraryDatabase {
    typealias Row = [String: String]
    let root: URL
    private let db: OpaquePointer

    init(_ root: URL) throws {
        self.root = root
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        var connection: OpaquePointer?
        let file = root.appending(path: "library.sqlite")
        let result = sqlite3_open(file.path, &connection)
        guard result == SQLITE_OK, let connection else {
            sqlite3_close(connection)
            throw MagazineError("无法打开书库 \(file.path)")
        }
        db = connection
        sqlite3_busy_timeout(db, 5000)
        try execute("PRAGMA foreign_keys=ON")
        if try !tables().isSuperset(of: ["feature_selections", "reading_progress", "personal_notes", "annotations",
                                          "terms", "term_locks", "paper_terms", "context_edits", "publications", "day_versions", "papers"]) {
            try transaction {
                try script("reader")
                try script("glossary/schema")
                if try !tables().contains("publications") {
                    try script("migrations/library/0001_magazines")
                    try script("migrations/library/0002_publications")
                }
            }
        }
    }

    private func tables() throws -> Set<String> {
        Set(try rows("SELECT name FROM sqlite_master WHERE type='table'").compactMap { $0["name"] })
    }

    deinit { sqlite3_close(db) }

    func sql(_ name: String) throws -> String {
        try String(contentsOf: asset("SQL/\(name).sql"), encoding: .utf8)
    }

    private var error: MagazineError {
        MagazineError(String(cString: sqlite3_errmsg(db)))
    }

    func transaction<T>(_ work: () throws -> T) throws -> T {
        try execute("BEGIN IMMEDIATE")
        do {
            let value = try work()
            try execute("COMMIT")
            return value
        } catch {
            try? execute("ROLLBACK")
            throw error
        }
    }

    func execute(_ sql: String, _ values: [String?] = []) throws {
        _ = try rows(sql, values)
    }

    func script(_ name: String, _ values: [String?] = [], named: [String: String] = [:]) throws {
        for query in try sql(name).split(separator: ";") {
            let statement = query.trimmingCharacters(in: .whitespacesAndNewlines)
            if !statement.isEmpty { _ = try rows(statement, values, named: named) }
        }
    }

    func rows(_ sql: String, _ values: [String?] = [], named: [String:String] = [:]) throws -> [Row] {
        var query: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &query, nil) == SQLITE_OK, let query else { throw error }
        defer { sqlite3_finalize(query) }
        let count = Int(sqlite3_bind_parameter_count(query))
        guard values.count == count || !named.isEmpty else { throw MagazineError("书库查询参数不完整") }
        for offset in 0..<count {
            let index = Int32(offset + 1)
            let value: String?
            if named.isEmpty {
                value = values[offset]
            } else {
                guard let key = sqlite3_bind_parameter_name(query, index), let text = named[String(cString: key)] else {
                    throw MagazineError("书库操作缺少参数")
                }
                value = text
            }
            if let value {
                let copy = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
                guard sqlite3_bind_text(query, index, value, -1, copy) == SQLITE_OK else { throw error }
            } else {
                guard sqlite3_bind_null(query, index) == SQLITE_OK else { throw error }
            }
        }
        var results = [Row]()
        while true {
            switch sqlite3_step(query) {
            case SQLITE_DONE: return results
            case SQLITE_ROW:
                var row = Row()
                for i in 0..<sqlite3_column_count(query) {
                    if let text = sqlite3_column_text(query, i) {
                        row[String(cString: sqlite3_column_name(query, i))] = String(cString: text)
                    }
                }
                results.append(row)
            default: throw error
            }
        }
    }
}

func jsonText<T: Encodable>(_ value: T) throws -> String {
    String(decoding: try JSONEncoder().encode(value), as: UTF8.self)
}
