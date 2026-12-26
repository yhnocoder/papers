import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

private struct ArticleResources: MarkdownResources {
    let math: (any MathTypesetter)?
    let mathPreamble = ""
    func imageSize(_ src: String) -> CGSize? { nil }
    func ref(label: String, target: String?) -> MarkdownRefHit? { nil }
    func highlight(lines: [String], language: String) -> [[CodeRun]]? { nil }
}

final class TypesetPages: NativePublication, @unchecked Sendable {
    private let source: EditionSource
    private var book: Magazine
    private var labels = [Int: String]()
    private var matter = [Int: Sheet]()
    private var destinations = [Destination]()
    private let fullIssue: Bool
    private let roman: CTFontDescriptor
    private typealias Text = OverviewLayout.Text
    private struct Figure {
        let at: Int
        let file: String
        let description: String
        let size: CGSize
        let caption: MarkdownFragment
        var height: CGFloat { size.height + 28 + caption.usedHeight + 14 }
    }
    private struct Portion {
        let id: String
        let header: [Text]
        let rules: [CGFloat]
        let figure: Figure?
        let number: Int
        let top: CGFloat
        let flow: MarkdownFlow
        let body: MarkdownFragment
        var y: CGFloat { top + (figure?.height ?? 0) }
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
        let flow: MarkdownFlow
        let figures: [Figure]
        let terms: [Reference]
        let body: [String]
    }
    struct Target {
        let frame: CGRect
        let action: Action
        enum Action: Equatable {
            case term(EditionSource.Term)
            case paper(URL)
        }
    }
    private(set) var targets = [Int: [Target]]()
    private typealias Reference = (id: String, range: Range<Int>)
    private var prepared = [String: Prepared]()
    private var theme = MarkdownTheme.sample(dark: false)
    private var captionTheme: MarkdownTheme
    private(set) var spreads = [Int]()

    private init(copying base: TypesetPages, insert: FeaturedInsert, removing: Set<String>) throws {
        source = base.source
        book = base.book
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
        prepared = base.prepared
        theme = base.theme
        captionTheme = base.captionTheme
        try assemble(insert: insert, removing: removing)
    }

