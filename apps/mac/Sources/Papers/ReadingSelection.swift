import AppKit
import MarkdownCore
import MarkdownUI

struct ReadingRun {
    let frames: [CGRect]
    let source: NSString
    let mapping: SourceMap
    let visible: Range<Int>
    let flow: MarkdownFlow?
    let document: MarkdownDocument?
    let hit: (CGPoint, Int) -> Int
    let rects: (Range<Int>) -> [CGRect]

    init?(_ fragment: MarkdownFragment, document: MarkdownDocument, x: CGFloat, y: CGFloat, flow: MarkdownFlow? = nil,
          blocks: Range<Int>? = nil, mapping: SourceMap) {
        let lines = blocks.map { range in fragment.lines.filter { range.contains($0.block) } } ?? fragment.lines
        let ranges = lines.filter { !$0.isRepeated }.map(\.source)
        guard let first = ranges.map(\.lowerBound).min(), let last = ranges.map(\.upperBound).max() else { return nil }
        self.mapping = mapping
        self.document = document
        self.flow = flow
        source = document.source as NSString
        visible = first..<last
        frames = lines.map { $0.frame.offsetBy(dx: x, dy: y) }
        hit = { point, index in
            let line = lines[index]
            let local = CGPoint(x: point.x - x, y: line.frame.midY)
            if case .text(let offset) = fragment.hit(local) {
                return min(line.source.upperBound, max(line.source.lowerBound, offset))
            }
            var lo = line.source.lowerBound
            var hi = line.source.upperBound
            while lo < hi {
                let mid = (lo + hi) / 2
                let edge = fragment.selectionRects(line.source.lowerBound..<(mid + 1)).last?.rect.maxX ?? 0
                if edge < local.x { lo = mid + 1 } else { hi = mid }
            }
            return lo
        }
        rects = { range in fragment.selectionRects(range).map { $0.rect.offsetBy(dx: x, dy: y) } }
    }

    private struct Line {
        let line: CTLine
        let frame: CGRect
        let range: Range<Int>

        static func read(_ frame: CTFrame, x: CGFloat, bottom: CGFloat) -> [Line] {
            let lines = CTFrameGetLines(frame) as! [CTLine]
            guard !lines.isEmpty else { return [] }
            var origins = [CGPoint](repeating: .zero, count: lines.count)
            CTFrameGetLineOrigins(frame, CFRange(), &origins)
            return zip(lines, origins).map { line, origin in
                var ascent: CGFloat = 0, descent: CGFloat = 0
                let width = CTLineGetTypographicBounds(line, &ascent, &descent, nil)
                let box = CGRect(x: x + origin.x, y: bottom - origin.y - ascent, width: width, height: ascent + descent)
                let span = CTLineGetStringRange(line)
                return Line(line: line, frame: box, range: span.location..<(span.location + span.length))
            }
        }
    }

    init?(_ label: OverviewLayout.Text, x: CGFloat) {
        if let rich = label.rich {
            self.init(rich.fragment, document: rich.flow.document, x: x + label.rect.minX, y: label.rect.minY,
                      flow: rich.flow, mapping: .identity("label", rich.flow.document.source))
            return
        }
        let setter = CTFramesetterCreateWithAttributedString(label.string)
        let box = CGRect(origin: .zero, size: label.rect.size).insetBy(dx: 0, dy: -4)
        let frame = CTFramesetterCreateFrame(setter, CFRange(), CGPath(rect: box, transform: nil), nil)
        self.init(label.string.string, lines: Line.read(frame, x: x + label.rect.minX, bottom: label.rect.minY + box.height))
    }

