import Foundation

struct ReadingAnchor: Codable, Equatable {
    let key: String
    var digest: String? = nil
    var offset: Int = 0
}

extension Magazine {
    func page(containing anchor: ReadingAnchor) -> Int? {
        var best: (offset: Int, page: Int)?
        for page in 1...max(1, pages) {
            for start in readingAnchors[page] ?? [] where start.key == anchor.key && start.digest == anchor.digest
                && start.offset <= anchor.offset && start.offset > (best?.offset ?? -1) {
                best = (start.offset, page)
            }
        }
        return best?.page
    }
}

private struct ReadingMark: Codable, Equatable {
    let anchor: ReadingAnchor?
    let page: Int
    let paperID: String?
    let offset: Int
    let featuredID: String?
    let featuredSide: Int?

    init(_ book: Magazine, page number: Int) {
        anchor = book.readingAnchors[number]?.first
        let selected = book.featuredID(on: number)
        featuredID = selected
        featuredSide = selected.flatMap { book.featuredPages[$0] }.map { number - $0.lowerBound }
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
        if let anchor, let page = book.page(containing: anchor) { return page }
        if let featuredID, let pages = book.featuredPages[featuredID] {
            return min(pages.lowerBound + (featuredSide ?? 0), pages.upperBound)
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
    private let root: URL
    private let writer = DispatchQueue(label: "Papers.ReadingProgress", qos: .utility)
    private var marks = [String: ReadingMark]()
    private(set) var lastIssue: String?

    init(_ db: LibraryDatabase) throws {
        root = db.root
        for row in try db.rows("SELECT day, mark FROM reading_progress ORDER BY position DESC") {
            guard let day = row["day"], let json = row["mark"] else { continue }
            marks[day] = try JSONDecoder().decode(ReadingMark.self, from: Data(json.utf8))
            if lastIssue == nil { lastIssue = day }
        }
    }

    func opensAtCover(_ source: EditionSource) -> Bool {
        guard source.hasCover else { return false }
        if let mark = marks[source.date] { return mark.page <= 2 && mark.featuredID == nil }
        return !source.papers.contains { $0.tier == "featured" }
    }

    func page(in issue: Magazine) -> Int? { marks[issue.date]?.resolve(in: issue) }

    func relocate(_ page: Int?, from previous: Magazine, to updated: Magazine) -> Int? {
        guard let page, let anchor = marks[previous.date]?.anchor,
              previous.page(containing: anchor) == page else { return nil }
        return updated.page(containing: anchor)
    }

    func restore(primary: Magazine, editions: [Magazine]) -> ReadingPath {
        var positions = [String: Int]()
        var selected = primary
        for issue in editions {
            guard let mark = marks[issue.date] else { continue }
            positions[issue.date] = mark.resolve(in: issue)
            if issue.date == lastIssue { selected = issue }
        }
        return ReadingPath(selected, at: positions[selected.date] ?? (selected.featuredCount > 0 ? 3 : 1), positions: positions)
    }

    func remember(_ path: ReadingPath) {
        let date = path.issue.date
        let mark: ReadingMark
        if let saved = marks[date], let anchor = saved.anchor, path.issue.page(containing: anchor) == path.focus {
            mark = saved
        } else {
            mark = ReadingMark(path.issue, page: path.focus)
        }
        guard lastIssue != date || marks[date] != mark else { return }
        lastIssue = date
        marks[date] = mark
        writer.async { [root] in
            do {
                let value = String(decoding: try JSONEncoder().encode(mark), as: UTF8.self)
                try LibraryDatabase(root).execute("""
                    INSERT INTO reading_progress(day, mark, position)
                    VALUES (?, ?, (SELECT coalesce(max(position), 0) + 1 FROM reading_progress))
                    ON CONFLICT(day) DO UPDATE SET mark=excluded.mark, position=excluded.position
                    """, [date, value])
            } catch {
                NSLog("无法保存阅读进度：%@", error.localizedDescription)
            }
        }
    }

    func flush() {
        writer.sync {}
    }
}