    init(_ issue: Magazine, complete: Bool = false) throws {
        let url = asset(issue.resource("edition.json"))
        source = try JSONDecoder().decode(EditionSource.self, from: Data(contentsOf: url))
        guard source.date == issue.date else { throw CocoaError(.fileReadCorruptFile) }
        book = issue
        fullIssue = complete
        web = PrintedPages(issue)
        resources = ArticleResources(math: try MarkdownAssets.engines())
        let fonts = try FileManager.default.contentsOfDirectory(at: asset("Serif"), includingPropertiesForKeys: nil)
        var weights = [Double: [URL]]()
        for weight in [400, 700, 900] {
            weights[Double(weight)] = fonts.filter { $0.lastPathComponent.hasSuffix("-\(weight)-normal.woff2") }
                .sorted { $0.lastPathComponent < $1.lastPathComponent }
        }
        func faces(_ url: URL) -> [CTFontDescriptor] {
            CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [CTFontDescriptor] ?? []
        }
        func face(_ descriptors: [CTFontDescriptor], _ style: String) throws -> CTFontDescriptor {
            guard let match = descriptors.first(where: {
                CTFontDescriptorCopyAttribute($0, kCTFontStyleNameAttribute) as? String == style
            }) else { throw CocoaError(.fileReadCorruptFile) }
            return match
        }
        func cascade(_ primary: CTFontDescriptor, _ others: [CTFontDescriptor]) -> CTFontDescriptor {
            CTFontDescriptorCreateCopyWithAttributes(primary, [kCTFontCascadeListAttribute: others] as CFDictionary)
        }
        let bold = try face(faces(asset("Serif/noto-serif-sc-latin-700-normal.woff2")), "Bold")
        headline = cascade(bold, (weights[700] ?? []).flatMap(faces))
        indexFont = CTFontCreateWithFontDescriptor(headline, 13.5, nil)
        italic = try face(faces(asset("NewsreaderItalic.woff2")), "Italic")
        let sans = try FileManager.default.contentsOfDirectory(at: asset("Sans"), includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "woff2" }.sorted { $0.lastPathComponent < $1.lastPathComponent }
        let sansFaces = sans.map(faces)
        let primary = faces(asset("Sans/noto-sans-sc-latin-wght-normal.woff2"))
        func sansDescriptor(_ style: String) throws -> CTFontDescriptor {
            try cascade(face(primary, style), sansFaces.map { try face($0, style) })
        }
        let regular = try sansDescriptor("Regular")
        bylineFont = CTFontCreateWithFontDescriptor(regular, 12, nil)
        folioFont = CTFontCreateWithFontDescriptor(regular, 11, nil)
        figureFont = CTFontCreateWithFontDescriptor(try sansDescriptor("Medium"), 12, nil)
        let roman = asset("Newsreader.woff2")
        let reader = try face(faces(roman), "Regular")
        self.roman = reader
        let family = CTFontCopyFamilyName(CTFontCreateWithFontDescriptor(reader, 14.5, nil)) as String
        MarkdownFonts.register([roman, asset("NewsreaderItalic.woff2")])
        MarkdownFonts.addChunkedFamily("Noto Serif SC", weights: weights)
        theme.typography.fonts.body = [family, "Noto Serif SC", "Songti SC"]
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
        captionTheme.typography.metrics.bodySize = 13.5
        captionTheme.typography.paragraphs.body.firstLineIndentEms = 38 / 13.5
        captionTheme.typography.metrics.lineHeight = 1.65
        captionTheme.palette.colors.ink = MDColor(hex: "#6f685c")
        if complete {
            try assemble(insert: nil, removing: [])
            return
        }
        for (first, ids) in [(3, ["2612.16829"]), (19, ["2612.16206", "2612.16393", "2612.16518"])] {
            var page = first
            for id in ids {
                guard let paper = source.papers.first(where: { $0.basic.id == id }),
                      let note = (paper.featured ?? paper.interested)?.note else { throw CocoaError(.fileReadCorruptFile) }
                let category = issue.articles.first { $0.id == id }?.note?.category ?? "模型 · Agent"
                try compose(paper.basic, note, category: category, featured: first == 3, page: &page)
            }
            spreads += stride(from: first, through: max(first + 5, page), by: 2)
        }
    }

    private func prepare(_ note: EditionSource.Paper.Section.Note) throws -> Prepared {
        let source = note.body
        var text = [String]()
        var figures = [Figure]()
        for block in MarkdownDocument(source).blocks {
            if block.inlines.count == 1, case .atom(.image(let img)) = block.inlines.first?.kind {
                let url = asset(book.resource(img.src))
                guard img.src == url.lastPathComponent, let file = CGImageSourceCreateWithURL(url as CFURL, nil),
                      let properties = CGImageSourceCopyPropertiesAtIndex(file, 0, nil) as? [CFString: Any],
                      let w = properties[kCGImagePropertyPixelWidth] as? CGFloat,
                      let h = properties[kCGImagePropertyPixelHeight] as? CGFloat, w > 0, h > 0
                else { throw CocoaError(.fileReadCorruptFile) }
                let scale = min(1, 604 / w, 480 / h)
                let size = CGSize(width: w * scale, height: h * scale)
                let caption = MarkdownFlow(MarkdownDocument(img.alt), typography: captionTheme.typography, resources: resources)
                    .fill(MarkdownRegion(width: 628, height: .infinity))
                figures.append(Figure(at: text.count, file: img.src, description: img.alt, size: size, caption: caption))
            } else {
                text.append((source as NSString).substring(with: NSRange(block.range)))
            }
        }
        let (body, terms) = try references(in: text.joined(separator: "\n\n"))
        let flow = MarkdownFlow(MarkdownDocument(body), typography: theme.typography, resources: resources)
        return Prepared(flow: flow, figures: figures, terms: terms,
                        body: flow.document.blocks.map { $0.plainText() })
    }

