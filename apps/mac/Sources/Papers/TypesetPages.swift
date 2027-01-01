import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

final class TypesetPages: NativePublication, @unchecked Sendable {
    struct Opening: Sendable {
        let mark: ReadingMark?
        let show: @Sendable (Magazine, Int) -> Void
    }

    private var opening: Opening?
    private let source: EditionSource
    fileprivate let cacheFolder: URL?
    private var pending = [Int: PendingGroup]()
    var restoredPagination: Bool { !pending.isEmpty }

    private final class PendingGroup {
        let group: PaginationCache.Group
        let lock = NSLock()
        var layout: TypesetPages?

        init(_ group: PaginationCache.Group) { self.group = group }
    }

    private func layout(on page: Int) throws -> TypesetPages {
        guard let entry = pending[page] else { return self }
        return try entry.lock.withLock {
            if let layout = entry.layout { return layout }
            let layout = TypesetPages(copying: self, source: source)
            switch entry.group.part {
            case .stories, .digest:
                layout.book.articles = []
                layout.book.paperPages = nil
            default: break
            }
            layout.book.plates = [:]
            layout.book.readingAnchors = [:]
            layout.book.links = [:]
            let end = try layout.place(entry.group.part, at: entry.group.first)
            guard end == entry.group.last else { throw MagazineError("第 \(page) 页排版已变化") }
            layout.resolveDestinations()
            entry.layout = layout
            return layout
        }
    }

    func prepareSpread(_ page: Int) {
        guard restoredPagination else { return }
        let starts = Set((page - 1...page + 2).compactMap { pending[$0]?.group.first })
        for number in starts {
            Task.detached(priority: .userInitiated) { [self] in _ = try? layout(on: number) }
        }
    }

    func targets(on page: Int) -> [Target] {
        (try? layout(on: page).targets[page]) ?? []
    }

    private var book: Magazine
    private var labels = [Int: String]()
    private var hasCover: Bool { source.hasCover }
    private var matter = [Int: Sheet]()
    private var destinations = [Destination]()
    func isIndex(_ page: Int) -> Bool { (try? layout(on: page).matter[page]?.isIndex) == true }
    func guideLinks(on page: Int) -> [[CGRect]] { (try? layout(on: page).matter[page]?.links) ?? [] }
    private let fullIssue: Bool
    private let roman: CTFontDescriptor
    private typealias Text = OverviewLayout.Text
    private struct Figure {
        let at: Int
        let file, label, description: String
        let terms: [Reference]
        var size: CGSize
        let mapping: SourceMap
        let caption: MarkdownFragment
        var height: CGFloat { size.height + 28 + caption.usedHeight + 14 }
    }
    private struct Plate {
        let figure: Figure
        let box: CGRect
        var image: CGRect {
            CGRect(x: box.midX - figure.size.width / 2, y: box.minY + 10, width: figure.size.width, height: figure.size.height)
        }
        var captionY: CGFloat { image.maxY + 18 }
    }
    private struct Portion {
        let id: String
        let header: [Text]
        let rules: [CGFloat]
        let plates: [Plate]
        let top: CGFloat
        let flow: MarkdownFlow
        let body: MarkdownFragment
        let y: CGFloat
        var bottom: CGFloat { y + body.usedHeight }
    }
    private let headline: CTFontDescriptor
    private let indexFont: NSFont
    private let italic: CTFontDescriptor
    private let bylineFont: NSFont
    private let folioFont: NSFont
    private let figureFont: NSFont
    private let web: PrintedPages
    private let resources: ArticleResources
    private var pages = [Int: [Portion]]()
    private struct Prepared {
        let mapping: SourceMap
        let flow: MarkdownFlow
        let figures: [Figure]
        let terms: [Reference]
        let body: [String]
    }
    struct Target {
        let frame: CGRect
        let action: Action
        enum Action: Equatable {
            case term(GlossaryLink)
            case paper(URL)
            case translate(String)
        }
    }
    private var targets = [Int: [Target]]()
    private typealias Reference = (id: String, range: Range<Int>)
    private var prepared = [String: Prepared]()
    private var theme = MarkdownTheme.sample(dark: false)
    private var captionTheme: MarkdownTheme
    private(set) var spreads = [Int]()

    private init(copying base: TypesetPages, source: EditionSource) {
        self.source = source
        cacheFolder = base.cacheFolder
        book = base.book
        book.source = source
        fullIssue = true
        headline = base.headline
        indexFont = base.indexFont
        roman = base.roman
        italic = base.italic
        bylineFont = base.bylineFont
        folioFont = base.folioFont
        figureFont = base.figureFont
        web = base.web
        resources = base.resources
        theme = base.theme
        captionTheme = base.captionTheme
    }

    init(_ issue: Magazine, complete: Bool = false, spaced: Bool = false, cache: URL? = nil,
         opening: Opening? = nil, onMiss: (@Sendable () -> Void)? = nil) throws {
        cacheFolder = cache
        guard let source = issue.source, source.date == issue.date else { throw CocoaError(.fileReadCorruptFile) }
        self.source = source
        var issue = issue
        issue.publication = nil
        book = issue
        book.spacedParagraphs = spaced
        fullIssue = complete
        web = PrintedPages(issue)
        resources = ArticleResources(math: try MarkdownAssets.engines())
        let fonts = try TypesetFonts.shared.get()
        roman = fonts.roman
        headline = fonts.headline
        indexFont = fonts.indexFont
        italic = fonts.italic
        bylineFont = fonts.bylineFont
        folioFont = fonts.folioFont
        figureFont = fonts.figureFont
        theme.typography.fonts.body = [fonts.family, "Noto Serif SC", "Songti SC"]
        theme.typography.fonts.headings = Array(repeating: ["Noto Serif SC", "Songti SC"], count: 6)
        theme.typography.metrics.bodySize = 14.5
        theme.typography.metrics.strongWeight = 700
        theme.typography.metrics.lineHeight = 1.74
        theme.typography.metrics.paragraphGap = 0
        theme.typography.metrics.headingSizes[1] = 15 / 14.5
        theme.typography.metrics.headingMargins[1] = [25.23, 0]
        theme.typography.metrics.headingLineHeights[1] = 25.23 / 15
        theme.typography.metrics.headingWeight = 900
        theme.typography.paragraphs.body = .publication
        theme.typography.paragraphs.body.firstLineIndentEms = 2
        theme.typography.paragraphs.body.hangsPunctuation = false
        theme.typography.paragraphs.list.alignment = .justified
        theme.palette.colors.ink = MDColor(hex: "#2a2722")
        theme.palette.colors.heading = MDColor(hex: "#1b1916")
        theme.palette.marks.highlight = MDColor(hex: "#f4cdb8")
        captionTheme = theme
        captionTheme.typography.paragraphs.body = ParagraphStyle()
        captionTheme.typography.metrics.bodySize = 12
        captionTheme.typography.metrics.lineHeight = 1.5
        captionTheme.palette.colors.ink = MDColor(hex: "#6f685c")
        if spaced {
            theme.typography.paragraphs.body.firstLineIndentEms = 0
            theme.typography.metrics.paragraphGap = theme.typography.metrics.lineHeight / 2
        }
        if complete {
            self.opening = opening
            defer { self.opening = nil }
            try assemble(onMiss: onMiss)
            return
        }
        for (first, ids) in [(3, ["2612.16829"]), (19, ["2612.16206", "2612.16393", "2612.16518"])] {
            var page = first
            for id in ids {
                guard let paper = source.papers.first(where: { $0.id == id }) else { throw CocoaError(.fileReadCorruptFile) }
                let category = issue.articles.first { $0.id == id }?.note?.category ?? "模型 · Agent"
                try compose(paper, category: category, featured: first == 3, page: &page)
            }
            spreads += stride(from: first, through: max(first + 5, page), by: 2)
        }
    }

