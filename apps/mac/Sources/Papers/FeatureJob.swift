import Foundation

enum FeatureTranslation: Equatable, Sendable {
    case ready(URL), missing

    var label: String {
        switch self {
        case .ready: "zh"
        case .missing: "补译"
        }
    }

    static func saved(_ reference: String, in root: URL) -> Self {
        let url = root.appending(path: "translations/\(reference.prefix(4))/\(reference).zh.pdf")
        return FileManager.default.fileExists(atPath: url.path) ? .ready(url) : .missing
    }
}

@MainActor
final class FeatureProgress {
    private let started = ContinuousClock.now
    private var writing = "启动中"
    private var translation = ""
    var publication = "准备发布"
    var changed: (() -> Void)?

    var stage: String {
        if writing == "写稿完成" && translation == "翻译中" { return "等待翻译" }
        return writing
    }

    var detail: String {
        let elapsed = started.duration(to: .now).components.seconds
        return [writing, translation, String(format: "%02lld:%02lld", elapsed / 60, elapsed % 60)]
            .filter { !$0.isEmpty }.joined(separator: "  ·  ")
    }

    func receive(_ events: String) {
        for event in events.split(whereSeparator: \.isNewline) {
            switch event {
            case "preparing": writing = "准备原文"
            case "writing": writing = "撰写初稿"
            case "reviewing": writing = "等待试读意见"
            case "revising": writing = "修订中"
            case "checking": writing = "校验稿件"
            case "written": writing = "写稿完成"
            case "translating": translation = "翻译中"
            case "translated": translation = "翻译完成"
            case "translation_failed": translation = "翻译失败，可补译"
            case "glossary": publication = "整理术语"
            case "publishing": publication = "写入书库"
            default: continue
            }
        }
        changed?()
    }
}

struct FeatureJob: Sendable {
    let root: URL

    @concurrent
    func run(_ arguments: [String], progress: FeatureProgress) async throws -> String {
        var env = ProcessInfo.processInfo.environment
        let home = URL.homeDirectory.path
        func builtPath(_ name: String) -> String? {
            Bundle.main.url(forResource: name, withExtension: "path")
                .flatMap { try? String(contentsOf: $0, encoding: .utf8).trimmingCharacters(in: .newlines) }
        }
        var paths = ["\(home)/.local/bin", "\(home)/.cargo/bin", "/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin"]
            + (env["PATH"] ?? "/usr/bin:/bin").split(separator: ":").map(String.init)
        if let node = builtPath("node"), node.hasPrefix("/"), FileManager.default.isExecutableFile(atPath: node + "/node") {
            paths.append(node)
        }
        env["PATH"] = paths.joined(separator: ":")
        env["AXV_LIBRARY"] = root.path
        env["PREFECT_LOGGING_LEVEL"] = "ERROR"
        let options = [env["AXV2_EXECUTABLE"], builtPath("axv2")].compactMap { $0 } + paths.map { $0 + "/axv2" }
        guard let executable = options.first(where: { $0.hasPrefix("/") && FileManager.default.isExecutableFile(atPath: $0) }) else {
            throw MagazineError("找不到 axv2，请安装 axv2 或设置 AXV2_EXECUTABLE。")
        }
        let job = Process()
        job.executableURL = URL(filePath: executable)
        job.arguments = arguments
        let events = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try Data().write(to: events)
        env["AXV_FEATURE_PROGRESS"] = events.path
        let stop = events.appendingPathExtension("stop")
        let monitor = Task {
            var previous = ""
            while !Task.isCancelled {
                if let data = try? String(contentsOf: events, encoding: .utf8), data.hasSuffix("\n"), data != previous {
                    previous = data
                    await progress.receive(data)
                }
                try await Task.sleep(for: .milliseconds(600))
            }
        }
        defer {
            monitor.cancel()
            try? FileManager.default.removeItem(at: stop)
            try? FileManager.default.removeItem(at: events)
        }
        job.environment = env
        job.currentDirectoryURL = root
        job.standardInput = FileHandle.nullDevice
        let output = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try Data().write(to: output)
        defer { try? FileManager.default.removeItem(at: output) }
        let result = try FileHandle(forWritingTo: output)
        defer { try? result.close() }
        job.standardOutput = result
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
            try? Data().write(to: stop)
            Task.detached {
                try? await Task.sleep(for: .seconds(2))
                if job.isRunning { job.terminate() }
            }
        }
        try Task.checkCancellation()
        guard job.terminationStatus == 0 else {
            let detail = (try? String(contentsOf: log, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
            throw MagazineError("\(arguments.prefix(3).joined(separator: " ")) · \(detail?.suffix(500) ?? "执行失败")")
        }
        guard let line = try String(contentsOf: output, encoding: .utf8).split(whereSeparator: \.isNewline).last else {
            throw MagazineError("axv2 没有返回结果")
        }
        return String(line)
    }
}