    private func compose(_ basic: EditionSource.Paper.Basic, _ note: EditionSource.Paper.Section.Note,
                         category: String, featured: Bool, page: inout Int) throws {
        try Task.checkCancellation()
        let article = try prepared[basic.id] ?? prepare(note)
        prepared[basic.id] = article
        let (flow, figures, terms) = (article.flow, article.figures, article.terms)
        func columns(_ h: CGFloat) -> MarkdownRegion {
            var region = MarkdownRegion(width: 628, height: h, columns: 2, gap: 31)
            if featured { region.balance = .never }
            return region
        }
        var cursor = MarkdownPosition.start
        var nextFigure = 0
        var block = 0
        while true {
            let tail = pages[page]?.last?.bottom
            if let tail, 894 - tail < 280 { page += 1; continue }
            var y = tail.map { $0 + 33 } ?? 65
            var header = [Text]()
            var rules = tail.map { [$0 + 16] } ?? []
            if cursor == .start {
                let size: CGFloat = featured ? 27 : 22
                let title = Text(note.title, font: CTFontCreateWithFontDescriptor(headline, size, nil),
                                 color: .paperInk, x: 0, y: y, width: 628, lineHeight: featured ? 34 : 28.6, balance: true, kern: size / 100)
                let english = Text(basic.title, font: CTFontCreateWithFontDescriptor(italic, 14.5, nil),
                                   color: .paperMuted, x: 0, y: title.rect.maxY + 6, width: 628, lineHeight: 20.3)
                y = english.rect.maxY + 10
                rules += [y, y + 32]
                let authors = basic.authors.components(separatedBy: ", ")
                let who = authors[0] + (authors.count > 1 ? " 等 \(authors.count) 人" : "")
                let sans = bylineFont
                header = [title, english, Text(who, font: sans, color: .paperMuted, x: 0, y: y + 8)]
                var edge: CGFloat = 628
                for label in ["en", "\(basic.id)v\(basic.version)", category] {
                    let kern: CGFloat = label == category ? 0.96 : 0
                    let w = ceil((label as NSString).size(withAttributes: [.font: sans, .kern: kern]).width) + 1
                    edge -= w
                    header.append(Text(label, font: sans, color: kern == 0 ? .paperInk : .paperMuted, x: edge, y: y + 8, kern: kern))
                    edge -= 14
                }
                y += tail == nil ? 49 : 45
            }
            var figure: Figure?
            if nextFigure < figures.count {
                let candidate = figures[nextFigure]
                if (cursor == .start || candidate.at <= block + 5) && (tail == nil || y + candidate.height + 6 * 25.23 <= 894) {
                    figure = candidate
                }
            }
            func trial(_ plate: Figure?) -> MarkdownFragment {
                flow.fill(columns(max(0, 894 - y - (plate?.height ?? 0))), from: cursor, following: columns(829),
                          minimumStartLines: tail == nil ? 0 : (plate == nil ? 5 : 6))
            }
            var body = trial(figure)
            if body.isEmpty && figure != nil { figure = nil; body = trial(nil) }
            if body.isEmpty && tail != nil { page += 1; continue }
            guard !body.isEmpty, body.end != cursor else { throw CocoaError(.fileReadCorruptFile) }
            if fullIssue {
                let left: CGFloat = page.isMultiple(of: 2) ? 64 : 36
                labels[page] = featured ? "Featured" : "Interested"
                if let title = header.first {
                    let heading = title.rect.offsetBy(dx: left, dy: 0)
                    var metadata = Magazine.Note(heading: heading, english: basic.title,
                        authors: header[2].string.string, category: category,
                        body: article.body)
                    metadata.version = basic.version
                    let summary = self.source.papers.first { $0.basic.id == basic.id }?.out.summary ?? ""
                    book.articles.append(Magazine.Article(id: basic.id, title: note.title, page: page,
                        summary: summary, figure: figures.first?.file, note: featured ? nil : metadata))
                    book.paperPages?[basic.id] = page
                }
                if let figure {
                    let frame = CGRect(x: left + 314 - figure.size.width / 2, y: y + 10,
                                       width: figure.size.width, height: figure.size.height)
                    book.plates[page, default: []].append(Magazine.Plate(file: figure.file, frame: frame,
                        label: "图 \(nextFigure + 1)", caption: MarkdownDocument(figure.description).blocks.map { $0.plainText() }.joined()))
                }
            }
            if figure != nil { nextFigure += 1 }
            if !header.isEmpty { registerLinks(basic, page, pdf: header[3].rect, abstract: header[4].rect) }
            register(terms, page, body, y: y + (figure?.height ?? 0))
            pages[page, default: []].append(Portion(id: basic.id, header: header, rules: rules, figure: figure, number: nextFigure, top: y,
                                                  flow: flow, body: body))
            if body.isFinished { break }
            cursor = body.end
            block = body.lines.last?.block ?? block
            page += 1
        }
        guard nextFigure == figures.count else { throw CocoaError(.fileReadCorruptFile) }
    }