    private func originalBody(_ note: EditionSource.Paper) -> String? {
        if let source = note.sourceBody { return source }
        guard !note.figures.isEmpty, let revision = note.revision,
              revision.wholeMatch(of: /[a-f0-9]{64}/) != nil,
              !note.reference.contains("/") else { return nil }
        struct Original: Decodable { let body: String }
        let file = book.resource("papers/\(note.reference.prefix(4))/\(note.reference)/\(revision).json")
        guard let data = try? Data(contentsOf: file) else { return nil }
        return try? JSONDecoder().decode(Original.self, from: data).body
    }

    private func prepare(_ note: EditionSource.Paper, typography: MarkdownTypography, featured: Bool = false) throws -> Prepared {
        guard let source = note.body else { throw MagazineError("缺少 \(note.reference) 的正文") }
        let archived = originalBody(note)
        let original = archived ?? source
        let blocks = MarkdownDocument(source).blocks
        let originals = original == source ? blocks : MarkdownDocument(original).blocks
        guard originals.count == blocks.count else { throw MagazineError("笔记原稿与排版稿不一致") }
        let base = SourceMap(archived == nil && !note.figures.isEmpty ? "published_body" : "body", original)
        var mapping = base
        var body = ""
        var terms = [Reference]()
        var position = 0
        var figures = [Figure]()
        var layout = resources
        let compact = !featured && note.hasSingleColumnFigure
        var pairs = Array(zip(blocks, originals))
        if compact, let first = pairs.firstIndex(where: { block, _ in
            if case .atom(.image) = block.inlines.first?.kind { return block.inlines.count == 1 }
            return false
        }) {
            let lead = pairs.remove(at: first)
            pairs.insert(lead, at: 0)
        }
        for (block, saved) in pairs {
            let start = saved.range.lowerBound
            if block.inlines.count == 1, case .atom(.image(let img)) = block.inlines.first?.kind {
                guard let image = note.figures[img.src], image.width > 0, image.height > 0 else {
                    throw MagazineError("缺少 \(note.reference) 的插图 \(img.src)")
                }
                let w = CGFloat(image.width), h = CGFloat(image.height)
                let single = featured ? (w <= 298.5 || w < h) : image.percent == 50
                let width: CGFloat = single ? 298.5 : 628
                let target = featured || single ? width - 24 : 604 * CGFloat(image.percent) / 100
                let scale = featured || image.displayWidth == nil ? min(1, target / w, 480 / h) : target / w
                let alt = featured && img.alt.hasPrefix("原文图") ? String(img.alt.dropFirst(2)) : img.alt
                let prefix = alt.prefixMatch(of: /^(图\s*[0-9]+(?:[a-zA-Z]|\([a-zA-Z]\))?)\s*[：:]\s*/)
                let label = prefix.map { String($0.1) } ?? "图 \(figures.count + 1)"
                let raw = String(alt.dropFirst(prefix?.0.count ?? 0))
                var captionMap = base
                var description = ""
                let savedText = (original as NSString).substring(with: NSRange(saved.range)) as NSString
                let opening = savedText.range(of: "![")
                guard opening.location != NSNotFound else { throw MagazineError("图片说明缺少原文位置") }
                let offset = start + NSMaxRange(opening) + img.alt.utf16.count - raw.utf16.count
                let refs = try references(in: raw, at: offset, body: &description, mapping: &captionMap)
                var style = captionTheme.typography
                let labelWidth = (label as NSString).size(withAttributes: [.font: figureFont, .kern: 0.9]).width
                style.paragraphs.body.firstLineIndentEms = max(38, ceil(labelWidth) + 8) / style.metrics.bodySize
                let caption = MarkdownFlow(MarkdownDocument(description), typography: style, resources: resources)
                    .fill(MarkdownRegion(width: width, height: .infinity))
                let maxHeight = 829 - caption.usedHeight - 42
                let fitted = compact ? min(scale, maxHeight / h) : scale
                let size = CGSize(width: w * fitted, height: h * fitted)
                let figure = Figure(at: position, file: img.src, label: label, description: description,
                                    terms: refs, size: size, mapping: captionMap, caption: caption)
                figures.append(figure)
                if featured || compact {
                    layout.sizes[img.src] = CGSize(width: width, height: figure.height)
                    if position > 0 { body += "\n\n" }
                    body += "![](\(img.src))"
                    position += 1
                }
            } else {
                if position > 0 { body += "\n\n" }
                let raw = (original as NSString).substring(with: NSRange(saved.range))
                terms += try references(in: raw, at: start, body: &body, mapping: &mapping)
                position += 1
            }
        }
        guard Set(figures.map(\.file)) == Set(note.figures.keys) else {
            throw MagazineError("\(note.reference) 的插图与清单不符")
        }
        var typography = typography
        if featured {
            typography.metrics.tableMinWidth = 628
            typography.metrics.tableSize = 13 / 14.5
            typography.metrics.cellPadding = [4, 6]
            typography.metrics.tableMargin = 10
            typography.metrics.imageMargin = 8
        }
        let sizes = layout.sizes
        let flow = MarkdownFlow(MarkdownDocument(body), typography: typography, resources: layout) { block in
            var rule = BlockRule()
            if featured, case .table(let table) = block.kind {
                if table.align.count >= 3 { rule.span = .all }
                rule.keepTogether = true
            } else if case .atom(.image(let image)) = block.inlines.first?.kind, let size = sizes[image.src] {
                rule.span = size.width > 298.5 ? .all : .column
                rule.minimumScale = 1
            }
            return rule
        }
        return Prepared(mapping: mapping, flow: flow, figures: figures, terms: terms,
                        body: flow.document.blocks.map { $0.plainText() }.filter { !$0.isEmpty })
    }