    private init?(_ text: String, lines: [Line]) {
        guard let first = lines.first, let last = lines.last else { return nil }
        mapping = .identity("label", text)
        source = text as NSString
        document = nil
        flow = nil
        visible = first.range.lowerBound..<last.range.upperBound
        frames = lines.map(\.frame)
        hit = { point, index in
            let item = lines[index]
            let x = point.x - item.frame.minX
            if x <= 0 { return item.range.lowerBound }
            if x >= item.frame.width { return item.range.upperBound }
            let offset = CTLineGetStringIndexForPosition(item.line, CGPoint(x: x, y: 0))
            return offset == kCFNotFound ? item.range.upperBound : offset
        }
        rects = { range in
            lines.compactMap { item in
                let span = range.clamped(to: item.range)
                guard !span.isEmpty else { return nil }
                let start = CTLineGetOffsetForStringIndex(item.line, span.lowerBound, nil)
                let end = CTLineGetOffsetForStringIndex(item.line, span.upperBound, nil)
                return CGRect(x: item.frame.minX + start, y: item.frame.minY, width: end - start, height: item.frame.height)
            }
        }
    }

    func plain(_ span: Range<Int>) -> String {
        guard let document else { return source.substring(with: NSRange(span)).trimmingCharacters(in: .whitespacesAndNewlines) }
        return Self.plain(document, span)
    }