    func draw(_ page: Int, in ctx: CGContext) throws {
        if let insert = book.insert, insert.articleID(on: page) != nil {
            try insert.draw(page, in: ctx) { _ in throw CocoaError(.fileReadCorruptFile) }
            drawTerms(page, in: ctx)
            for plate in book.plates[page] ?? [] {
                ctx.saveGState()
                ctx.setBlendMode(.multiply)
                ctx.paint(try web.bitmap(plate.file), at: plate.frame)
                ctx.restoreGState()
            }
            return
        }
        let portions = pages[page] ?? []
        if !fullIssue && portions.isEmpty {
            if !spreads.contains((page - 1) / 2 * 2 + 1) { try web.draw(page, in: ctx) }
            return
        }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        ctx.saveGState()
        defer { ctx.restoreGState(); NSGraphicsContext.restoreGraphicsState() }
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
            for rect in sheet.underlines { ctx.fill(rect) }
        }
        for part in portions {
            part.header.forEach { $0.draw() }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            for link in part.header.dropFirst(3).prefix(2) {
                ctx.fill(CGRect(x: link.rect.minX, y: link.rect.maxY + 1, width: link.rect.width, height: 1))
            }
            part.rules.forEach(line)
            if let fig = part.figure {
                let backing = CGRect(x: 0, y: part.top, width: 628, height: fig.size.height + 20)
                ctx.setFillColor(NSColor.plateTone.cgColor)
                ctx.addPath(CGPath(roundedRect: backing, cornerWidth: 5, cornerHeight: 5, transform: nil))
                ctx.fillPath()
                ctx.saveGState()
                ctx.setBlendMode(.multiply)
                ctx.paint(try web.bitmap(fig.file), at: CGRect(x: 314 - fig.size.width / 2, y: part.top + 10,
                                                               width: fig.size.width, height: fig.size.height))
                ctx.restoreGState()
                Text("图 \(part.number)", font: figureFont, color: .paperAccent,
                     x: 0, y: backing.maxY + 11, kern: 0.9).draw()
                draw(fig.caption, at: 0, backing.maxY + 8, captionTheme.palette)
            }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(CGRect(x: 313.5, y: part.y, width: 1, height: part.body.usedHeight))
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
    func typeset() throws -> Magazine {
        guard FileManager.default.fileExists(atPath: asset(resource("edition.json")).path) else { return self }
        return try TypesetPages(self, complete: true).published()
    }
}

extension TypesetPages {
    fileprivate func published() -> Magazine {
        var result = book
        result.publication = self
        return result
    }

    func publishing(_ insert: FeaturedInsert, removing: Set<String>) throws -> Magazine {
        try TypesetPages(copying: self, insert: insert, removing: removing).published()
    }

    private struct Sheet {
        struct Piece {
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
        var underlines = [CGRect]()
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