    private func compose(_ paper: EditionSource.Paper, category: String, featured: Bool, page: inout Int) throws {
        try Task.checkCancellation()
        let article = try prepared[paper.id] ?? prepare(paper, typography: theme.typography, featured: featured)
        let inline = featured || paper.hasSingleColumnFigure
        let (flow, figures, terms) = (article.flow, article.figures, article.terms)
        prepared[paper.id] = article
        func columns(_ h: CGFloat) -> MarkdownRegion {
            MarkdownRegion(width: 628, height: h, columns: 2, gap: 31)
        }
        var cursor = MarkdownPosition.start
        var nextFigure = 0
        while true {
            let previous = pages[page]?.last?.bottom
            var y: CGFloat = previous.map { $0 + 38 } ?? 65
            var header = [Text]()
            var rules = [CGFloat]()
            if cursor == .start {
                let size: CGFloat = featured ? 27 : 22
                let title = Text(paper.title, markdown: true, font: CTFontCreateWithFontDescriptor(headline, size, nil),
                                 color: .paperInk, x: 0, y: y, width: 628, lineHeight: featured ? 34 : 28.6, balance: true, kern: size / 100)
                let english = Text(paper.originalTitle, markdown: true, font: CTFontCreateWithFontDescriptor(italic, 14.5, nil),
                                   color: .paperMuted, x: 0, y: title.rect.maxY + 6, width: 628, lineHeight: 20.3)
                y = english.rect.maxY + 10
                rules += [y, y + 32]
                let authors = paper.authors.components(separatedBy: ", ")
                let who = authors[0] + (authors.count > 1 ? " 等 \(authors.count) 人" : "")
                let sans = bylineFont
                header = [title, english, Text(who, font: sans, color: .paperMuted, x: 0, y: y + 8)]
                var edge: CGFloat = 628
                let translation: FeatureTranslation? = featured && book.folder.lastPathComponent == "objects"
                    ? .saved(paper.reference, in: book.folder.deletingLastPathComponent()) : nil
                for label in ["en", paper.reference, translation?.label, category].compactMap({ $0 }) {
                    let kern: CGFloat = label == category ? 0.96 : 0
                    let w = ceil((label as NSString).size(withAttributes: [.font: sans, .kern: kern]).width) + 1
                    edge -= w
                    header.append(Text(label, font: sans, color: kern == 0 ? .paperInk : .paperMuted, x: edge, y: y + 8, kern: kern))
                    edge -= 14
                }
                if let translation {
                    let frame = header[5].rect.offsetBy(dx: page.isMultiple(of: 2) ? 64 : 36, dy: 0)
                    let action: Target.Action
                    if case .ready(let url) = translation { action = .paper(url) }
                    else { action = .translate(paper.id) }
                    targets[page, default: []].append(Target(frame: frame, action: action))
                }
                y += 49
                if let previous { rules.append(previous + 19) }
            }
            let metrics = theme.typography.metrics
            let minimumBody = 4 * metrics.bodySize * metrics.lineHeight
            let space = 894 - y
            let lead = nextFigure < figures.count ? figures[nextFigure] : nil
            if previous != nil && space < minimumBody + (lead?.height ?? 0) {
                finished(through: page)
                page += 1
                continue
            }
            var figure = inline ? nil : lead
            if var candidate = figure, candidate.height + minimumBody > space {
                let height = space - minimumBody - (candidate.height - candidate.size.height)
                guard height > 0 else { throw MagazineError("\(paper.reference) 的图注过长") }
                candidate.size.width *= height / candidate.size.height
                candidate.size.height = height
                figure = candidate
            }
            let available = 894 - y - (figure?.height ?? 0)
            var body = flow.fill(columns(max(0, available)), from: cursor, following: columns(829))
            let remaining = figures.count - nextFigure
            if !inline && remaining > 1 && body.isFinished {
                body = flow.fill(columns(body.usedHeight / CGFloat(remaining)), from: cursor, following: columns(829))
            }
            if previous != nil && body.isEmpty {
                finished(through: page)
                page += 1
                continue
            }
            guard !body.isEmpty, body.end != cursor else { throw MagazineError("第 \(page) 页无法容纳 \(paper.reference) 的正文") }
            var plates = [Plate]()
            if let figure {
                plates.append(Plate(figure: figure, box: CGRect(x: 0, y: y, width: 628, height: figure.height)))
            }
            let bodyY = y + (figure?.height ?? 0)
            for slot in body.images where inline {
                guard nextFigure + plates.count < figures.count,
                      figures[nextFigure + plates.count].file == slot.src else {
                    throw MagazineError("插图顺序错误：\(slot.src)")
                }
                plates.append(Plate(figure: figures[nextFigure + plates.count], box: slot.frame.offsetBy(dx: 0, dy: bodyY)))
            }
            nextFigure += plates.count
            if fullIssue {
                let left: CGFloat = page.isMultiple(of: 2) ? 64 : 36
                labels[page] = featured ? "Featured" : "Interested"
                if let title = header.first {
                    let heading = title.rect.offsetBy(dx: left, dy: 0)
                    var metadata = Magazine.Note(heading: heading, english: paper.originalTitle,
                        authors: header[2].string.string, category: category,
                        body: article.body)
                    metadata.version = paper.version
                    let summary = paper.summary ?? article.body.first ?? ""
                    book.articles.append(Magazine.Article(id: paper.id, title: paper.title, page: page,
                        summary: summary, figure: figures.first?.file, note: featured ? nil : metadata))
                    book.paperPages?[paper.id] = page
                }
                for plate in plates {
                    let fig = plate.figure
                    book.plates[page, default: []].append(Magazine.Plate(file: fig.file, frame: plate.image.offsetBy(dx: left, dy: 0),
                        label: fig.label, caption: MarkdownDocument(fig.description).blocks.map { $0.plainText() }.joined()))
                    register(fig.terms, page, fig.caption, paper: paper, x: plate.box.minX, y: plate.captionY)
                }
            }
            if !header.isEmpty { registerLinks(paper, page, pdf: header[3].rect, abstract: header[4].rect) }
            anchor(page, body, article.mapping, paper: paper.id)
            register(terms, page, body, paper: paper, y: bodyY)
            pages[page, default: []].append(Portion(id: paper.id, header: header, rules: rules, plates: plates, top: y,
                                                  flow: flow, body: body, y: bodyY))
            if body.isFinished { break }
            cursor = body.end
            finished(through: page)
            page += 1
        }
        guard nextFigure == article.figures.count else { throw MagazineError("\(paper.reference) 有 \(article.figures.count - nextFigure) 张图未排入") }
    }

