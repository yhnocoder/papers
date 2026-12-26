import Foundation

private struct ReadingMark: Codable, Equatable {
    let page: Int
    let paperID: String?
    let offset: Int
    let featuredID: String?
    let featuredSide: Int?

    init(_ book: Magazine, page number: Int) {
        // Preserve the original anchor as a fallback if this selection is removed.
        featuredID = book.insert?.articleID(on: number)
        featuredSide = featuredID == nil ? nil : (number - 3) % 2
        let issue = book.original
        let page = book.originalPage(number)
        self.page = page
        let section = issue.sections.values.lazy.filter { $0 <= page }.max() ?? 1
        let papers = page <= (issue.relatedLast ?? issue.pages) ? issue.paperPages : nil
        let paper = papers?.lazy.filter { (section...page).contains($0.value) }
            .max { a, b in a.value == b.value ? a.key > b.key : a.value < b.value }
        paperID = paper?.key
        offset = page - (paper?.value ?? page)
    }

    func resolve(in book: Magazine) -> Int {
        if let featuredID, let start = book.insert?.start(of: featuredID) {
            return start + (featuredSide == 1 ? 1 : 0)
        }
        let source = resolveOriginal(in: book.original)
        return book.fromOriginal(source)
    }

    private func resolveOriginal(in issue: Magazine) -> Int {
        let last = min(issue.pages, issue.relatedLast ?? issue.pages)
        guard let paperID, let papers = issue.paperPages, let start = papers[paperID],
              start > 0, start <= last else { return min(max(page, 1), issue.pages) }
        var end = last
        for next in papers.values where next > start { end = min(end, next - 1) }
        for next in issue.sections.values where next > start { end = min(end, next - 1) }
        return start + min(max(0, offset), end - start)
    }
}

@MainActor
final class ReadingProgress {
    private struct State: Codable, Sendable {
        var lastIssue: String?
        var marks = [String: ReadingMark]()
    }

    private let file: URL
    private let writer = DispatchQueue(label: "Papers.ReadingProgress", qos: .utility)
    private var state: State

    init(file: URL) {
        self.file = file
        state = (try? JSONDecoder().decode(State.self, from: Data(contentsOf: file))) ?? State()
    }

    var lastIssue: String? { state.lastIssue }

    func page(in issue: Magazine) -> Int? { state.marks[issue.date]?.resolve(in: issue) }

    func restore(primary: Magazine, editions: [Magazine]) -> ReadingPath {
        var positions = [String: Int]()
        var selected = primary
        for issue in editions {
            guard let mark = state.marks[issue.date] else { continue }
            positions[issue.date] = mark.resolve(in: issue)
            if issue.date == state.lastIssue { selected = issue }
        }
        return ReadingPath(selected, at: positions[selected.date] ?? 3, positions: positions)
    }

    func remember(_ path: ReadingPath) {
        let date = path.issue.date
        let mark = ReadingMark(path.issue, page: path.focus)
        guard state.lastIssue != date || state.marks[date] != mark else { return }
        state.lastIssue = date
        state.marks[date] = mark
        writer.async { [file, state] in
            do {
                try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
                try JSONEncoder().encode(state).write(to: file, options: .atomic)
            } catch {
                NSLog("无法保存阅读进度：%@", error.localizedDescription)
            }
        }
    }

    func flush() {
        writer.sync {}
    }
}