    private func assemble(insert: FeaturedInsert?, removing: Set<String>) throws {
        let featured = source.papers.filter { $0.tier == "featured" }
        let notes = source.papers.filter { $0.tier == "interested" && !removing.contains($0.basic.id) }
        let related = source.papers.filter { $0.tier == "related" }
        book.insert = insert
        book.sections = ["Briefing": 1]
        book.articles = []
        book.plates = [:]
        book.links = [:]
        book.paperPages = [:]
        book.featuredCount = featured.count + (insert?.proofs.count ?? 0)
        if let insert {
            for (i, proof) in insert.proofs.enumerated() {
                let article = proof.article
                let page = 3 + 2 * i
                book.articles.append(.init(id: article.id, title: article.title, page: page, summary: article.summary,
                                           figure: article.figure, note: nil))
                if let id = article.id { book.paperPages?[id] = page }
                if let paper = source.papers.first(where: { $0.basic.id == article.id }), proof.selectable.links.count == 2 {
                    registerLinks(paper.basic, page, pdf: proof.selectable.links[1].rect, abstract: proof.selectable.links[0].rect, absolute: true)
                }
                if let id = article.id, let original = prepared[id], let run = ReadingRun(proof.selectable) {
                    let text = proof.selectable.text as NSString
                    let sourceText = original.flow.document.source as NSString
                    var cursor = 0
                    for ref in original.terms {
                        guard let term = source.terms[ref.id] else { continue }
                        let label = sourceText.substring(with: NSRange(ref.range))
                        let match = text.range(of: label, range: NSRange(location: cursor, length: text.length - cursor))
                        guard match.location != NSNotFound else { continue }
                        cursor = NSMaxRange(match)
                        for box in run.rects(match.location..<cursor) {
                            let side = box.midX >= 728 ? 1 : 0
                            let frame = box.offsetBy(dx: -CGFloat(side * 728), dy: 0)
                            targets[page + side, default: []].append(Target(frame: frame, action: .term(term)))
                        }
                    }
                }
                if let plate = proof.plate { book.plates[page] = [plate] }
            }
        }
        var page = 2
        try guide("featured", title: "今日导读", page: &page)
        if book.featuredCount > 0 { book.sections["Featured"] = 3 }
        page += insert?.count ?? 0
        for paper in featured {
            page += 1
            try story(paper, featured: true, page: &page)
        }
        if !notes.isEmpty {
            page += 1
            opener("Interested", list: notes, page: page)
            page += 1
            try guide("interested", title: "Interested 导读", page: &page)
            page += 1
            try index(notes, page: &page)
            page += 1
            for paper in notes { try story(paper, featured: false, page: &page) }
        }
        if !related.isEmpty {
            page += 1
            opener("Related", list: related, page: page)
            page += 1
            try guide("related", title: "Related 导读", page: &page)
            page += 1
            try digest(related, page: &page)
        }
        book.relatedLast = page
        contents(1, notes: notes, related: related, summary: false)
        if page.isMultiple(of: 2) {
            page += 1
            contents(page, notes: notes, related: related, summary: true)
        }
        book.pages = page + 1
        matter[book.pages, default: Sheet()].text.append(Text("本期完", font: bylineFont, color: .paperMuted,
                                                              x: 0, y: 866, kern: 2))
        for item in destinations {
            guard let target = book.paperPages?[item.paper] else { continue }
            link(item.page, item.frame, to: target)
            if item.number {
                matter[item.page, default: Sheet()].text.append(Text(String(target), font: folioFont, color: .paperMuted,
                    x: item.frame.maxX - 28, y: item.frame.minY + 10, width: 28, alignment: .right))
            } else {
                matter[item.page, default: Sheet()].underlines.append(CGRect(x: item.frame.minX,
                    y: item.frame.maxY - 2, width: item.frame.width, height: 0.8))
            }
        }
    }

    private func story(_ paper: EditionSource.Paper, featured: Bool, page: inout Int) throws {
        guard let note = (paper.featured ?? paper.interested)?.note else { throw CocoaError(.fileReadCorruptFile) }
        try compose(paper.basic, note, category: paper.basic.categories.joined(separator: " · "), featured: featured, page: &page)
    }

    private var day: String {
        let parts = source.date.split(separator: "-").compactMap { Int($0) }
        return parts.count == 3 ? "\(parts[1]) 月 \(parts[2]) 日" : source.date
    }