    func draw(_ page: Int, in ctx: CGContext) throws {
        if pending[page] != nil { return try layout(on: page).draw(page, in: ctx) }
        let portions = pages[page] ?? []
        if !fullIssue && portions.isEmpty {
            if !spreads.contains((page - 1) / 2 * 2 + 1) { try web.draw(page, in: ctx) }
            return
        }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        ctx.saveGState()
        defer { ctx.restoreGState(); NSGraphicsContext.restoreGraphicsState() }
        if page == 1 && hasCover {
            let font = CTFontCreateWithFontDescriptor(roman, 27.5, nil)
            IssueCover(date: source.date).draw(in: SpreadGeometry.page, reading: false, context: ctx, font: font, fullPage: true)
            return
        }
        let left = !page.isMultiple(of: 2)
        ctx.translateBy(x: left ? 36 : 64, y: 0)
        let section = labels[page] ?? (fullIssue ? "" : page < 19 ? "Featured" : "Interested")
        for (label, alignment) in [(String(page), left ? NSTextAlignment.left : .right), (section, left ? .right : .left)] {
            Text(label, font: folioFont, color: .paperMuted, x: 0, y: 28, width: 628, kern: 0.88, alignment: alignment).draw()
        }
        func line(_ y: CGFloat) {
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(CGRect(x: 0, y: y, width: 628, height: 1))
        }
        func draw(_ fragment: MarkdownFragment, at x: CGFloat, _ y: CGFloat, _ palette: MarkdownPalette) {
            ctx.saveGState()
            ctx.translateBy(x: x, y: y)
            fragment.draw(in: ctx, clip: SpreadGeometry.page, palette: palette) { _ in nil }
            ctx.restoreGState()
        }
        line(50)
        if let sheet = matter[page] {
            ctx.setFillColor(NSColor.paperLine.cgColor)
            for rect in sheet.lines { ctx.fill(rect) }
            for text in sheet.text { text.draw() }
            for piece in sheet.fragments { draw(piece.fragment, at: piece.x, piece.y, piece.palette) }
            ctx.setFillColor(NSColor.paperAccent.cgColor)
            for rect in sheet.links.joined() where !sheet.isIndex {
                ctx.fill(CGRect(x: rect.minX, y: rect.maxY - 2, width: rect.width, height: 0.8))
            }
        }
        for part in portions {
            part.header.forEach { $0.draw() }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            for link in part.header.dropFirst(3).dropLast() where link.string.string != "翻译中" {
                ctx.fill(CGRect(x: link.rect.minX, y: link.rect.maxY + 1, width: link.rect.width, height: 1))
            }
            part.rules.forEach(line)
            for plate in part.plates {
                let fig = plate.figure
                let backing = CGRect(x: plate.box.minX, y: plate.box.minY, width: plate.box.width, height: fig.size.height + 20)
                ctx.setFillColor(NSColor.plateTone.cgColor)
                ctx.addPath(CGPath(roundedRect: backing, cornerWidth: 5, cornerHeight: 5, transform: nil))
                ctx.fillPath()
                ctx.saveGState()
                ctx.setBlendMode(.multiply)
                ctx.paint(try web.bitmap(fig.file), at: plate.image)
                ctx.restoreGState()
                Text(fig.label, font: figureFont, color: .paperAccent,
                     x: backing.minX, y: backing.maxY + 11, kern: 0.9).draw()
                draw(fig.caption, at: backing.minX, plate.captionY, captionTheme.palette)
            }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            var divider: CGFloat = 0
            for block in part.body.blockFrames where block.column == nil {
                if block.frame.minY > divider + 12 {
                    ctx.fill(CGRect(x: 313.5, y: part.y + divider, width: 1, height: block.frame.minY - divider - 6))
                }
                divider = max(divider, block.frame.maxY + 6)
            }
            if divider < part.body.usedHeight {
                ctx.fill(CGRect(x: 313.5, y: part.y + divider, width: 1, height: part.body.usedHeight - divider))
            }
            draw(part.body, at: 0, part.y, theme.palette)
        }
        ctx.translateBy(x: left ? -36 : -64, y: 0)
        drawTerms(page, in: ctx)
    }

    private func drawTerms(_ page: Int, in ctx: CGContext) {
        ctx.saveGState()
        defer { ctx.restoreGState() }
        ctx.setStrokeColor(NSColor.paperMuted.cgColor)
        ctx.setLineDash(phase: 0, lengths: [1, 2])
        for target in targets[page] ?? [] {
            guard case .term = target.action else { continue }
            let rect = target.frame
            ctx.move(to: CGPoint(x: rect.minX, y: rect.maxY - 2))
            ctx.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY - 2))
        }
        ctx.strokePath()
    }
}

extension Magazine {
    func typeset(spaced: Bool = UserDefaults.standard.bool(forKey: "spacedParagraphs"), cache: URL? = nil,
                 opening: TypesetPages.Opening? = nil, onMiss: (@Sendable () -> Void)? = nil) throws -> Magazine {
        guard source != nil else { return self }
        let folder = cache ?? (publication as? TypesetPages)?.cacheFolder
        return try TypesetPages(self, complete: true, spaced: spaced, cache: folder, opening: opening, onMiss: onMiss).published()
    }
}

extension TypesetPages {
    fileprivate func published() -> Magazine {
        var result = book
        result.publication = self
        return result
    }

    func inkBands(on page: Int) throws -> PrintedSpread.Bands? {
        guard let first = try layout(on: page).pages[page]?.first, first.header.count >= 3 else { return nil }
        let last = try layout(on: page + 1).pages[page + 1]?.last
        return .init(english: first.header[1].rect.minY, byline: first.rules.first ?? first.header[2].rect.minY,
                     illustration: first.top, columns: first.y, continuationBottom: last?.bottom ?? 880)
    }

    private struct Sheet {
        struct Piece {
            let mapping: SourceMap
            let flow: MarkdownFlow
            let fragment: MarkdownFragment
            let palette: MarkdownPalette
            let x: CGFloat
            let y: CGFloat
        }
        var text = [Text]()
        var lines = [CGRect]()
        var fragments = [Piece]()
        var articles = [ArticleArea]()
        var links = [[CGRect]]()
        var isIndex = false
    }

    private struct Destination {
        let page: Int
        let frame: CGRect
        let paper: String
        var number: Bool = false
    }

    private func link(_ page: Int, _ frame: CGRect, to target: Int) {
        let x: CGFloat = page.isMultiple(of: 2) ? 64 : 36
        book.links[page, default: []].append(.init(frame: frame.offsetBy(dx: x, dy: 0), target: target))
    }

    private func finished(through last: Int) {
        guard let opening, last >= 3 else { return }
        var partial = book
        partial.pages = last
        let focus: Int
        if let mark = opening.mark {
            guard let confirmed = mark.settledPage(in: partial) else { return }
            focus = confirmed
        } else {
            focus = book.featuredCount > 0 ? 3 : 1
        }
        let first = partial.spread(focus)
        guard first + 2 <= last else { return }
        let includesContents = first == 1 || (first == 3 && hasCover)
        if includesContents, book.featuredPages.count < book.featuredCount { return }
        self.opening = nil
        let copy = TypesetPages(copying: self, source: source)
        copy.book.pages = last
        for number in max(1, first - 1)...first + 2 {
            copy.pages[number] = pages[number]
            copy.matter[number] = matter[number]
            copy.labels[number] = labels[number]
            copy.targets[number] = targets[number]
        }
        if includesContents {
            let notes = papers(in: "Interested")
            copy.contents(hasCover ? 2 : 1, notes: notes, skim: papers(in: "Skim"),
                          related: papers(in: "Related"), summary: false)
        }
        opening.show(copy.published(), first)
    }

