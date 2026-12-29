import AppKit

final class FeaturedInsert: Sendable {
    let original: Magazine
    let proofs: [FeatureProof]
    private let contents: Data
    private let rows: [Magazine.Link]
    private let offset: CGFloat
    private let top: CGFloat = 94
    var count: Int { proofs.count * 2 }

    @MainActor
    init(in issue: Magazine, proofs: [FeatureProof]) {
        precondition(!proofs.isEmpty)
        let original = issue.original
        self.original = original
        self.proofs = proofs
        var links = [Magazine.Link]()
        let top = self.top
        var y = top
        contents = FeatureProof.pdf { ctx in
            func row(_ label: String, page: Int) {
                let text = OverviewLayout.Text(label, font: NSFont(name: "Songti SC Bold", size: 17) ?? .boldSystemFont(ofSize: 17),
                                               color: .paperInk, x: 126, y: y + 12, width: 498, lineHeight: 24.65)
                ctx.setFillColor(NSColor.paperLine.cgColor)
                ctx.fill(CGRect(x: 36, y: y, width: 628, height: 1))
                OverviewLayout.Text("Featured", font: .systemFont(ofSize: 11.5, weight: .medium),
                                    color: .paperAccent, x: 36, y: y + 18).draw()
                OverviewLayout.Text(String(page), font: .monospacedDigitSystemFont(ofSize: 11.5, weight: .regular),
                                    color: .paperMuted, x: 625, y: y + 18, width: 39, alignment: .right).draw()
                text.draw()
                links.append(Magazine.Link(frame: CGRect(x: 126, y: y, width: 538, height: text.rect.height + 25), target: page))
                y += text.rect.height + 25
            }
            for (index, proof) in proofs.enumerated() {
                let page = 3 + 2 * index
                if y - top > 305 && index < proofs.count - 1 {
                    row("另有 \(proofs.count - index) 篇精选", page: page)
                    break
                }
                row(proof.article.title, page: page)
            }
        }
        offset = y - top
        rows = links
    }

    func shifted(_ page: Int) -> Int { page < 3 ? page : page + count }

    func start(of id: String) -> Int? {
        proofs.firstIndex { $0.article.id == id }.map { 3 + 2 * $0 }
    }

    func articleID(on page: Int) -> String? {
        guard (3..<(3 + count)).contains(page) else { return nil }
        return proofs[(page - 3) / 2].article.id
    }

    func originalPage(_ page: Int) -> Int {
        if page < 3 { return page }
        if page < 3 + count { return proofs[(page - 3) / 2].article.page }
        return page - count
    }

    private func target(_ target: Int, on page: Int) -> Int {
        if page > (original.relatedLast ?? original.pages), target == original.sections["Featured"] { return 3 }
        return shifted(target)
    }

    func publish() -> Magazine {
        var issue = original
        issue.insert = self
        issue.pages += count
        issue.relatedLast = original.relatedLast.map(shifted)
        issue.sections = original.sections.mapValues(shifted)
        issue.sections["Featured"] = 3
        issue.paperPages = original.paperPages?.mapValues(shifted)
        issue.featuredCount += proofs.count
        issue.articles = proofs.enumerated().map { index, proof in
            let a = proof.article
            return Magazine.Article(id: a.id, title: a.title, page: 3 + index * 2,
                                    summary: a.summary, figure: a.figure, note: nil)
        } + original.articles.map { article in
            var result = article
            result.page = shifted(article.page)
            return result
        }
        issue.plates = [:]
        issue.links = [1: rows]
        for (page, plates) in original.plates { issue.plates[shifted(page)] = plates }
        for (page, links) in original.links {
            issue.links[shifted(page), default: []] += links.map {
                Magazine.Link(frame: $0.frame.offsetBy(dx: 0, dy: page == 1 ? offset : 0),
                              target: target($0.target, on: page))
            }
        }
        for (index, proof) in proofs.enumerated() {
            let first = 3 + 2 * index
            if let id = proof.article.id { issue.featuredPages[id] = first...(first + 1) }
            if let plate = proof.plate { issue.plates[first] = [plate] }
        }
        return issue
    }

