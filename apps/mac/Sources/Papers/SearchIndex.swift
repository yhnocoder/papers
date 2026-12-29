import Foundation

struct SearchMatch: Sendable {
    let date: String
    let page: Int
    let run: Int
    let range: Range<Int>
    let title: String
    let headline: Bool
    let excerpt: String
    let emphasis: NSRange
}

actor SearchIndex {
    struct Entry {
        let spread: Int
        let run: Int
        let title: String
        let text: String
        let start: Int
        let right: Int
        let cuts: [Range<Int>]

        init(_ item: ReadingRun, spread: Int, index: Int, title: String) {
            self.spread = spread
            self.run = index
            self.title = title
            start = item.visible.lowerBound
            if let document = item.document {
                (text, cuts) = ReadingRun.projection(document, item.visible)
            } else {
                text = item.source.substring(with: NSRange(item.visible))
                cuts = []
            }
            if let i = item.frames.firstIndex(where: { $0.midX >= 728 }) {
                let frame = item.frames[i]
                right = i == 0 ? start : item.hit(CGPoint(x: frame.minX, y: frame.midY), i)
            } else { right = .max }
        }

        func source(_ offset: Int) -> Int {
            var result = start + offset
            for cut in cuts where cut.lowerBound <= result { result += cut.count }
            return result
        }

        func matches(_ query: String, date: String, into output: inout [SearchMatch]) {
            let value = text as NSString
            var cursor = 0
            while cursor < value.length {
                let hit = value.range(of: query, options: [.caseInsensitive, .widthInsensitive, .diacriticInsensitive],
                                      range: NSRange(location: cursor, length: value.length - cursor))
                guard hit.location != NSNotFound, hit.length > 0 else { break }
                cursor = NSMaxRange(hit)
                let lo = max(0, hit.location - 14)
                let hi = min(value.length, cursor + 55)
                let range = value.rangeOfComposedCharacterSequences(for: NSRange(location: lo, length: hi - lo))
                let excerpt = value.substring(with: range).replacingOccurrences(of: "\n", with: " ")
                let offset = source(hit.location)
                output.append(SearchMatch(date: date, page: spread + (offset >= right ? 1 : 0), run: run,
                    range: offset..<source(cursor), title: title, headline: text == title && start == 0 && cuts.isEmpty, excerpt: excerpt,
                    emphasis: NSRange(location: hit.location - range.location, length: hit.length)))
            }
        }
    }

    private var cache = [String: (TypesetPages, [Entry])]()

    func find(_ query: String, in editions: [Magazine]) throws -> [SearchMatch] {
        guard !query.isEmpty else { return [] }
        var headlines = [SearchMatch]()
        var results = [SearchMatch]()
        for issue in editions {
            guard let publication = issue.publication as? TypesetPages else { continue }
            if cache[issue.date]?.0 !== publication {
                var entries = [Entry]()
                let sections = issue.sections.sorted { $0.value > $1.value }
                for spread in stride(from: 1, through: issue.pages, by: 2) {
                    try Task.checkCancellation()
                    let selection = publication.readingSelection(on: spread)
                    for (index, run) in selection.runs.enumerated() {
                        let frame = run.frames[0]
                        let page = spread + (frame.midX >= 728 ? 1 : 0)
                        let id = selection.article(at: CGPoint(x: frame.midX, y: frame.midY))
                        let title = id.flatMap { publication.searchTitle($0) }
                            ?? sections.first { $0.value <= page }?.key ?? "目录"
                        entries.append(Entry(run, spread: spread, index: index, title: title))
                    }
                }
                cache[issue.date] = (publication, entries)
            }
            for entry in cache[issue.date]?.1 ?? [] {
                try Task.checkCancellation()
                if entry.text == entry.title {
                    entry.matches(query, date: issue.date, into: &headlines)
                } else {
                    entry.matches(query, date: issue.date, into: &results)
                }
            }
        }
        return headlines + results
    }
}

func checkReadingTools(_ issue: Magazine, source: EditionSource) throws {
    guard let publication = issue.publication as? TypesetPages else { throw CocoaError(.fileReadCorruptFile) }
    var links = Set<String>()
    var terms = 0
    var contexts = Set<String>()
    for page in 1...issue.pages {
        for target in publication.targets(on: page) {
            precondition(!target.frame.isEmpty && SpreadGeometry.page.contains(target.frame))
            switch target.action {
            case .term(let link):
                if let context = link.context { contexts.insert(context) }
                precondition(!link.entry.definition.isEmpty && source.terms[link.term] == link.entry)
                terms += 1
            case .translate: continue
            case .paper(let url):
                if url.isFileURL { continue }
                precondition(url.scheme?.lowercased() == "https" && url.host?.isEmpty == false)
                guard url.host == "arxiv.org" else { continue }
                if url.path.hasPrefix("/abs/") || url.path.hasPrefix("/pdf/") { links.insert(url.path) }
            }
        }
    }
    let expected = source.papers.filter { $0.tier != "out" }.flatMap { paper in
        ["abs", "pdf"].map { "/\($0)/\(paper.id)v\(paper.version)" }
    }
    let citations = source.papers.flatMap { paper in
        (paper.body ?? "").matches(of: #/\]\(https://arxiv\.org(/(?:abs|pdf)/[^)\s?#]+)/#).map { String($0.1) }
    }
    precondition(links == Set(expected).union(citations))
    let expectedContexts = source.papers.flatMap { $0.contexts.values.compactMap { $0 } }
    precondition(Set(expectedContexts) == contexts)
    var hits = 0
    for spread in stride(from: 1, through: issue.pages, by: 2) {
        let selection = publication.readingSelection(on: spread)
        for (index, run) in selection.runs.enumerated() {
            let entry = SearchIndex.Entry(run, spread: spread, index: index, title: "")
            let sample = String(entry.text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(6))
            guard !sample.isEmpty else { continue }
            var matches = [SearchMatch]()
            entry.matches(sample, date: issue.date, into: &matches)
            guard let match = matches.first else { throw CocoaError(.fileReadCorruptFile) }
            selection.selectMatch(match)
            precondition(issue.spread(match.page) == spread && !selection.rects.isEmpty)
            precondition(selection.text == sample.trimmingCharacters(in: .whitespacesAndNewlines))
            hits += 1
        }
    }
    print("Verified reading tools", issue.date, terms, "term regions", contexts.count, "contexts", links.count, "paper links", hits, "search selections")
}