    private func assemble(onMiss: (@Sendable () -> Void)? = nil) throws {
        let cache = PaginationCache(folder: cacheFolder, book: book, originals: archivedBodies())
        if let layout = cache?.load() {
            layout.restore(into: &book)
            for group in layout.groups {
                let entry = PendingGroup(group)
                for page in group.first...group.last { pending[page] = entry }
            }
            return
        }
        onMiss?()
        let featured = source.papers.filter { $0.tier == "featured" }
        book.readingAnchors = [:]
        book.sections = ["目录": 1]
        book.skimCount = source.papers.filter { $0.tier == "skim" }.count
        book.articles = []
        book.plates = [:]
        book.links = [:]
        book.paperPages = [:]
        book.featuredCount = featured.count
        book.featuredPages = [:]
        let contentsPage = hasCover ? 2 : 1
        book.readingAnchors[contentsPage] = [.init(key: "contents")]
        var page = contentsPage
        var groups = [PaginationCache.Group]()
        func append(_ part: PaginationCache.Part) throws {
            let first = page + 1
            page = try place(part, at: first)
            finished(through: page)
            switch part {
            case .stories, .digest:
                var start = first
                var ids = [String]()
                for number in first...page {
                    let items = pages[number]?.map(\.id) ?? matter[number]?.articles.map(\.id) ?? []
                    if !ids.isEmpty, ids.last != items.first {
                        groups.append(.init(first: start, last: number - 1, part: part.subset(ids)))
                        start = number
                        ids = []
                    }
                    for id in items where id != ids.last { ids.append(id) }
                }
                groups.append(.init(first: start, last: page, part: part.subset(ids)))
            default:
                groups.append(.init(first: first, last: page, part: part))
            }
        }
        if !featured.isEmpty {
            if let guide = source.guides["featured"] ?? nil, !guide.isEmpty { try append(.guide("Featured")) }
            book.sections["Featured"] = page + 1
            try append(.stories(featured.map(\.id), featured: true))
        }
        for name in ["Interested", "Skim", "Related"] {
            let list = papers(in: name)
            guard !list.isEmpty || (name == "Interested" && !featured.isEmpty) else { continue }
            if !list.isEmpty { try append(.opener(name)) }
            if let text = source.guides[name.lowercased()] ?? nil, !text.isEmpty {
                if list.isEmpty { book.sections[name] = page + 1 }
                try append(.guide(name))
            }
            guard !list.isEmpty else { continue }
            if name != "Related" { try append(.index(name)) }
            let ids = list.map(\.id)
            try append(name == "Interested" ? .stories(ids, featured: false) : .digest(name, ids))
        }
        book.relatedLast = page
        _ = try place(.contents(summary: false), at: contentsPage)
        groups.insert(.init(first: contentsPage, last: contentsPage, part: .contents(summary: false)), at: 0)
        if page.isMultiple(of: 2) { try append(.contents(summary: true)) }
        try append(.end)
        book.pages = page
        resolveDestinations()
        cache?.save(.init(book, groups: groups))
    }

    private func archivedBodies() -> [String: String] {
        var originals = [String: String]()
        for paper in source.papers where paper.sourceBody == nil && !paper.figures.isEmpty {
            originals[paper.id] = originalBody(paper)
        }
        return originals
    }

    private func papers(in section: String) -> [EditionSource.Paper] {
        let tier = section.lowercased()
        return source.papers.filter { $0.tier == tier && book.featuredPages[$0.id] == nil }
    }

    private func place(_ part: PaginationCache.Part, at first: Int) throws -> Int {
        var page = first
        func paper(_ id: String) throws -> EditionSource.Paper {
            guard let paper = source.papers.first(where: { $0.id == id }) else { throw CocoaError(.fileReadCorruptFile) }
            return paper
        }
        switch part {
        case .opener(let name):
            opener(name, list: papers(in: name), page: page)
        case .guide(let name):
            guard let text = source.guides[name.lowercased()] ?? nil else { throw CocoaError(.fileReadCorruptFile) }
            page -= 1
            try guide(text, section: name, page: &page)
        case .index(let name):
            index(papers(in: name), section: name, page: &page)
        case .stories(let ids, let featured):
            for id in ids {
                if featured && pages[page] != nil { page += 1 }
                let start = page
                try story(paper(id), featured: featured, page: &page)
                if featured {
                    book.featuredPages[id] = start...page
                    finished(through: page)
                }
            }
        case .digest(let section, let ids):
            try digest(ids.map(paper), section: section, page: &page)
        case .contents(let summary):
            contents(page, notes: papers(in: "Interested"), skim: papers(in: "Skim"),
                     related: papers(in: "Related"), summary: summary)
        case .end:
            matter[page, default: Sheet()].text.append(Text("本期完", font: bylineFont, color: .paperMuted,
                                                          x: 0, y: 866, kern: 2))
        }
        return page
    }

    private func resolveDestinations() {
        for item in destinations {
            guard let target = book.paperPages?[item.paper] else { continue }
            let hit = item.number ? item.frame.insetBy(dx: -8, dy: 0) : item.frame
            link(item.page, hit, to: target)
            if item.number {
                matter[item.page]?.isIndex = true
                matter[item.page]?.links.append([hit])
                matter[item.page, default: Sheet()].text.append(Text(String(target), font: folioFont, color: .paperMuted,
                    x: item.frame.maxX - 28, y: item.frame.minY + 10, width: 28, alignment: .right))
            }
        }
    }

    private func story(_ paper: EditionSource.Paper, featured: Bool, page: inout Int) throws {
        try compose(paper, category: paper.directions.joined(separator: " · "), featured: featured, page: &page)
    }

    private var day: String {
        let parts = source.date.split(separator: "-").compactMap { Int($0) }
        return parts.count == 3 ? "\(parts[1]) 月 \(parts[2]) 日" : source.date
    }

    private func opener(_ title: String, list: [EditionSource.Paper], page: Int) {
        book.readingAnchors[page] = [.init(key: "section." + title)]
        book.sections[title] = page
        labels[page] = title
        var sheet = Sheet()
        let light = (CTFontManagerCreateFontDescriptorsFromURL(asset("Newsreader.woff2") as CFURL) as? [CTFontDescriptor])?
            .first { CTFontDescriptorCopyAttribute($0, kCTFontStyleNameAttribute) as? String == "Light" }
        sheet.text.append(Text(title, font: CTFontCreateWithFontDescriptor(light ?? roman, 112, nil),
            color: .paperInk, x: -5, y: 286, kern: -3.9))
        sheet.lines.append(CGRect(x: 0, y: 410, width: 628, height: 2))
        sheet.text.append(Text(day, font: bylineFont, color: .paperMuted, x: 0, y: 423, kern: 0.9))
        sheet.text.append(Text("\(list.count) 篇", font: figureFont, color: .paperAccent,
                               x: 0, y: 423, width: 628, alignment: .right))
        let counts = Dictionary(grouping: list.flatMap { $0.directions }, by: { $0 }).mapValues(\.count)
            .sorted { $0.value == $1.value ? $0.key < $1.key : $0.value > $1.value }
        for (i, row) in counts.enumerated() {
            let x = CGFloat(i % 2) * 329.5
            let y = 894 - CGFloat((counts.count + 1) / 2 - i / 2) * 35
            sheet.lines.append(CGRect(x: x, y: y, width: 298.5, height: 1))
            sheet.text.append(Text(row.key, font: bylineFont, color: .paperInk, x: x, y: y + 8))
            sheet.text.append(Text(String(row.value), font: bylineFont, color: .paperMuted,
                                   x: x, y: y + 8, width: 298, alignment: .right))
        }
        matter[page] = sheet
    }

