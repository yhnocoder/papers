import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

private struct ProofResources: MarkdownResources {
    let math: (any MathTypesetter)?
    let mathPreamble = ""
    func imageSize(_ src: String) -> CGSize? { nil }
    func ref(label: String, target: String?) -> MarkdownRefHit? { nil }
    func highlight(lines: [String], language: String) -> [[CodeRun]]? { nil }
}

private struct ProofEdition: Decodable {
    struct Paper: Decodable {
        struct Basic: Decodable {
            let id, title, authors: String
            let version: Int
        }
        struct Section: Decodable {
            struct Note: Decodable {
                let title, body: String
            }
            let note: Note
        }
        let basic: Basic
        let interested, featured: Section?
    }
    let papers: [Paper]
}

final class TypesetPages: PageContent {
    private typealias Text = OverviewLayout.Text
    private struct Figure {
        let at: Int
        let file: String
        let size: CGSize
        let caption: MarkdownFragment
        var height: CGFloat { size.height + 28 + caption.usedHeight + 14 }
    }
    private struct Portion {
        let header: [Text]
        let rules: [CGFloat]
        let figure: Figure?
        let number: Int
        let top: CGFloat
        let body: MarkdownFragment
        let terms: [CGRect]
        var y: CGFloat { top + (figure?.height ?? 0) }
        var bottom: CGFloat { y + body.usedHeight }
    }
    private let headline: CTFontDescriptor
    private let italic: CTFontDescriptor
    private let bylineFont: NSFont
    private let folioFont: NSFont
    private let figureFont: NSFont
    private let web: PrintedPages
    private let resources: ProofResources
    private var pages = [Int: [Portion]]()
    private var theme = MarkdownTheme.sample(dark: false)
    private var captionTheme: MarkdownTheme
    private(set) var spreads = [Int]()

    init(_ issue: Magazine) throws {
        web = PrintedPages(issue)
        resources = ProofResources(math: try MarkdownAssets.engines())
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
        let black = (weights[900] ?? []).flatMap(faces)
        let latin = try face(faces(asset("Serif/noto-serif-sc-latin-900-normal.woff2")), "Black")
        headline = cascade(latin, black)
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
        let edition = try JSONDecoder().decode(ProofEdition.self, from: Data(contentsOf: asset("edition-2026-12-10.json")))
        for (first, ids) in [(3, ["2612.16829"]), (19, ["2612.16206", "2612.16393", "2612.16518"])] {
            var page = first
            for id in ids {
                guard let paper = edition.papers.first(where: { $0.basic.id == id }),
                      let note = (paper.featured ?? paper.interested)?.note else { throw CocoaError(.fileReadCorruptFile) }
                let category = issue.articles.first { $0.id == id }?.note?.category ?? "模型 · Agent"
                try compose(paper.basic, note, category: category, featured: first == 3, page: &page)
            }
            spreads += stride(from: first, through: max(first + 5, page), by: 2)
        }
    }

    private func compose(_ basic: ProofEdition.Paper.Basic, _ note: ProofEdition.Paper.Section.Note,
                         category: String, featured: Bool, page: inout Int) throws {
        let source = note.body
        var text = [String]()
        var figures = [Figure]()
        for block in MarkdownDocument(source).blocks {
            if block.inlines.count == 1, case .atom(.image(let img)) = block.inlines.first?.kind {
                let picture = try web.bitmap(img.src)
                let width = min(604, CGFloat(picture.width))
                let size = CGSize(width: width, height: width * CGFloat(picture.height) / CGFloat(picture.width))
                let caption = MarkdownFlow(MarkdownDocument(img.alt), typography: captionTheme.typography, resources: resources)
                    .fill(MarkdownRegion(width: 628, height: .infinity))
                figures.append(Figure(at: text.count, file: img.src, size: size, caption: caption))
            } else {
                text.append((source as NSString).substring(with: NSRange(block.range)))
            }
        }
        let raw = text.joined(separator: "\n\n")
        let token = try NSRegularExpression(pattern: #"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]"#)
        let bodyText = NSMutableString(string: raw)
        var terms = [Range<Int>]()
        var removed = 0
        for match in token.matches(in: raw, range: NSRange(location: 0, length: raw.utf16.count)) {
            let label = match.range(at: match.range(at: 2).location == NSNotFound ? 1 : 2)
            let start = match.range.location - removed
            terms.append(start..<(start + label.length))
            bodyText.replaceCharacters(in: NSRange(location: start, length: match.range.length),
                                       with: (raw as NSString).substring(with: label))
            removed += match.range.length - label.length
        }
        let flow = MarkdownFlow(MarkdownDocument(bodyText as String), typography: theme.typography, resources: resources)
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
            if figure != nil { nextFigure += 1 }
            pages[page, default: []].append(Portion(header: header, rules: rules, figure: figure, number: nextFigure, top: y,
                                                  body: body, terms: terms.flatMap { body.selectionRects($0).map(\.rect) }))
            if body.isFinished { break }
            cursor = body.end
            block = body.lines.last?.block ?? block
            page += 1
        }
        guard nextFigure == figures.count else { throw CocoaError(.fileReadCorruptFile) }
    }

    func draw(_ page: Int, in ctx: CGContext) throws {
        guard let portions = pages[page] else {
            if !spreads.contains((page - 1) / 2 * 2 + 1) { try web.draw(page, in: ctx) }
            return
        }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        ctx.saveGState()
        defer { ctx.restoreGState(); NSGraphicsContext.restoreGraphicsState() }
        let left = !page.isMultiple(of: 2)
        ctx.translateBy(x: left ? 36 : 64, y: 0)
        let section = page < 19 ? "Featured" : "Interested"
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
            ctx.saveGState()
            ctx.setStrokeColor(NSColor.paperMuted.cgColor)
            ctx.setLineDash(phase: 0, lengths: [1, 2])
            for rect in part.terms {
                let y = part.y + rect.maxY - 2
                ctx.move(to: CGPoint(x: rect.minX, y: y))
                ctx.addLine(to: CGPoint(x: rect.maxX, y: y))
            }
            ctx.strokePath()
            ctx.restoreGState()
        }
    }
}