    private func opener(_ title: String, list: [EditionSource.Paper], page: Int) {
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
        let counts = Dictionary(grouping: list.flatMap { $0.basic.categories }, by: { $0 }).mapValues(\.count)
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

    private func startSheet(_ page: Int, section: String, title: String) {
        labels[page] = section
        var sheet = Sheet()
        sheet.text.append(Text(title, font: figureFont, color: .paperMuted, x: 0, y: 63, kern: 1.2))
        sheet.lines.append(CGRect(x: 313.5, y: 94, width: 1, height: 800))
        matter[page] = sheet
    }

    private func references(in raw: String) throws -> (String, [Reference]) {
        let pattern = try NSRegularExpression(pattern: #"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]"#)
        var refs = [Reference]()
        var body = ""
        let ns = raw as NSString
        var offset = 0
        for match in pattern.matches(in: raw, range: NSRange(location: 0, length: ns.length)) {
            body += ns.substring(with: NSRange(location: offset, length: match.range.location - offset))
            let id = ns.substring(with: match.range(at: 1))
            let label = match.range(at: 2).location == NSNotFound ? source.terms[id]?.term ?? id : ns.substring(with: match.range(at: 2))
            let start = body.utf16.count
            body += label
            refs.append((id, start..<body.utf16.count))
            offset = NSMaxRange(match.range)
        }
        body += ns.substring(from: offset)
        return (body, refs)
    }

    private func register(_ refs: [Reference], _ page: Int, _ fragment: MarkdownFragment, y: CGFloat) {
        for ref in refs {
            guard let term = source.terms[ref.id] else { continue }
            for box in fragment.selectionRects(ref.range) {
                let frame = box.rect.offsetBy(dx: page.isMultiple(of: 2) ? 64 : 36, dy: y)
                targets[page, default: []].append(Target(frame: frame, action: .term(term)))
            }
        }
    }

    private func registerLinks(_ basic: EditionSource.Paper.Basic, _ page: Int, pdf: CGRect, abstract: CGRect, absolute: Bool = false) {
        let x: CGFloat = absolute ? 0 : page.isMultiple(of: 2) ? 64 : 36
        for (path, box) in [("abs", abstract), ("pdf", pdf)] {
            let url = URL(string: "https://arxiv.org")!.appending(path: path).appending(component: "\(basic.id)v\(basic.version)")
            targets[page, default: []].append(Target(frame: box.offsetBy(dx: x, dy: 0), action: .paper(url)))
        }
    }

    private func guide(_ key: String, title: String, page: inout Int) throws {
        let section = key.capitalized
        let raw = source.guides[key] ?? nil
        guard let raw, !raw.isEmpty else { labels[page] = section; return }
        let (body, refs) = try references(in: raw)
        let flow = MarkdownFlow(MarkdownDocument(body), typography: theme.typography, resources: resources)
        var cursor = MarkdownPosition.start
        while true {
            startSheet(page, section: section, title: title)
            let fragment = flow.fill(MarkdownRegion(width: 628, height: 800, columns: 2, gap: 31), from: cursor)
            guard !fragment.isEmpty, fragment.end != cursor else { throw CocoaError(.fileReadCorruptFile) }
            matter[page]?.lines[0].size.height = fragment.usedHeight
            matter[page]?.fragments.append(.init(flow: flow, fragment: fragment, palette: theme.palette, x: 0, y: 94))
            register(refs, page, fragment, y: 94)
            for (id, range) in refs where id.hasPrefix("@") {
                for selection in fragment.selectionRects(range) {
                    destinations.append(.init(page: page, frame: selection.rect.offsetBy(dx: 0, dy: 94), paper: String(id.dropFirst())))
                }
            }
            if fragment.isFinished { break }
            page += 1
            cursor = fragment.end
        }
    }

    private func index(_ list: [EditionSource.Paper], page: inout Int) throws {
        let title = "本版 \(list.count) 篇"
        startSheet(page, section: "Interested", title: title)
        var x: CGFloat = 0
        var y: CGFloat = 94
        for paper in list {
            guard let note = paper.interested?.note else { throw CocoaError(.fileReadCorruptFile) }
            func label() -> Text {
                Text(note.title, font: indexFont, color: .paperInk, x: x, y: y + 7, width: 269, lineHeight: 20.25)
            }
            var row = label()
            if row.rect.maxY + 8 > 894 {
                if x > 0 { page += 1; startSheet(page, section: "Interested", title: title); x = 0 }
                else { x = 329.5 }
                y = 94
                row = label()
            }
            let rect = CGRect(x: x, y: y, width: 298.5, height: row.rect.height + 15)
            matter[page]?.text.append(row)
            matter[page]?.lines.append(CGRect(x: x, y: y, width: rect.width, height: 1))
            destinations.append(.init(page: page, frame: rect, paper: paper.basic.id, number: true))
            y = rect.maxY
        }
    }

    private func digest(_ list: [EditionSource.Paper], page: inout Int) throws {
        let title = "Related · \(list.count) 篇"
        startSheet(page, section: "Related", title: title)
        var x: CGFloat = 0
        var y: CGFloat = 94
        var style = captionTheme.typography
        style.paragraphs.body.firstLineIndentEms = 0
        style.metrics.bodySize = 12
        style.metrics.lineHeight = 1.56
        for paper in list {
            let basic = paper.basic
            let summary = paper.related?.summary ?? paper.out.summary
            let flow = MarkdownFlow(MarkdownDocument(summary), typography: style, resources: resources)
            let body = flow.fill(MarkdownRegion(width: 298.5, height: .infinity))
            let font = CTFontCreateWithFontDescriptor(italic, 13, nil)
            func heading() -> Text {
                Text(basic.title, font: font, color: .paperInk, x: x, y: y + 8, width: 298.5, lineHeight: 16.9)
            }
            var head = heading()
            if head.rect.maxY + body.usedHeight + 30 > 894 {
                if x > 0 { page += 1; startSheet(page, section: "Related", title: title); x = 0 }
                else { x = 329.5 }
                y = 94
                head = heading()
            }
            guard head.rect.maxY + body.usedHeight + 30 <= 894 else { throw CocoaError(.fileReadCorruptFile) }
            book.paperPages?[basic.id] = page
            matter[page]?.lines.append(CGRect(x: x, y: y, width: 298.5, height: 1))
            matter[page]?.text.append(head)
            matter[page]?.fragments.append(.init(flow: flow, fragment: body, palette: theme.palette, x: x, y: head.rect.maxY + 3))
            y = head.rect.maxY + 6 + body.usedHeight
            matter[page]?.text.append(Text(basic.categories.joined(separator: " · "), font: folioFont,
                                           color: .paperMuted, x: x, y: y, width: 178))
            func rightAligned(_ label: String, end: CGFloat) -> Text {
                let width = ceil((label as NSString).size(withAttributes: [.font: folioFont]).width + 1)
                return Text(label, font: folioFont, color: .paperInk, x: end - width, y: y)
            }
            let en = rightAligned("en", end: x + 298.5)
            let id = rightAligned("\(basic.id)v\(basic.version)", end: en.rect.minX - 12)
            matter[page]?.text += [id, en]
            registerLinks(basic, page, pdf: en.rect, abstract: id.rect)
            y += 24
            let top = head.rect.minY - 8
            matter[page]?.articles.append(ArticleArea(id: basic.id, frame: CGRect(x: x, y: top, width: 298.5, height: y - top)))
        }
    }

    private func contents(_ page: Int, notes: [EditionSource.Paper], related: [EditionSource.Paper], summary: Bool) {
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
            let text = Text(value, font: font, color: .paperInk, x: 90, y: y + 12, width: 500, lineHeight: 24.65)
            sheet.lines.append(CGRect(x: 0, y: y, width: 628, height: 1))
            sheet.text.append(Text(label, font: folioFont, color: label == "Featured" ? .paperAccent : .paperMuted,
                                   x: 0, y: y + 17))
            sheet.text.append(text)
            sheet.text.append(Text(target.map(String.init) ?? "↗", font: folioFont, color: .paperMuted,
                                   x: 590, y: y + 17, width: 38, alignment: .right))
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
        if let first = notes.first?.interested?.note {
            row("Interested", (summary ? "" : first.title + " 等 ") + "\(notes.count) 篇", book.sections["Interested"])
        }
        if let first = related.first {
            row("Related", (summary ? "" : first.basic.title + " 等 ") + "\(related.count) 篇", book.sections["Related"], english: !summary)
        }
        if !book.dropped.isEmpty { row("Dropped", "\(book.dropped.count) 篇", nil) }
        sheet.lines.append(CGRect(x: 0, y: y, width: 628, height: 1))
        matter[page] = sheet
    }
}

extension TypesetPages {
    func searchTitle(_ id: String) -> String? {
        book.articles.first { $0.id == id }?.title ?? source.papers.first { $0.basic.id == id }?.basic.title
    }

    func readingSelection(on spread: Int) -> ReadingSelection {
        var areas = [ArticleArea]()
        for page in spread...spread + 1 {
            let side = CGFloat(page - spread) * 728
            let x = side + (page.isMultiple(of: 2) ? 64 : 36)
            if let id = book.insert?.articleID(on: page) {
                areas.append(ArticleArea(id: id, frame: CGRect(x: x, y: 65, width: 628, height: 829)))
            }
            for part in pages[page] ?? [] {
                let top = part.header.first?.rect.minY ?? part.top
                areas.append(ArticleArea(id: part.id, frame: CGRect(x: x, y: top, width: 628, height: part.bottom - top)))
            }
            for area in matter[page]?.articles ?? [] {
                areas.append(ArticleArea(id: area.id, frame: area.frame.offsetBy(dx: x, dy: 0)))
            }
        }
        return ReadingSelection(readingRuns(on: spread), areas: areas, fullText: articleText)
    }

    private func articleText(_ id: String) -> String {
        guard let paper = source.papers.first(where: { $0.basic.id == id }) else { return "" }
        let basic = paper.basic
        var paragraphs = [String]()
        if let proof = book.insert?.proofs.first(where: { $0.article.id == id }) {
            paragraphs = [proof.article.title, basic.title, basic.authors]
            if let plate = proof.plate { paragraphs.append(plate.caption) }
            paragraphs.append(proof.selectable.text.replacingOccurrences(of: "\n", with: "\n\n"))
        } else if let article = prepared[id], let note = (paper.featured ?? paper.interested)?.note {
            paragraphs = [note.title, basic.title, basic.authors]
            let doc = article.flow.document
            var cursor = 0
            for figure in article.figures {
                let end = figure.at < doc.blocks.count ? doc.blocks[figure.at].range.lowerBound : doc.source.utf16.count
                if end > cursor { paragraphs.append(ReadingRun.plain(doc, cursor..<end)) }
                paragraphs.append(ReadingRun.plain(MarkdownDocument(figure.description)))
                cursor = end
            }
            if cursor < doc.source.utf16.count { paragraphs.append(ReadingRun.plain(doc, cursor..<doc.source.utf16.count)) }
        } else {
            paragraphs = [basic.title, basic.authors, ReadingRun.plain(MarkdownDocument(paper.related?.summary ?? paper.out.summary))]
        }
        return paragraphs.filter { !$0.isEmpty }.joined(separator: "\n\n")
    }

    func readingRuns(on spread: Int) -> [ReadingRun] {
        var runs = [ReadingRun]()
        for page in spread...spread + 1 {
            let side = page - spread
            if let insert = book.insert, insert.articleID(on: page) != nil {
                if side == 0 {
                    let proof = insert.proofs[(page - 3) / 2].selectable
                    runs += proof.labels.compactMap { ReadingRun($0, x: 0) }
                    if let body = ReadingRun(proof) { runs.append(body) }
                }
                continue
            }
            let x: CGFloat = side == 0 ? 36 : 728 + 64
            if let sheet = matter[page] {
                var items = sheet.text.compactMap { ReadingRun($0, x: x) }
                items += sheet.fragments.compactMap {
                    ReadingRun($0.fragment, document: $0.flow.document, x: x + $0.x, y: $0.y, flow: $0.flow)
                }
                func order(_ run: ReadingRun) -> (Int, CGFloat, CGFloat) {
                    let box = run.frames[0]
                    return (!sheet.fragments.isEmpty && box.minX > x + 320 ? 1 : 0, box.minY.rounded(), box.minX)
                }
                runs += items.sorted { order($0) < order($1) }
            }
            for part in pages[page] ?? [] {
                runs += part.header.sorted { ($0.rect.minY, $0.rect.minX) < ($1.rect.minY, $1.rect.minX) }
                    .compactMap { ReadingRun($0, x: x) }
                if let fig = part.figure,
                   let caption = ReadingRun(fig.caption, document: MarkdownDocument(fig.description),
                                            x: x, y: part.top + fig.size.height + 28) {
                    runs.append(caption)
                }
                if let body = ReadingRun(part.body, document: part.flow.document, x: x, y: part.y, flow: part.flow) {
                    runs.append(body)
                }
            }
        }
        return runs
    }
}