    func draw(_ page: Int, in ctx: CGContext, bitmap: (Int) throws -> CGImage) throws {
        ctx.saveGState()
        defer { ctx.restoreGState() }
        if (3..<(3 + count)).contains(page) {
            let proof = proofs[(page - 3) / 2]
            let right = page.isMultiple(of: 2)
            try FeatureProof.printPage(right ? proof.right : proof.left, in: ctx)
            let x: CGFloat = right ? 64 : 36
            label("Featured", x: right ? x : x + 628, y: 35.5, right: !right, in: ctx)
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(CGRect(x: x, y: 50, width: 628, height: 1))
            folio(page, in: ctx)
            return
        }
        let source = originalPage(page)
        let image = try bitmap(source)
        if page == 2 {
            ctx.paint(image, at: SpreadGeometry.page)
            return
        }
        if page == 1 {
            ctx.saveGState()
            ctx.clip(to: CGRect(x: 0, y: 0, width: 728, height: top))
            ctx.paint(image, at: SpreadGeometry.page)
            ctx.restoreGState()
            try FeatureProof.printPage(contents, in: ctx)
            ctx.translateBy(x: 0, y: offset)
            ctx.clip(to: CGRect(x: 0, y: top, width: 728, height: 920 - top))
        }
        let numbers = original.references?[source] ?? []
        let end = source > (original.relatedLast ?? original.pages)
        let featured = end ? original.links[source]?.first(where: { $0.target == original.sections["Featured"] }) : nil
        ctx.saveGState()
        ctx.addRect(SpreadGeometry.page)
        ctx.addRect(CGRect(x: page.isMultiple(of: 2) ? 655 : 33, y: 24, width: 40, height: 21))
        for ref in numbers { ctx.addRect(ref.frame.insetBy(dx: -2, dy: -3)) }
        if let featured { ctx.addRect(featured.frame) }
        ctx.clip(using: .evenOdd)
        ctx.paint(image, at: SpreadGeometry.page)
        ctx.restoreGState()
        folio(page, in: ctx)
        for ref in numbers {
            label(String(target(ref.target, on: source)), x: ref.frame.maxX, y: ref.frame.midY, right: true,
                  size: ref.section == nil ? 11 : 11.5, kern: 0, in: ctx)
        }
        if let featured {
            label("\(original.featuredCount + proofs.count) 篇", x: featured.frame.minX, y: featured.frame.midY,
                  right: false, size: 15, kern: 0, in: ctx)
        }
    }

    private func folio(_ page: Int, in ctx: CGContext) {
        let right = page.isMultiple(of: 2)
        label(String(page), x: right ? 692 : 36, y: 35.5, right: right, in: ctx)
    }

    private func label(_ text: String, x: CGFloat, y: CGFloat, right: Bool, size: CGFloat = 11,
                       kern: CGFloat = 0.8, in ctx: CGContext) {
        let string = NSAttributedString(string: text, attributes: [
            .font: NSFont.systemFont(ofSize: size), .foregroundColor: NSColor.paperMuted, .kern: kern
        ])
        let line = CTLineCreateWithAttributedString(string)
        let width = CTLineGetTypographicBounds(line, nil, nil, nil)
        ctx.saveGState()
        ctx.translateBy(x: right ? x - width : x, y: y + size * 0.36)
        ctx.scaleBy(x: 1, y: -1)
        ctx.textMatrix = .identity
        ctx.textPosition = .zero
        CTLineDraw(line, ctx)
        ctx.restoreGState()
    }
}

extension Magazine {
    var original: Magazine { insert?.original ?? self }

    func originalPage(_ page: Int) -> Int {
        guard let insert else { return page }
        if publication == nil { return insert.originalPage(page) }
        return original.project(page, from: self)
    }

    func fromOriginal(_ page: Int) -> Int {
        guard let insert else { return page }
        if publication == nil { return insert.shifted(page) }
        return project(page, from: original)
    }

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
        let source = old.originalPage(page)
        return fromOriginal(original.project(source, from: old.original))
    }
}
