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

struct ReadingMark: Codable, Equatable, Sendable {
    let anchor: ReadingAnchor?
    let page: Int
    let paperID: String?
    let offset: Int
    let featuredID: String?
    let featuredSide: Int?

    init(_ issue: Magazine, page: Int) {
        anchor = issue.readingAnchors[page]?.first
        let selected = issue.featuredID(on: page)
        featuredID = selected
        featuredSide = selected.flatMap { issue.featuredPages[$0] }.map { page - $0.lowerBound }
        self.page = page
        let section = issue.sections.values.lazy.filter { $0 <= page }.max() ?? 1
        let papers = page <= (issue.relatedLast ?? issue.pages) ? issue.paperPages : nil
        let paper = papers?.lazy.filter { (section...page).contains($0.value) }
            .max { a, b in a.value == b.value ? a.key > b.key : a.value < b.value }
        paperID = paper?.key
        offset = page - (paper?.value ?? page)
    }

    func settledPage(in book: Magazine) -> Int? {
        if let anchor {
            if let match = book.page(containing: anchor) { return match }
            guard let paperID, anchor.key == "paper." + paperID,
                  let start = book.paperPages?[paperID], start <= book.pages,
                  book.readingAnchors.values.joined().contains(where: { $0.key == anchor.key && $0.digest != anchor.digest })
            else { return nil }
        }
        if let featuredID, book.featuredPages[featuredID] == nil { return nil }
        if let paperID {
            guard let start = book.paperPages?[paperID], start + offset <= book.pages else { return nil }
        } else if page > book.pages { return nil }
        return resolve(in: book)
    }

    func resolve(in book: Magazine) -> Int {
        if let anchor, let page = book.page(containing: anchor) { return page }
        if let featuredID, let pages = book.featuredPages[featuredID] {
            return min(pages.lowerBound + (featuredSide ?? 0), pages.upperBound)
        }
        return resolveOriginal(in: book)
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

    func mark(for date: String) -> ReadingMark? { marks[date] }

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

extension Magazine {
    private func project(_ page: Int, from old: Magazine) -> Int {
        if page <= 2 { return page }
        if page > (old.relatedLast ?? old.pages) { return max(1, pages - (old.pages - page)) }
        let section = old.sections.filter { $0.value <= page }.max { $0.value < $1.value }
        let start = section?.value ?? 1
        let rows = old.paperPages ?? [:]
        let anchor = rows.filter { $0.value >= start && $0.value <= page }
            .max { a, b in a.value == b.value ? a.key > b.key : a.value < b.value }
        if let anchor, let target = paperPages?[anchor.key] {
            let next = (Array((paperPages ?? [:]).values) + sections.values).filter { $0 > target }.min() ?? (pages + 1)
            return min(target + page - anchor.value, next - 1)
        }
        if let section, let target = sections[section.key] { return min(pages, target + page - start) }
        return min(page, pages)
    }

    func remap(_ page: Int, from old: Magazine) -> Int {
        if let anchor = old.readingAnchors[page]?.first, let target = self.page(containing: anchor) { return target }
        if let id = old.featuredID(on: page), let previous = old.featuredPages[id], let current = featuredPages[id] {
            return min(current.lowerBound + page - previous.lowerBound, current.upperBound)
        }
        return project(page, from: old)
    }
}