    private func startSheet(_ page: Int, section: String, title: String? = nil) {
        labels[page] = section
        var sheet = Sheet()
        if let title {
            sheet.text.append(Text(title, font: figureFont, color: .paperMuted, x: 0, y: 63, kern: 1.2))
        }
        let top: CGFloat = title == nil ? 65 : 94
        sheet.lines.append(CGRect(x: 313.5, y: top, width: 1, height: 894 - top))
        matter[page] = sheet
    }

    private static let referencePattern = try! NSRegularExpression(pattern: #"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]"#)

    private func references(in raw: String, at origin: Int, body: inout String, mapping: inout SourceMap) throws -> [Reference] {
        let pattern = Self.referencePattern
        var refs = [Reference]()
        let ns = raw as NSString
        func append(_ range: NSRange) {
            let start = body.utf16.count
            body += ns.substring(with: range)
            mapping.add(start..<body.utf16.count, at: origin + range.location)
        }
        var offset = 0
        for match in pattern.matches(in: raw, range: NSRange(location: 0, length: ns.length)) {
            append(NSRange(location: offset, length: match.range.location - offset))
            let key = ns.substring(with: match.range(at: 1))
            let id: String
            let fallback: String
            if key.hasPrefix("@") {
                let name = String(key.dropFirst())
                guard let target = source.papers.first(where: { $0.reference == name || $0.id == name }) else {
                    throw MagazineError("本期找不到导读引用的论文 \(name)")
                }
                id = "@" + target.id
                fallback = target.title
            } else {
                guard let term = source.terms[key] else { throw MagazineError("本期缺少词条 \(key)") }
                id = key
                fallback = term.name
            }
            let start = body.utf16.count
            if match.range(at: 2).location == NSNotFound {
                body += fallback
                mapping.add(start..<body.utf16.count, at: origin + match.range.location, atomicLength: match.range.length)
            } else {
                append(match.range(at: 2))
            }
            refs.append((id, start..<body.utf16.count))
            offset = NSMaxRange(match.range)
        }
        append(NSRange(location: offset, length: ns.length - offset))
        return refs
    }

    private func anchor(_ page: Int, _ fragment: MarkdownFragment, _ map: SourceMap, paper: String? = nil) {
        let key = paper.map { "paper." + $0 } ?? map.field
        for line in fragment.lines where !line.isRepeated {
            if let span = map.spans(line.source).first {
                let mark = ReadingAnchor(key: key, digest: span.digest, offset: span.start)
                if book.readingAnchors[page]?.last?.key != key {
                    book.readingAnchors[page, default: []].append(mark)
                }
                return
            }
        }
    }

    private func register(_ refs: [Reference], _ page: Int, _ fragment: MarkdownFragment,
                          paper: EditionSource.Paper? = nil, x: CGFloat = 0, y: CGFloat) {
        let left: CGFloat = page.isMultiple(of: 2) ? 64 : 36
        for ref in refs {
            let boxes = fragment.selectionRects(ref.range)
            if ref.id.hasPrefix("@") {
                let frames = boxes.map { $0.rect.offsetBy(dx: x, dy: y) }
                if !frames.isEmpty { matter[page]?.links.append(frames) }
                for frame in frames {
                    destinations.append(.init(page: page, frame: frame, paper: String(ref.id.dropFirst())))
                }
            } else if let term = source.terms[ref.id] {
                for box in boxes {
                    let frame = box.rect.offsetBy(dx: left + x, dy: y)
                    let link = GlossaryLink(term: ref.id, paper: paper?.reference, revision: paper?.revision,
                                            entry: term, context: paper?.contexts[ref.id] ?? nil)
                    targets[page, default: []].append(Target(frame: frame, action: .term(link)))
                }
            }
        }
        for link in fragment.links {
            guard case .url(let address) = link.target, let url = URL(string: address),
                  url.scheme?.lowercased() == "https", url.host?.isEmpty == false else { continue }
            for rect in link.rects where !rect.isEmpty {
                targets[page, default: []].append(Target(frame: rect.offsetBy(dx: left + x, dy: y), action: .paper(url)))
            }
        }
    }

    private func registerLinks(_ paper: EditionSource.Paper, _ page: Int, pdf: CGRect, abstract: CGRect) {
        let x: CGFloat = page.isMultiple(of: 2) ? 64 : 36
        for (path, box) in [("abs", abstract), ("pdf", pdf)] {
            let url = URL(string: "https://arxiv.org")!.appending(path: path).appending(component: paper.reference)
            targets[page, default: []].append(Target(frame: box.offsetBy(dx: x, dy: 0), action: .paper(url)))
        }
    }

    func guideInk(page: Int, rect: CGRect, scale: CGFloat) -> CGImage? {
        guard let sheet = try? layout(on: page).matter[page] else { return nil }
        let ctx = CGContext.canvas(rect.size, scale: scale)
        if sheet.isIndex {
            ctx.translateBy(x: -rect.minX, y: -rect.minY)
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
            for label in sheet.text where rect.intersects(label.rect) { label.draw(ink: .paperAccent) }
            NSGraphicsContext.restoreGraphicsState()
            return ctx.makeImage()
        }
        guard let piece = sheet.fragments.first else { return nil }
        ctx.setFillColor(NSColor.paperAccent.cgColor)
        ctx.fill(CGRect(origin: .zero, size: rect.size))
        ctx.translateBy(x: piece.x - rect.minX, y: piece.y - rect.minY)
        var palette = piece.palette
        palette.colors.ink = MDColor(hex: "#f4f0e6")
        piece.fragment.draw(in: ctx, clip: rect.offsetBy(dx: -piece.x, dy: -piece.y), palette: palette) { _ in nil }
        return ctx.makeImage()
    }

    private func guide(_ raw: String, section: String, page: inout Int) throws {
        var body = ""
        var mapping = SourceMap("guide." + section, raw)
        let refs = try references(in: raw, at: 0, body: &body, mapping: &mapping)
        let flow = MarkdownFlow(MarkdownDocument(body), typography: theme.typography, resources: resources)
        var cursor = MarkdownPosition.start
        repeat {
            page += 1
            startSheet(page, section: section)
            let fragment = flow.fill(MarkdownRegion(width: 628, height: 829, columns: 2, gap: 31), from: cursor)
            guard !fragment.isEmpty, fragment.end != cursor else { throw MagazineError("第 \(page) 页无法容纳 \(section) 导读") }
            matter[page]?.lines[0].size.height = fragment.usedHeight
            matter[page]?.fragments.append(.init(mapping: mapping, flow: flow, fragment: fragment, palette: theme.palette, x: 0, y: 65))
            anchor(page, fragment, mapping)
            register(refs, page, fragment, y: 65)
            finished(through: page)
            if fragment.isFinished { break }
            cursor = fragment.end
        } while true
    }

    private func index(_ list: [EditionSource.Paper], section: String, page: inout Int) {
        let title = "本版 \(list.count) 篇"
        startSheet(page, section: section, title: title)
        var x: CGFloat = 0
        var y: CGFloat = 94
        for paper in list {
            func label() -> Text {
                Text(paper.title, markdown: true, font: indexFont, color: .paperInk, x: x, y: y + 7, width: 269, lineHeight: 20.25)
            }
            var row = label()
            if row.rect.maxY + 8 > 894 {
                if x > 0 {
                    finished(through: page)
                    page += 1
                    startSheet(page, section: section, title: title)
                    x = 0
                } else { x = 329.5 }
                y = 94
                row = label()
            }
            let rect = CGRect(x: x, y: y, width: 298.5, height: row.rect.height + 15)
            matter[page]?.text.append(row)
            matter[page]?.lines.append(CGRect(x: x, y: y, width: rect.width, height: 1))
            book.readingAnchors[page, default: []].append(.init(key: "index." + paper.id))
            destinations.append(.init(page: page, frame: rect, paper: paper.id, number: true))
            y = rect.maxY
        }
    }

    private func digest(_ list: [EditionSource.Paper], section: String, page: inout Int) throws {
        let skim = section == "Skim"
        let width: CGFloat = 298.5
        let top: CGFloat = 65
        let bottom: CGFloat = 894
        let titleFont = CTFontCreateWithFontDescriptor(headline, 16, nil)
        let englishFont = CTFontCreateWithFontDescriptor(italic, 13, nil)
        var style = theme.typography
        style.paragraphs.body.firstLineIndentEms = skim && !book.spacedParagraphs ? 1.5 : 0
        style.metrics.bodySize = skim ? 13.5 : 12
        style.metrics.lineHeight = skim ? 1.59 : 1.56
        style.metrics.paragraphGap = skim && book.spacedParagraphs ? style.metrics.lineHeight / 2 : 0
        var x: CGFloat = 0
        var y = top
        startSheet(page, section: section)
        func advance() {
            if x == 0 {
                x = 329.5
            } else {
                finished(through: page)
                page += 1
                startSheet(page, section: section)
                x = 0
            }
            y = top
        }
        for paper in list {
            try Task.checkCancellation()
            let article: Prepared
            if skim {
                article = try prepared[paper.id] ?? prepare(paper, typography: style)
                guard article.figures.isEmpty else { throw CocoaError(.fileReadCorruptFile) }
                prepared[paper.id] = article
            } else {
                guard let summary = paper.summary else { throw CocoaError(.fileReadCorruptFile) }
                let flow = MarkdownFlow(MarkdownDocument(summary), typography: style, resources: resources)
                article = Prepared(mapping: .identity("summary", summary), flow: flow, figures: [], terms: [], body: [summary])
            }
            let flow = article.flow
            func header() -> (labels: [Text], pdf: CGRect, abstract: CGRect, bottom: CGFloat) {
                var labels = [Text]()
                if skim {
                    labels.append(Text(paper.title, markdown: true, font: titleFont, color: .paperInk, x: x, y: y + 10,
                                       width: width, lineHeight: 22, balance: true))
                }
                let english = Text(paper.originalTitle, markdown: true, font: englishFont, color: skim ? .paperMuted : .paperInk,
                                   x: x, y: labels.last.map { $0.rect.maxY + 4 } ?? y + 8, width: width, lineHeight: 16.9)
                labels.append(english)
                let baseline = english.rect.maxY + 5
                func rightAligned(_ label: String, end: CGFloat) -> Text {
                    let w = ceil((label as NSString).size(withAttributes: [.font: folioFont]).width + 1)
                    return Text(label, font: folioFont, color: .paperInk, x: end - w, y: baseline)
                }
                let en = rightAligned("en", end: x + width)
                let id = rightAligned(paper.reference, end: en.rect.minX - 12)
                let directions = Text(paper.directions.joined(separator: " · "), font: folioFont,
                                      color: .paperMuted, x: x, y: baseline, width: id.rect.minX - x - 8)
                return (labels + [id, en, directions], en.rect, id.rect, max(id.rect.maxY, directions.rect.maxY) + 7)
            }
            var head = header()
            let full = flow.fill(MarkdownRegion(width: width, height: .infinity))
            let height = head.bottom - y + full.usedHeight
            let available = bottom - y
            let column = bottom - top
            let keepTogether = !skim && (height <= column || (x > 0 && height <= 2 * column))
            let minimumBody = skim ? 3 * style.metrics.bodySize * style.metrics.lineHeight : 130
            if height > available && (keepTogether || bottom - head.bottom < minimumBody ||
                flow.fill(MarkdownRegion(width: width, height: bottom - head.bottom)).isEmpty) {
                advance()
                head = header()
            }
            if y > top { matter[page]?.lines.append(CGRect(x: x, y: y, width: width, height: 1)) }
            matter[page]?.text.append(contentsOf: head.labels)
            registerLinks(paper, page, pdf: head.pdf, abstract: head.abstract)
            book.paperPages?[paper.id] = page
            if skim {
                book.articles.append(.init(id: paper.id, title: paper.title, page: page,
                    summary: paper.summary ?? article.body.first ?? "", figure: nil, note: nil))
            }
            var start = y
            y = head.bottom
            var cursor = MarkdownPosition.start
            while true {
                let fragment = cursor == .start && full.usedHeight <= bottom - y
                    ? full : flow.fill(MarkdownRegion(width: width, height: bottom - y), from: cursor)
                guard !fragment.isEmpty, fragment.end != cursor else { throw MagazineError("第 \(page) 页无法容纳 \(paper.reference) 的短文") }
                matter[page]?.fragments.append(.init(mapping: article.mapping, flow: flow, fragment: fragment, palette: theme.palette, x: x, y: y))
                anchor(page, fragment, article.mapping, paper: paper.id)
                register(article.terms, page, fragment, paper: paper, x: x, y: y)
                y += fragment.usedHeight
                matter[page]?.articles.append(ArticleArea(id: paper.id, frame: CGRect(x: x, y: start, width: width, height: y - start)))
                if fragment.isFinished { break }
                cursor = fragment.end
                advance()
                start = y
            }
            y += skim ? 13 : 9
        }
    }

    private func contents(_ page: Int, notes: [EditionSource.Paper], skim: [EditionSource.Paper], related: [EditionSource.Paper], summary: Bool) {
        book.readingAnchors[page] = [.init(key: summary ? "summary" : "contents")]
        labels[page] = summary ? "本期" : "arXiv Daily · \(day)"
        var sheet = Sheet()
        sheet.text.append(Text(summary ? "本 期" : "目 录", font: figureFont, color: .paperMuted, x: 0, y: 63, kern: 1.2))
        var y: CGFloat = 94
        if summary {
            let total = Text(String(source.papers.count), font: CTFontCreateWithFontDescriptor(roman, 74, nil),
                             color: .paperInk, x: 0, y: 108)
            sheet.text.append(total)
            sheet.text.append(Text("篇新论文", font: bylineFont, color: .paperMuted, x: total.rect.maxX + 12, y: 161))
            y = 207
        }
        func row(_ label: String, _ value: String, _ target: Int?, english: Bool = false) {
            let font = CTFontCreateWithFontDescriptor(english ? italic : headline, 17, nil)
            let text = Text(value, markdown: true, font: font, color: .paperInk, x: 90, y: y + 12, width: 500, lineHeight: 24.65, balance: true)
            sheet.lines.append(CGRect(x: 0, y: y, width: 628, height: 1))
            sheet.text.append(Text(label, font: folioFont, color: label == "Featured" ? .paperAccent : .paperMuted,
                                   x: 0, y: y + 17))
            sheet.text.append(text)
            if let number = target.map(String.init) ?? (label == "Dropped" ? "↗" : nil) {
                sheet.text.append(Text(number, font: folioFont, color: .paperMuted,
                                       x: 590, y: y + 17, width: 38, alignment: .right))
            }
            if let target { link(page, CGRect(x: 0, y: y, width: 628, height: text.rect.height + 24), to: target) }
            y += text.rect.height + 24
        }
        if summary, let first = book.sections["Featured"] {
            row("Featured", "\(book.featuredCount) 篇", first)
        } else {
            for (i, article) in book.articles.prefix(book.featuredCount).enumerated() {
                if y > 465 && i + 1 < book.featuredCount {
                    row("Featured", "另有 \(book.featuredCount - i) 篇精选", article.page)
                    break
                }
                row("Featured", article.title, article.page)
            }
        }
        if let first = notes.first {
            row("Interested", (summary ? "" : first.title + " 等 ") + "\(notes.count) 篇", book.sections["Interested"])
        } else if book.featuredCount > 0, let guide = source.guides["interested"] ?? nil, !guide.isEmpty {
            row("Interested", "导读", book.sections["Interested"])
        }
        if let first = skim.first {
            row("Skim", (summary ? "" : first.title + " 等 ") + "\(skim.count) 篇", book.sections["Skim"])
        }
        if let first = related.first {
            row("Related", (summary ? "" : first.originalTitle + " 等 ") + "\(related.count) 篇", book.sections["Related"], english: !summary)
        }
        if !book.dropped.isEmpty { row("Dropped", "\(book.dropped.count) 篇", nil) }
        sheet.lines.append(CGRect(x: 0, y: y, width: 628, height: 1))
        matter[page] = sheet
    }
}

extension TypesetPages {
    func searchTitle(_ id: String) -> String? {
        book.articles.first { $0.id == id }?.title ?? source.papers.first { $0.id == id }?.originalTitle
    }

