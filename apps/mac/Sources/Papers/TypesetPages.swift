import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

struct ArticleResources: MarkdownResources {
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
    private var hasCover: Bool { (source.guides["featured"] ?? nil)?.isEmpty ?? true }
    private var matter = [Int: Sheet]()
    private var destinations = [Destination]()
    private let fullIssue: Bool
    private let roman: CTFontDescriptor
    private typealias Text = OverviewLayout.Text
    private struct Figure {
        let at: Int
        let file, label, description: String
        let terms: [Reference]
        var size: CGSize
        let caption: MarkdownFragment
        var height: CGFloat { size.height + 28 + caption.usedHeight + 14 }
    }
    private struct Portion {
        let id: String
        let header: [Text]
        let rules: [CGFloat]
        let figure: Figure?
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
            case term(GlossaryLink)
            case paper(URL)
        }
    }
    private(set) var targets = [Int: [Target]]()
    private typealias Reference = (id: String, range: Range<Int>)
    private var prepared = [String: Prepared]()
    private var theme = MarkdownTheme.sample(dark: false)
    private var captionTheme: MarkdownTheme
    private(set) var spreads = [Int]()

    private init(copying base: TypesetPages, insert: FeaturedInsert) throws {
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
        try assemble(insert: insert)
    }

    init(_ issue: Magazine, complete: Bool = false) throws {
        guard let source = issue.source, source.date == issue.date else { throw CocoaError(.fileReadCorruptFile) }
        self.source = source
        book = issue
        fullIssue = complete
        web = PrintedPages(issue)
        resources = ArticleResources(math: try MarkdownAssets.engines())
        let fonts = try FileManager.default.contentsOfDirectory(at: asset("Serif"), includingPropertiesForKeys: nil)
        var weights = [Double: [URL]]()
        for weight in [400, 600, 700, 900] {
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
        func serif(_ weight: Int) throws -> CTFontDescriptor {
            let files = weights[Double(weight)] ?? []
            guard let latin = files.first(where: { $0.lastPathComponent.contains("-latin-") }),
                  let primary = faces(latin).first else { throw CocoaError(.fileReadCorruptFile) }
            return cascade(primary, files.filter { $0 != latin }.flatMap(faces))
        }
        headline = try serif(700)
        indexFont = CTFontCreateWithFontDescriptor(try serif(600), 13.5, nil)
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
            try assemble(insert: nil)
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

    private func prepare(_ note: EditionSource.Paper, typography: MarkdownTypography) throws -> Prepared {
        guard let source = note.body else { throw MagazineError("缺少 \(note.reference) 的正文") }
        var text = [String]()
        var figures = [Figure]()
        for block in MarkdownDocument(source).blocks {
            if block.inlines.count == 1, case .atom(.image(let img)) = block.inlines.first?.kind {
                guard let image = note.figures[img.src], image.width > 0, image.height > 0 else {
                    throw MagazineError("缺少 \(note.reference) 的插图 \(img.src)")
                }
                let w = CGFloat(image.width), h = CGFloat(image.height)
                let scale = min(1, 604 / w, 480 / h)
                let size = CGSize(width: w * scale, height: h * scale)
                let prefix = img.alt.prefixMatch(of: /^(图\s*[0-9]+)\s*[：:]\s*/)
                let label = prefix.map { String($0.1) } ?? "图 \(figures.count + 1)"
                let raw = String(img.alt.dropFirst(prefix?.0.count ?? 0))
                let (description, refs) = try references(in: raw)
                let caption = MarkdownFlow(MarkdownDocument(description), typography: captionTheme.typography, resources: resources)
                    .fill(MarkdownRegion(width: 628, height: .infinity))
                figures.append(Figure(at: text.count, file: img.src, label: label, description: description,
                                      terms: refs, size: size, caption: caption))
            } else {
                text.append((source as NSString).substring(with: NSRange(block.range)))
            }
        }
        guard Set(figures.map(\.file)) == Set(note.figures.keys) else {
            throw MagazineError("\(note.reference) 的插图与清单不符")
        }
        let (body, terms) = try references(in: text.joined(separator: "\n\n"))
        let flow = MarkdownFlow(MarkdownDocument(body), typography: typography, resources: resources)
        return Prepared(flow: flow, figures: figures, terms: terms,
                        body: flow.document.blocks.map { $0.plainText() })
    }

    private func compose(_ paper: EditionSource.Paper, category: String, featured: Bool, page: inout Int) throws {
        try Task.checkCancellation()
        let article = try prepared[paper.id] ?? prepare(paper, typography: theme.typography)
        prepared[paper.id] = article
        let (flow, figures, terms) = (article.flow, article.figures, article.terms)
        func columns(_ h: CGFloat) -> MarkdownRegion {
            var region = MarkdownRegion(width: 628, height: h, columns: 2, gap: 31)
            if featured { region.balance = .never }
            return region
        }
        var cursor = MarkdownPosition.start
        var nextFigure = 0
        if pages[page] != nil { page += 1 }
        while true {
            var y: CGFloat = 65
            var header = [Text]()
            var rules = [CGFloat]()
            if cursor == .start {
                let size: CGFloat = featured ? 27 : 22
                let title = Text(paper.title, font: CTFontCreateWithFontDescriptor(headline, size, nil),
                                 color: .paperInk, x: 0, y: y, width: 628, lineHeight: featured ? 34 : 28.6, balance: true, kern: size / 100)
                let english = Text(paper.originalTitle, font: CTFontCreateWithFontDescriptor(italic, 14.5, nil),
                                   color: .paperMuted, x: 0, y: title.rect.maxY + 6, width: 628, lineHeight: 20.3)
                y = english.rect.maxY + 10
                rules += [y, y + 32]
                let authors = paper.authors.components(separatedBy: ", ")
                let who = authors[0] + (authors.count > 1 ? " 等 \(authors.count) 人" : "")
                let sans = bylineFont
                header = [title, english, Text(who, font: sans, color: .paperMuted, x: 0, y: y + 8)]
                var edge: CGFloat = 628
                for label in ["en", paper.reference, category] {
                    let kern: CGFloat = label == category ? 0.96 : 0
                    let w = ceil((label as NSString).size(withAttributes: [.font: sans, .kern: kern]).width) + 1
                    edge -= w
                    header.append(Text(label, font: sans, color: kern == 0 ? .paperInk : .paperMuted, x: edge, y: y + 8, kern: kern))
                    edge -= 14
                }
                y += 49
            }
            var figure: Figure?
            if nextFigure < figures.count {
                var candidate = figures[nextFigure]
                let metrics = theme.typography.metrics
                let height = 894 - y - 4 * metrics.bodySize * metrics.lineHeight - (candidate.height - candidate.size.height)
                guard height > 0 else { throw MagazineError("\(paper.reference) 的图注过长") }
                if candidate.size.height > height {
                    candidate.size.width *= height / candidate.size.height
                    candidate.size.height = height
                }
                figure = candidate
            }
            let available = 894 - y - (figure?.height ?? 0)
            var body = flow.fill(columns(max(0, available)), from: cursor, following: columns(829))
            let remaining = figures.count - nextFigure
            if remaining > 1 && body.isFinished {
                body = flow.fill(columns(body.usedHeight / CGFloat(remaining)), from: cursor, following: columns(829))
            }
            guard !body.isEmpty, body.end != cursor else { throw MagazineError("第 \(page) 页无法容纳 \(paper.reference) 的正文") }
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
                if let figure {
                    let frame = CGRect(x: left + 314 - figure.size.width / 2, y: y + 10,
                                       width: figure.size.width, height: figure.size.height)
                    book.plates[page, default: []].append(Magazine.Plate(file: figure.file, frame: frame,
                        label: figure.label, caption: MarkdownDocument(figure.description).blocks.map { $0.plainText() }.joined()))
                    register(figure.terms, page, figure.caption, paper: paper, y: y + figure.size.height + 28)
                }
            }
            if figure != nil { nextFigure += 1 }
            if !header.isEmpty { registerLinks(paper, page, pdf: header[3].rect, abstract: header[4].rect) }
            register(terms, page, body, paper: paper, y: y + (figure?.height ?? 0))
            pages[page, default: []].append(Portion(id: paper.id, header: header, rules: rules, figure: figure, top: y,
                                                  flow: flow, body: body))
            if body.isFinished { break }
            cursor = body.end
            page += 1
        }
        guard nextFigure == figures.count else { throw MagazineError("\(paper.reference) 有 \(figures.count - nextFigure) 张图未排入") }
    }

    func draw(_ page: Int, in ctx: CGContext) throws {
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
                Text(fig.label, font: figureFont, color: .paperAccent,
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
        guard source != nil else { return self }
        return try TypesetPages(self, complete: true).published()
    }
}

extension TypesetPages {
    fileprivate func published() -> Magazine {
        var result = book
        result.publication = self
        return result
    }

    func publishing(_ insert: FeaturedInsert) throws -> Magazine {
        try TypesetPages(copying: self, insert: insert).published()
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

    private func assemble(insert: FeaturedInsert?) throws {
        let picks = insert?.proofs.compactMap(\.article.id) ?? []
        let selected = try picks.map { id in
            guard let paper = source.papers.first(where: { $0.id == id && $0.tier == "interested" }) else {
                throw MagazineError("无法找到精选笔记 \(id)")
            }
            return paper
        }
        let featured = selected + source.papers.filter { $0.tier == "featured" }
        let notes = source.papers.filter { $0.tier == "interested" && !picks.contains($0.id) }
        let skim = source.papers.filter { $0.tier == "skim" }
        let related = source.papers.filter { $0.tier == "related" }
        book.insert = insert
        book.sections = ["目录": 1]
        book.skimCount = skim.count
        book.articles = []
        book.plates = [:]
        book.links = [:]
        book.paperPages = [:]
        book.featuredCount = featured.count
        book.featuredPages = [:]
        let contentsPage = hasCover ? 2 : 1
        var page = contentsPage
        if book.featuredCount > 0 {
            if let guide = source.guides["featured"] ?? nil, !guide.isEmpty {
                try self.guide(guide, section: "Featured", page: &page)
            }
            book.sections["Featured"] = page + 1
            for paper in featured {
                page += 1
                let first = page
                try story(paper, featured: true, page: &page)
                if picks.contains(paper.id) { book.featuredPages[paper.id] = first...page }
            }
        }
        for (name, list) in [("Interested", notes), ("Skim", skim), ("Related", related)] {
            guard !list.isEmpty || (name == "Interested" && !selected.isEmpty) else { continue }
            if !list.isEmpty {
                page += 1
                opener(name, list: list, page: page)
            }
            if let text = source.guides[name.lowercased()] ?? nil, !text.isEmpty {
                if list.isEmpty { book.sections[name] = page + 1 }
                try guide(text, section: name, page: &page)
            }
            guard !list.isEmpty else { continue }
            page += 1
            if name == "Interested" || name == "Skim" {
                index(list, section: name, page: &page)
                page += 1
            }
            if name == "Interested" {
                for paper in list { try story(paper, featured: false, page: &page) }
            } else {
                try digest(list, section: name, page: &page)
            }
        }
        book.relatedLast = page
        contents(contentsPage, notes: notes, skim: skim, related: related, summary: false)
        if page.isMultiple(of: 2) {
            page += 1
            contents(page, notes: notes, skim: skim, related: related, summary: true)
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
        try compose(paper, category: paper.directions.joined(separator: " · "), featured: featured, page: &page)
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

    private func references(in raw: String) throws -> (String, [Reference]) {
        let pattern = try NSRegularExpression(pattern: #"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]"#)
        var refs = [Reference]()
        var body = ""
        let ns = raw as NSString
        var offset = 0
        for match in pattern.matches(in: raw, range: NSRange(location: 0, length: ns.length)) {
            body += ns.substring(with: NSRange(location: offset, length: match.range.location - offset))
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
            let label = match.range(at: 2).location == NSNotFound ? fallback : ns.substring(with: match.range(at: 2))
            let start = body.utf16.count
            body += label
            refs.append((id, start..<body.utf16.count))
            offset = NSMaxRange(match.range)
        }
        body += ns.substring(from: offset)
        return (body, refs)
    }

    private func register(_ refs: [Reference], _ page: Int, _ fragment: MarkdownFragment,
                          paper: EditionSource.Paper? = nil, x: CGFloat = 0, y: CGFloat) {
        let left: CGFloat = page.isMultiple(of: 2) ? 64 : 36
        for ref in refs {
            let boxes = fragment.selectionRects(ref.range)
            if ref.id.hasPrefix("@") {
                for box in boxes {
                    destinations.append(.init(page: page, frame: box.rect.offsetBy(dx: x, dy: y), paper: String(ref.id.dropFirst())))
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
                  url.scheme == "https", url.host == "arxiv.org" else { continue }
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

    private func guide(_ raw: String, section: String, page: inout Int) throws {
        let (body, refs) = try references(in: raw)
        let flow = MarkdownFlow(MarkdownDocument(body), typography: theme.typography, resources: resources)
        var cursor = MarkdownPosition.start
        repeat {
            page += 1
            startSheet(page, section: section)
            let fragment = flow.fill(MarkdownRegion(width: 628, height: 829, columns: 2, gap: 31), from: cursor)
            guard !fragment.isEmpty, fragment.end != cursor else { throw MagazineError("第 \(page) 页无法容纳 \(section) 导读") }
            matter[page]?.lines[0].size.height = fragment.usedHeight
            matter[page]?.fragments.append(.init(flow: flow, fragment: fragment, palette: theme.palette, x: 0, y: 65))
            register(refs, page, fragment, y: 65)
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
                Text(paper.title, font: indexFont, color: .paperInk, x: x, y: y + 7, width: 269, lineHeight: 20.25)
            }
            var row = label()
            if row.rect.maxY + 8 > 894 {
                if x > 0 { page += 1; startSheet(page, section: section, title: title); x = 0 }
                else { x = 329.5 }
                y = 94
                row = label()
            }
            let rect = CGRect(x: x, y: y, width: 298.5, height: row.rect.height + 15)
            matter[page]?.text.append(row)
            matter[page]?.lines.append(CGRect(x: x, y: y, width: rect.width, height: 1))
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
        style.paragraphs.body.firstLineIndentEms = skim ? 1.5 : 0
        style.metrics.bodySize = skim ? 13.5 : 12
        style.metrics.lineHeight = skim ? 1.59 : 1.56
        var x: CGFloat = 0
        var y = top
        startSheet(page, section: section)
        func advance() {
            if x == 0 {
                x = 329.5
            } else {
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
                article = Prepared(flow: flow, figures: [], terms: [], body: [summary])
            }
            let flow = article.flow
            func header() -> (labels: [Text], pdf: CGRect, abstract: CGRect, bottom: CGFloat) {
                var labels = [Text]()
                if skim {
                    labels.append(Text(paper.title, font: titleFont, color: .paperInk, x: x, y: y + 10,
                                       width: width, lineHeight: 22, balance: true))
                }
                let english = Text(paper.originalTitle, font: englishFont, color: skim ? .paperMuted : .paperInk,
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
            if height > available && (height <= column || bottom - head.bottom < 130 ||
                (x > 0 && height <= 2 * column)) {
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
                matter[page]?.fragments.append(.init(flow: flow, fragment: fragment, palette: theme.palette, x: x, y: y))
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
            let text = Text(value, font: font, color: .paperInk, x: 90, y: y + 12, width: 500, lineHeight: 24.65, balance: true)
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
        if let first = notes.first {
            row("Interested", (summary ? "" : first.title + " 等 ") + "\(notes.count) 篇", book.sections["Interested"])
        } else if let guide = book.sections["Interested"] {
            row("Interested", "导读", guide)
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
            let side = CGFloat(page - spread) * 728
            let x = side + (page.isMultiple(of: 2) ? 64 : 36)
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
        guard let paper = source.papers.first(where: { $0.id == id }) else { return "" }
        var paragraphs = [String]()
        if let article = prepared[id] {
            paragraphs = [paper.title, paper.originalTitle, paper.authors]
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
            paragraphs = [paper.originalTitle, paper.authors, ReadingRun.plain(MarkdownDocument(paper.summary ?? ""))]
        }
        return paragraphs.filter { !$0.isEmpty }.joined(separator: "\n\n")
    }

    func readingRuns(on spread: Int) -> [ReadingRun] {
        var runs = [ReadingRun]()
        for page in spread...spread + 1 {
            let side = page - spread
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