    static func plain(_ document: MarkdownDocument, _ range: Range<Int>? = nil) -> String {
        let span = range ?? 0..<document.source.utf16.count
        return projection(document, span).text.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func projection(_ document: MarkdownDocument, _ span: Range<Int>) -> (text: String, cuts: [Range<Int>]) {
        let value = (document.source as NSString).substring(with: NSRange(span))
        let result = NSMutableString(string: value)
        var cuts = hidden(in: document, span: span)
        for match in value.matches(of: /\$([\^_])(?:\{([0-9]+)\}|([0-9]))\$/) {
            guard let number = match.2 ?? match.3 else { continue }
            let full = NSRange(match.range, in: value)
            let part = NSRange(number.startIndex..<number.endIndex, in: value)
            let start = span.lowerBound + full.location
            let end = start + full.length
            guard !cuts.contains(where: { $0.overlaps(start..<end) }) else { continue }
            let digits = Array(match.1 == "^" ? "⁰¹²³⁴⁵⁶⁷⁸⁹" : "₀₁₂₃₄₅₆₇₈₉")
            let replacement = String(number.compactMap { $0.wholeNumberValue.map { digits[$0] } })
            result.replaceCharacters(in: full, with: replacement + String(repeating: " ", count: full.length - part.length))
            cuts.append((start + part.length)..<end)
        }
        cuts.sort { $0.lowerBound < $1.lowerBound }
        for cut in cuts.reversed() {
            result.deleteCharacters(in: NSRange(location: cut.lowerBound - span.lowerBound, length: cut.count))
        }
        return (result as String, cuts)
    }

    static func markdown(_ document: MarkdownDocument, _ span: Range<Int>) -> String {
        let source = document.source as NSString
        func slice(_ range: Range<Int>) -> String { source.substring(with: NSRange(range)) }
        var prefix = "", suffix = ""
        func visit(_ nodes: [MDInline]) {
            for node in nodes where node.range.overlaps(span) {
                guard let inner = node.inner, inner.overlaps(span) else { continue }
                if node.range.lowerBound < span.lowerBound {
                    prefix += slice(node.range.lowerBound..<min(inner.lowerBound, span.lowerBound))
                }
                if node.range.upperBound > span.upperBound {
                    suffix = slice(max(inner.upperBound, span.upperBound)..<node.range.upperBound) + suffix
                }
                visit(node.children)
            }
        }
        for block in document.blocks where block.range.overlaps(span) {
            let runs = MarkdownEditing.runs(of: block, in: document)
            if case .heading = block.kind, let first = runs.first, span.lowerBound == first.first {
                prefix += slice(block.range.lowerBound..<first.first)
            }
            for run in runs { visit(run.inlines) }
        }
        return (prefix + slice(span) + suffix).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func hidden(in document: MarkdownDocument, span: Range<Int>) -> [Range<Int>] {
        var cuts = [Range<Int>]()
        func remove(_ range: Range<Int>) {
            let cut = range.clamped(to: span)
            if !cut.isEmpty { cuts.append(cut) }
        }
        for block in document.blocks.reversed() where block.range.overlaps(span) {
            let runs = MarkdownEditing.runs(of: block, in: document)
            if case .heading = block.kind, let last = runs.last { remove(last.last..<block.range.upperBound) }
            for run in runs.reversed() {
                for marker in MarkdownEditing.hidden(run.inlines, head: nil).reversed() where !marker.atom {
                    remove(marker.range)
                }
            }
            if case .heading = block.kind, let first = runs.first { remove(block.range.lowerBound..<first.first) }
        }
        return cuts
    }
}

struct ArticleArea {
    let id: String
    let frame: CGRect
}

final class ReadingSelection {
    let runs: [ReadingRun]
    private struct Hit {
        let index: Int
        let span: Range<Int>
    }
    private var anchor: Hit?
    private var head: Hit?
    private var clicks = 1

    let areas: [ArticleArea]
    private let fullText: (String, Bool) -> String
    private var whole: String?

    init(_ runs: [ReadingRun], areas: [ArticleArea], fullText: @escaping (String, Bool) -> String) {
        self.runs = runs
        self.areas = areas
        self.fullText = fullText
    }

    func article(at point: CGPoint) -> String? {
        areas.first { $0.frame.contains(point) }?.id
    }

    private func article(for run: ReadingRun) -> String? {
        let frame = run.frames[0]
        return article(at: CGPoint(x: frame.midX, y: frame.midY))
    }

    func current(at point: CGPoint?, right: Bool) -> String? {
        if let anchor, let id = article(for: runs[anchor.index]) { return id }
        if let point, let id = article(at: point) { return id }
        return whole ?? areas.first { ($0.frame.midX >= 728) == right }?.id ?? areas.first?.id
    }

    func selectMatch(_ match: SearchMatch) {
        guard runs.indices.contains(match.run), runs[match.run].visible.overlaps(match.range) else { return }
        clear()
        clicks = 1
        anchor = Hit(index: match.run, span: match.range.lowerBound..<match.range.lowerBound)
        head = Hit(index: match.run, span: match.range.upperBound..<match.range.upperBound)
    }

    func selectArticle(_ id: String) {
        clear()
        whole = id
    }


    private func locate(_ point: CGPoint, dragging: Bool) -> Hit? {
        var best = dragging ? CGFloat.infinity : 10
        var closest: (Int, Int)?
        for (i, run) in runs.enumerated() {
            for (j, rect) in run.frames.enumerated() {
                let dx = max(0, rect.minX - point.x, point.x - rect.maxX)
                let dy = max(0, rect.minY - point.y, point.y - rect.maxY)
                let distance = dx * dx + dy * dy
                if distance < best { best = distance; closest = (i, j) }
            }
        }
        guard let (i, j) = closest else { return nil }
        let run = runs[i]
        let offset = max(0, min(run.source.length, run.hit(point, j)))
        var span = offset..<offset
        if clicks >= 2, run.source.length > 0 {
            var index = min(offset, run.source.length - 1)
            if offset > run.visible.lowerBound {
                let previous = run.source.rangeOfComposedCharacterSequence(at: offset - 1)
                let boxes = run.rects(previous.location..<NSMaxRange(previous))
                if boxes.contains(where: { $0.contains(point) }) { index = previous.location }
            }
            func whitespace(_ i: Int) -> Bool {
                guard let scalar = Unicode.Scalar(run.source.character(at: i)) else { return false }
                return CharacterSet.whitespacesAndNewlines.contains(scalar)
            }
            if whitespace(index) {
                if index > 0 && !whitespace(index - 1) { index -= 1 }
                else if index + 1 < run.source.length { index += 1 }
            }
            let range = clicks == 2 ? NSAttributedString(string: run.source as String).doubleClick(at: index)
                : run.source.paragraphRange(for: NSRange(location: index, length: 0))
            span = (range.location..<NSMaxRange(range)).clamped(to: run.visible)
        }
        return Hit(index: i, span: span)
    }

    func begin(_ point: CGPoint, clicks: Int, extending: Bool) -> Bool {
        self.clicks = clicks
        guard let hit = locate(point, dragging: false) else { return false }
        whole = nil
        if !extending || anchor == nil { anchor = hit }
        head = hit
        return true
    }

    func clear() { anchor = nil; head = nil; whole = nil }

    func extend(_ point: CGPoint) { head = locate(point, dragging: true) }

    private var pieces: [(ReadingRun, Range<Int>)] {
        if let whole {
            return runs.filter { article(for: $0) == whole }.map { ($0, $0.visible) }
        }
        guard let anchor, let head else { return [] }
        let (a, b) = anchor.index <= head.index ? (anchor, head) : (head, anchor)
        if a.index == b.index {
            let range = min(a.span.lowerBound, b.span.lowerBound)..<max(a.span.upperBound, b.span.upperBound)
            let run = runs[a.index]
            if clicks >= 3, let flow = run.flow, !range.isEmpty {
                let paragraph = run.source.paragraphRange(for: NSRange(range))
                let whole = paragraph.location..<NSMaxRange(paragraph)
                return runs.compactMap { other in
                    guard other.flow === flow, other.visible.overlaps(whole) else { return nil }
                    return (other, whole.clamped(to: other.visible))
                }
            }
            return range.isEmpty ? [] : [(run, range)]
        }
        let flow = runs[a.index].flow
        let continuous = flow != nil && flow === runs[b.index].flow
        return (a.index...b.index).compactMap { index in
            let run = runs[index]
            if continuous && run.flow !== flow { return nil }
            let lo = index == a.index ? a.span.lowerBound : run.visible.lowerBound
            let hi = index == b.index ? b.span.upperBound : run.visible.upperBound
            return lo < hi ? (run, lo..<hi) : nil
        }
    }

    struct Passage: Equatable {
        struct Anchor: Codable {
            let encoding: String
            let spans: [SourceMap.Span]
        }
        let article: String?
        let quote: String
        let spans: [SourceMap.Span]
        var anchor: Anchor { Anchor(encoding: "utf16", spans: spans) }
    }

    var passage: Passage? {
        let selected = pieces
        guard let first = selected.first else { return nil }
        let id = article(for: first.0)
        guard selected.allSatisfy({ article(for: $0.0) == id }) else { return nil }
        let quote = selected.contains { $0.0.mapping.expandingTerms($0.1) != $0.1 }
            ? selected.map { $0.0.plain($0.0.mapping.expandingTerms($0.1)) }.joined(separator: "\n\n")
            : text
        guard !quote.isEmpty else { return nil }
        let spans = selected.flatMap { $0.0.mapping.spans($0.1) }
        guard !spans.isEmpty else { return nil }
        return Passage(article: id, quote: quote, spans: spans)
    }

    func rects(for passage: Passage) -> [CGRect] {
        runs.flatMap { run -> [CGRect] in
            guard article(for: run) == passage.article else { return [] }
            return passage.spans.flatMap { span -> [CGRect] in
                run.mapping.ranges(span).filter { run.visible.overlaps($0) }.flatMap {
                    run.rects($0.clamped(to: run.visible))
                }
            }
        }
    }

    var rects: [CGRect] { pieces.flatMap { $0.rects($1) } }
    var text: String { selectedText(markdown: false) }

    func selectedText(markdown: Bool) -> String {
        if let whole { return fullText(whole, markdown) }
        var groups = [(ReadingRun, Range<Int>)]()
        for (run, span) in pieces {
            if let (prior, range) = groups.last, let flow = run.flow, flow === prior.flow,
               range.upperBound >= span.lowerBound ||
               run.source.substring(with: NSRange(range.upperBound..<span.lowerBound)).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                groups[groups.count - 1].1 = range.lowerBound..<max(range.upperBound, span.upperBound)
            } else { groups.append((run, span)) }
        }
        return groups.map { run, span in
            if markdown, let document = run.document { return ReadingRun.markdown(document, span) }
            return run.plain(span)
        }.filter { !$0.isEmpty }.joined(separator: "\n\n")
    }

    func copy(to board: NSPasteboard, article: String? = nil, markdown: Bool = false) {
        let value = article.map { fullText($0, markdown) } ?? selectedText(markdown: markdown)
        guard !value.isEmpty else { return }
        board.clearContents()
        board.setString(value, forType: .string)
    }
}

func checkSelection(_ issue: Magazine, sample: Bool = false) throws {
    guard let publication = issue.publication as? TypesetPages else { throw CocoaError(.fileReadCorruptFile) }
    let excerpt = MarkdownDocument("**初始化** [TTT 层](https://arxiv.org)\n\n第二段")
    precondition(ReadingRun.markdown(excerpt, 3..<11) == "**始化** [TT](https://arxiv.org)")
    precondition(ReadingRun.markdown(excerpt, 9..<excerpt.source.utf16.count) == "[TTT 层](https://arxiv.org)\n\n第二段")
    var checked = 0
    var articles = [String: String]()
    for spread in stride(from: sample ? 3 : 1, through: sample ? 3 : issue.pages, by: 2) {
        let selection = publication.readingSelection(on: spread)
        let runs = selection.runs
        for area in selection.areas {
            let point = CGPoint(x: area.frame.midX, y: area.frame.midY)
            precondition(selection.article(at: point) == area.id)
            selection.selectArticle(area.id)
            let value = selection.text
            precondition(!value.isEmpty && !selection.rects.isEmpty)
            if let title = issue.articles.first(where: { $0.id == area.id })?.title {
                precondition(value.hasPrefix(ReadingRun.plain(MarkdownDocument(title))))
            }
            if let previous = articles.updateValue(value, forKey: area.id) { precondition(previous == value) }
            for box in selection.rects where box.width > 0 {
                let center = CGPoint(x: box.midX, y: box.midY)
                if let id = selection.article(at: center) { precondition(id == area.id) }
            }
        }
        selection.clear()
        for run in runs {
            precondition(run.visible.lowerBound >= 0 && run.visible.upperBound <= run.source.length)
            guard let first = run.frames.first, let last = run.frames.last, first.width > 25, last.width > 15 else { continue }
            let a = CGPoint(x: first.minX + 1, y: first.midY)
            let b = CGPoint(x: last.maxX - 1, y: last.midY)
            precondition(selection.begin(a, clicks: 1, extending: false))
            selection.extend(b)
            let value = selection.text
            precondition(selection.begin(b, clicks: 1, extending: false))
            selection.extend(a)
            precondition(selection.text == value)
            if !value.isEmpty && !selection.rects.isEmpty {
                checked += 1
                if let passage = selection.passage {
                    let anchor = try JSONDecoder().decode(ReadingSelection.Passage.Anchor.self, from: JSONEncoder().encode(passage.anchor))
                    let restored = ReadingSelection.Passage(article: passage.article, quote: passage.quote, spans: anchor.spans)
                    precondition(!selection.rects(for: restored).isEmpty)
                }
            }
            if let flow = run.flow, let next = runs.last(where: { $0.flow === flow }),
               next.visible.lowerBound > run.visible.lowerBound, let end = next.frames.last {
                precondition(selection.begin(a, clicks: 1, extending: false))
                selection.extend(CGPoint(x: end.maxX - 1, y: end.midY))
                let rects = selection.rects
                precondition(rects.contains { $0.intersects(first) })
                precondition(rects.contains { $0.intersects(end) })
                if first.midX < 728 && end.midX > 728 {
                    precondition(rects.contains { $0.midX < 728 } && rects.contains { $0.midX > 728 })
                }
                precondition(!selection.text.contains("![](figures/"))
            }
        }
    }
    precondition(checked > 0)
    if !sample { precondition(Set(articles.keys) == Set(issue.paperPages?.keys.map { $0 } ?? [])) }
    print("Verified selection", issue.date, checked, "runs", articles.count, "articles")
}
