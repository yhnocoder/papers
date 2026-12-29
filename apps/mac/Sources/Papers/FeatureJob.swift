import Foundation

struct FeatureContent: Decodable, Sendable {
    let reference, revision, title, body: String
    var source_body: String?
    let contexts: [String: String?]
    let terms: [String: EditionSource.Term]
    let figures: [String: EditionSource.Figure]

    static func read(_ reference: String, in root: URL, revision: String? = nil) throws -> Self {
        var folder = root.appending(path: "featured/\(reference.prefix(4))/\(reference)")
        if let revision {
            guard revision.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw MagazineError("笔记版本无效") }
            folder.append(path: revision)
        }
        let path = folder.appending(path: "feature.json")
        let note = try JSONDecoder().decode(Self.self, from: Data(contentsOf: path))
        guard note.reference == reference, revision == nil || note.revision == revision, !note.body.isEmpty, !note.title.isEmpty,
              note.figures.keys.allSatisfy({ name in
                  name.wholeMatch(of: #/figures/[a-f0-9]{64}\.png/#) != nil &&
                  FileManager.default.fileExists(atPath: root.appending(path: "objects/\(name)").path)
              }) else { throw MagazineError("\(reference) 深读稿不完整") }
        return note
    }

    func replacing(_ paper: EditionSource.Paper) -> EditionSource.Paper {
        EditionSource.Paper(id: paper.id, originalTitle: paper.originalTitle, authors: paper.authors, tier: "featured",
                            title: title, version: paper.version, directions: paper.directions, summary: nil, body: body,
                            revision: revision, contexts: contexts, figures: figures, sourceBody: source_body)
    }
}

enum FeatureTranslation: Equatable, Sendable {
    case ready(URL), working, missing

    var label: String {
        switch self {
        case .ready: "zh"
        case .working: "翻译中"
        case .missing: "补译"
        }
    }

    static func saved(_ reference: String, in root: URL) -> Self {
        let url = root.appending(path: "translations/\(reference.prefix(4))/\(reference).zh.pdf")
        return FileManager.default.fileExists(atPath: url.path) ? .ready(url) : .missing
    }
}

struct FeatureJob: Sendable {
    let root: URL

    @MainActor
    func run(_ command: String, references: [String]) async throws {
        guard !references.isEmpty, references.allSatisfy({ $0.wholeMatch(of: /[0-9]{4}\.[0-9]{4,5}v[1-9][0-9]*/) != nil }) else {
            throw MagazineError("需要带版本的论文编号")
        }
        var env = ProcessInfo.processInfo.environment
        let home = URL.homeDirectory.path
        let paths = ["\(home)/.local/bin", "\(home)/.cargo/bin", "/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin"]
            + (env["PATH"] ?? "/usr/bin:/bin").split(separator: ":").map(String.init)
        env["PATH"] = paths.joined(separator: ":")
        env["AXV_LIBRARY"] = root.path
        env["PREFECT_LOGGING_LEVEL"] = "ERROR"
        let built = Bundle.main.url(forResource: "axv2", withExtension: "path")
            .flatMap { try? String(contentsOf: $0, encoding: .utf8).trimmingCharacters(in: .newlines) }
        let options = [env["AXV2_EXECUTABLE"], built].compactMap { $0 } + paths.map { $0 + "/axv2" }
        guard let executable = options.first(where: { $0.hasPrefix("/") && FileManager.default.isExecutableFile(atPath: $0) }) else {
            throw MagazineError("找不到 axv2，请安装 axv2 或设置 AXV2_EXECUTABLE。")
        }
        let job = Process()
        job.executableURL = URL(filePath: executable)
        job.arguments = ["papers", command] + references
        job.environment = env
        job.currentDirectoryURL = root
        job.standardInput = FileHandle.nullDevice
        job.standardOutput = FileHandle.nullDevice
        let log = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try Data().write(to: log)
        defer { try? FileManager.default.removeItem(at: log) }
        let errors = try FileHandle(forWritingTo: log)
        defer { try? errors.close() }
        job.standardError = errors
        try Task.checkCancellation()
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                job.terminationHandler = { _ in continuation.resume() }
                do {
                    try job.run()
                    if Task.isCancelled, job.isRunning { job.terminate() }
                } catch { continuation.resume(throwing: error) }
            }
        } onCancel: {
            if job.isRunning { job.terminate() }
        }
        try Task.checkCancellation()
        guard job.terminationStatus == 0 else {
            let detail = (try? String(contentsOf: log, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
            throw MagazineError("\(references.joined(separator: ", ")) · \(detail?.suffix(500) ?? "执行失败")")
        }
    }
}