    func readingSelection(on spread: Int) -> ReadingSelection {
        var areas = [ArticleArea]()
        for page in spread...spread + 1 {
            guard let layout = try? layout(on: page) else { continue }
            let side = CGFloat(page - spread) * 728
            let x = side + (page.isMultiple(of: 2) ? 64 : 36)
            for part in layout.pages[page] ?? [] {
                let top = part.header.first?.rect.minY ?? part.top
                areas.append(ArticleArea(id: part.id, frame: CGRect(x: x, y: top, width: 628, height: part.bottom - top)))
            }
            for area in layout.matter[page]?.articles ?? [] {
                areas.append(ArticleArea(id: area.id, frame: area.frame.offsetBy(dx: x, dy: 0)))
            }
        }
        return ReadingSelection(readingRuns(on: spread), areas: areas, fullText: articleText)
    }

    private func articleText(_ id: String, markdown: Bool) -> String {
        guard let paper = source.papers.first(where: { $0.id == id }) else { return "" }
        if markdown {
            let body = originalBody(paper) ?? paper.body ?? paper.summary ?? ""
            return ["# " + (paper.title.isEmpty ? paper.originalTitle : paper.title),
                    paper.title.isEmpty ? "" : paper.originalTitle, paper.authors, body]
                .filter { !$0.isEmpty }.joined(separator: "\n\n")
        }
        var paragraphs = [String]()
        let english = ReadingRun.plain(MarkdownDocument(paper.originalTitle))
        if let page = book.paperPages?[id], let article = try? layout(on: page).prepared[id] {
            paragraphs = [ReadingRun.plain(MarkdownDocument(paper.title)), english, paper.authors]
            let doc = article.flow.document
            var cursor = 0
            for figure in article.figures {
                let end = figure.at < doc.blocks.count ? doc.blocks[figure.at].range.lowerBound : doc.source.utf16.count
                if end > cursor { paragraphs.append(ReadingRun.plain(doc, cursor..<end)) }
                paragraphs.append(ReadingRun.plain(MarkdownDocument(figure.description)))
                cursor = end
                if figure.at < doc.blocks.count, case .atom(.image) = doc.blocks[figure.at].inlines.first?.kind {
                    cursor = doc.blocks[figure.at].range.upperBound
                }
            }
            if cursor < doc.source.utf16.count { paragraphs.append(ReadingRun.plain(doc, cursor..<doc.source.utf16.count)) }
        } else {
            paragraphs = [english, paper.authors, ReadingRun.plain(MarkdownDocument(paper.summary ?? ""))]
        }
        return paragraphs.filter { !$0.isEmpty }.joined(separator: "\n\n")
    }

