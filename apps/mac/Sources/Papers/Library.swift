import CryptoKit
import Foundation
import ImageIO

struct Library: Sendable {
    private struct Catalog: Decodable {
        struct Issue: Decodable {
            let date, revision: String
        }
        let issues: [Issue]
    }

    private final class NoRedirects: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask,
                        willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest) async -> URLRequest? { nil }
    }

    let folder: URL
    private let server: URL?
    private let token: String?

    var objects: URL { folder.appending(path: "objects") }

    static func configured() throws -> Library {
        struct Settings: Decodable { let library: String? }
        let env = ProcessInfo.processInfo.environment
        let address = env["PAPERS_SERVER_URL"] ?? UserDefaults.standard.string(forKey: "PapersServerURL")
        let home = URL.homeDirectory
        let config = home.appending(path: ".config/axv/settings.json")
        var path = env["AXV_LIBRARY"]
        if path == nil, FileManager.default.fileExists(atPath: config.path) {
            path = try JSONDecoder().decode(Settings.self, from: Data(contentsOf: config)).library
            if let path, !NSString(string: path).expandingTildeInPath.hasPrefix("/") {
                throw MagazineError("书库位置需要使用绝对路径。")
            }
        }
        let root = path.map { URL(filePath: NSString(string: $0).expandingTildeInPath) }
            ?? home.appending(path: ".local/share/axv")
        let library = Library(folder: root.standardizedFileURL, server: address.flatMap { URL(string: $0) },
                              token: env["PAPERS_SERVER_URL"] == nil ? nil : env["PAPERS_ACCESS_TOKEN"])
        if path == nil {
            try library.migrate(from: URL.applicationSupportDirectory.appending(path: "net.yhnocoder.papers"))
        }
        return library
    }

    init(folder: URL, server: URL? = nil, token: String? = nil) {
        self.folder = folder
        self.server = server
        self.token = token
    }

    private func manifest(_ revision: String) throws -> URL {
        guard revision.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw CocoaError(.fileReadCorruptFile) }
        return objects.appending(path: "magazines/\(revision)/magazine.json")
    }

    func migrate(from previous: URL) throws {
        let files = FileManager.default
        guard files.fileExists(atPath: previous.path) else { return }
        let db = try LibraryDatabase(folder)
        for name in ["ReadingProgress.json", "Featured.json"] {
            let source = previous.appending(path: name), target = folder.appending(path: name)
            if files.fileExists(atPath: source.path), !files.fileExists(atPath: target.path) {
                try files.copyItem(at: source, to: target)
            }
        }
        let legacy = previous.appending(path: "Library")
        guard files.fileExists(atPath: legacy.path) else { return }
        let installed = Set(try db.rows("SELECT day FROM magazines").compactMap { $0["day"] })
        for url in try files.contentsOfDirectory(at: legacy, includingPropertiesForKeys: nil) where url.pathExtension == "json" {
            if installed.contains(url.deletingPathExtension().lastPathComponent) { continue }
            let data = try Data(contentsOf: url)
            let source = try decode(data)
            try files.createDirectory(at: objects.appending(path: "figures"), withIntermediateDirectories: true)
            for file in Set(source.papers.flatMap { $0.figures.keys }) {
                let target = objects.appending(path: file)
                if cachedFigure(target) != nil { continue }
                guard let bytes = cachedFigure(legacy.appending(path: file)) else {
                    throw MagazineError("旧书库的插图损坏，无法迁入 \(source.date)。")
                }
                try bytes.write(to: target, options: .atomic)
            }
            try register(source, data: data)
        }
    }

    private func decode(_ data: Data) throws -> EditionSource {
        let source = try EditionSource.decode(data)
        for paper in source.papers {
            guard paper.id.wholeMatch(of: /[0-9]{4}\.[0-9]{4,5}/) != nil, paper.version > 0 else {
                throw MagazineError("论文编号或版本无效")
            }
            guard ["interested", "skim", "related"].contains(paper.tier) else {
                throw MagazineError("不支持的版面 \(paper.tier)")
            }
            guard paper.figures.keys.allSatisfy({ $0.wholeMatch(of: #/figures/[a-f0-9]{64}\.png/#) != nil }) else {
                throw MagazineError("\(paper.reference) 插图路径无效")
            }
        }
        return source
    }

    func installed(skipping loaded: [String: String] = [:]) throws -> [Magazine] {
        let db = try LibraryDatabase(folder)
        let rows = try db.rows("SELECT day,revision FROM magazines ORDER BY day DESC")
        return rows.compactMap { row in
            guard let date = row["day"], let revision = row["revision"], loaded[date] != revision else { return nil }
            do {
                let data = try Data(contentsOf: manifest(revision))
                let source = try decode(data)
                guard source.date == date, digest(data) == revision else { throw CocoaError(.fileReadCorruptFile) }
                var book = Magazine.open(source, in: objects)
                book.revision = revision
                return book
            } catch {
                NSLog("打不开 %@: %@", date, error.localizedDescription)
                return nil
            }
        }
    }

    private func register(_ source: EditionSource, data: Data) throws {
        let revision = digest(data)
        let url = try manifest(revision)
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        if (try? Data(contentsOf: url)) != data { try data.write(to: url, options: .atomic) }
        let db = try LibraryDatabase(folder)
        try db.transaction {
            let old = try db.rows("SELECT revision FROM magazines WHERE day=?", [source.date]).first?["revision"]
            if old == revision { return }
            if let old {
                guard try db.rows("SELECT day FROM editions WHERE day=?", [source.date]).isEmpty else {
                    throw MagazineError("\(source.date) 已由本机发布，请通过 axv 更新该期。")
                }
                let previous = try decode(Data(contentsOf: manifest(old)))
                try db.execute("DELETE FROM paper_terms WHERE paper IN (SELECT value FROM json_each(?))",
                               [jsonText(previous.papers.map(\.reference))])
            }
            try GlossaryStore(db: db).include(source)
            try db.execute("""
                INSERT INTO magazines(day,revision) VALUES(?,?)
                ON CONFLICT(day) DO UPDATE SET revision=excluded.revision
                """, [source.date, revision])
        }
    }

    private func digest(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    private func fetch(_ url: URL) async throws -> Data {
        if url.isFileURL { return try Data(contentsOf: url) }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.httpShouldHandleCookies = false
        if let server, let token, server.scheme == "https", url.scheme == server.scheme,
           url.host == server.host, url.port == server.port {
            request.setValue("CF_Authorization=" + token, forHTTPHeaderField: "Cookie")
        }
        let (data, response) = try await URLSession.shared.data(for: request, delegate: NoRedirects())
        guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            throw MagazineError("无法下载 \(url.lastPathComponent)，请检查站点地址和访问权限。")
        }
        return data
    }

    private func cachedFigure(_ url: URL) -> Data? {
        guard let data = try? Data(contentsOf: url, options: .mappedIfSafe),
              digest(data) == url.deletingPathExtension().lastPathComponent else { return nil }
        return data
    }

    private func storeFigure(_ name: String, size: EditionSource.Figure, from base: URL) async throws {
        let destination = objects.appending(path: name)
        let cached = cachedFigure(destination)
        let bytes: Data
        if let cached {
            bytes = cached
        } else {
            bytes = try await fetch(base.appending(path: name))
            guard digest(bytes) == destination.deletingPathExtension().lastPathComponent else {
                throw MagazineError("插图校验失败，保留本地版本。")
            }
        }
        guard let image = CGImageSourceCreateWithData(bytes as CFData, nil),
              let properties = CGImageSourceCopyPropertiesAtIndex(image, 0, nil) as? [CFString: Any],
              properties[kCGImagePropertyPixelWidth] as? Int == size.width,
              properties[kCGImagePropertyPixelHeight] as? Int == size.height else {
            throw MagazineError("插图尺寸与清单不符，保留本地版本。")
        }
        if cached == nil { try bytes.write(to: destination, options: .atomic) }
    }

    private func install(_ data: Data, from base: URL, expected: Catalog.Issue? = nil) async throws -> Magazine {
        let source = try decode(data)
        if let expected, source.date != expected.date || digest(data) != expected.revision {
            throw MagazineError("刊期或文件校验失败，保留本地版本。")
        }
        var book = try Magazine.open(source, in: objects).typeset()
        book.revision = digest(data)
        try FileManager.default.createDirectory(at: objects.appending(path: "figures"), withIntermediateDirectories: true)
        let figures = try Dictionary(source.papers.flatMap { $0.figures }, uniquingKeysWith: { a, b in
            guard a == b else { throw MagazineError("同一插图的尺寸不一致") }
            return a
        })
        try await withThrowingTaskGroup(of: Void.self) { group in
            for (index, (name, size)) in figures.enumerated() {
                if index >= 6 { try await group.next() }
                group.addTask { try await storeFigure(name, size: size, from: base) }
            }
            try await group.waitForAll()
        }
        try Task.checkCancellation()
        try register(source, data: data)
        return book
    }

    @concurrent func importIssue(_ location: URL) async throws -> Magazine {
        guard location.isFileURL else { throw CocoaError(.fileReadUnsupportedScheme) }
        let directory = try location.resourceValues(forKeys: [.isDirectoryKey]).isDirectory == true
        let url = directory ? location.appending(path: "magazine.json") : location
        return try await install(Data(contentsOf: url), from: url.deletingLastPathComponent())
    }

    @concurrent func synchronize(skipping loaded: [String:String] = [:], _ receive: @MainActor @Sendable (Magazine) -> Void) async throws {
        for book in try installed(skipping: loaded) { try await receive(book.typeset()) }
        guard let server else { return }
        let db = try LibraryDatabase(folder)
        let localRevisions = Dictionary(uniqueKeysWithValues: try db.rows("SELECT day,revision FROM magazines").map { ($0["day"]!, $0["revision"]!) })
        let local = ["localhost", "127.0.0.1", "[::1]"].contains(server.host ?? "")
        guard server.host != nil, server.scheme == "https" || (local && server.scheme == "http") else {
            throw MagazineError("请使用 HTTPS 站点或本机 HTTP 地址。")
        }
        let data = try await fetch(server.appending(path: "api/magazines"))
        let catalog = try JSONDecoder().decode(Catalog.self, from: data)
        for issue in catalog.issues.sorted(by: { $0.date > $1.date }) {
            guard issue.date.wholeMatch(of: /[0-9]{4}-[0-9]{2}-[0-9]{2}/) != nil,
                  issue.revision.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw CocoaError(.fileReadCorruptFile) }
            let data: Data
            if let local = try? Data(contentsOf: manifest(issue.revision)), digest(local) == issue.revision {
                let source = try decode(local)
                let images = source.papers.flatMap { $0.figures.keys }
                if localRevisions[issue.date] == issue.revision,
                   images.allSatisfy({ cachedFigure(objects.appending(path: $0)) != nil }) { continue }
                data = local
            } else {
                data = try await fetch(server.appending(path: "magazines/\(issue.revision)/magazine.json"))
            }
            let book = try await install(data, from: server, expected: issue)
            await receive(book)
        }
    }
}