    func readingRuns(on spread: Int) -> [ReadingRun] {
        var runs = [ReadingRun]()
        for page in spread...spread + 1 {
            guard let layout = try? layout(on: page) else { continue }
            let side = page - spread
            let x: CGFloat = side == 0 ? 36 : 728 + 64
            if let sheet = layout.matter[page] {
                guard !sheet.isIndex else { continue }
                var items = sheet.text.compactMap { ReadingRun($0, x: x) }
                items += sheet.fragments.compactMap {
                    ReadingRun($0.fragment, document: $0.flow.document, x: x + $0.x, y: $0.y, flow: $0.flow, mapping: $0.mapping)
                }
                func order(_ run: ReadingRun) -> (Int, CGFloat, CGFloat) {
                    let box = run.frames[0]
                    return (!sheet.fragments.isEmpty && box.minX > x + 320 ? 1 : 0, box.minY.rounded(), box.minX)
                }
                runs += items.sorted { order($0) < order($1) }
            }
            for part in layout.pages[page] ?? [] {
                runs += part.header.sorted { ($0.rect.minY, $0.rect.minX) < ($1.rect.minY, $1.rect.minX) }
                    .compactMap { ReadingRun($0, x: x) }
                let doc = part.flow.document
                func appendText(_ blocks: Range<Int>?) {
                    if let article = layout.prepared[part.id],
                       let body = ReadingRun(part.body, document: doc, x: x, y: part.y, flow: part.flow,
                                             blocks: blocks, mapping: article.mapping) {
                        runs.append(body)
                    }
                }
                var start = 0
                for plate in part.plates {
                    if !part.body.images.isEmpty {
                        appendText(start..<plate.figure.at)
                        start = plate.figure.at + 1
                    }
                    if let caption = ReadingRun(plate.figure.caption, document: MarkdownDocument(plate.figure.description),
                                                x: x + plate.box.minX, y: plate.captionY, mapping: plate.figure.mapping) { runs.append(caption) }
                }
                appendText(start == 0 ? nil : start..<doc.blocks.count)
            }
        }
        return runs
    }
}
