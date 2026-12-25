import AppKit
import MarkdownUI

struct Press: Sendable {
  let library: Library
  let book: Publication

  static func contour(left: Bool) -> CGPath {
    let w = Sheet.width
    let h = Sheet.height
    let path = CGMutablePath()
    path.move(to: CGPoint(x: 0, y: 5))
    path.addCurve(to: CGPoint(x: 32, y: 0), control1: CGPoint(x: 4, y: 1), control2: CGPoint(x: 13, y: 0))
    path.addLine(to: CGPoint(x: w - 7, y: 0))
    path.addQuadCurve(to: CGPoint(x: w, y: 7), control: CGPoint(x: w, y: 0))
    path.addLine(to: CGPoint(x: w, y: h - 7))
    path.addQuadCurve(to: CGPoint(x: w - 7, y: h), control: CGPoint(x: w, y: h))
    path.addLine(to: CGPoint(x: 32, y: h))
    path.addCurve(to: CGPoint(x: 0, y: h - 5), control1: CGPoint(x: 13, y: h), control2: CGPoint(x: 4, y: h - 1))
    path.closeSubpath()
    var mirror = CGAffineTransform(a: -1, b: 0, c: 0, d: 1, tx: w, ty: 0)
    return left ? path.copy(using: &mirror)! : path
  }

  func raster(_ page: Int) -> CGImage {
    bitmap(Sheet.size, scale: 2) { ctx in draw(page, in: ctx, scale: 2) }
  }

  func draw(_ page: Int, in ctx: CGContext, scale: CGFloat) {
    let left = page.isMultiple(of: 2)
    let h = Sheet.height
    ctx.saveGState()
    ctx.addPath(Self.contour(left: left))
    ctx.clip()
    ctx.setFillColor(Ink.cream.cgColor)
    ctx.fill(Sheet.rect)
    ctx.saveGState()
    ctx.setAlpha(0.7)
    for ix in 0...1 {
      for iy in 0...1 {
        ctx.image(library.paper, in: CGRect(x: ix * 418, y: iy * 418, width: 418, height: 418))
      }
    }
    ctx.restoreGState()
    let x = book.origin(page).x
    let end = x + Sheet.column
    let article = book.article
    if left {
      let mast = Typeset("arXiv", font: roman(19))
      mast.draw(x, 20)
      label("Daily", x + mast.size.width + 4, 20, roman(19, italic: true), Ink.red)
      label(
        article.date.replacingOccurrences(of: "-", with: "  /  "), end, 26, mono(10.4, .medium), Ink.muted,
        tracking: 0.4, align: 1)
    } else {
      label("精选论文   /   \(article.index)", x, 24, sans(11.5, .medium), Ink.muted, tracking: 1.3)
      label("arXiv  \(article.id)  ↗", end, 25, mono(11), Ink.muted, align: 1)
    }
    line(x, 47, Sheet.column, Ink.light, 0.8)
    if page == 0 { book.opening.draw(article, at: x) }
    let leaf = book.pages[page]
    if leaf.isIndex {
      glossary(x)
    } else {
      ctx.saveGState()
      let body = book.bodyRect(page)
      ctx.clip(to: body.insetBy(dx: -6, dy: 0))
      ctx.translateBy(x: x, y: book.origin(page).y)
      let clip = CGRect(x: -4, y: leaf.range.lowerBound, width: Sheet.column + 8, height: body.height)
      book.layout.draw(in: ctx, scale: scale, clip: clip) { library.images[$0.src] }
      ctx.saveGState()
      ctx.setStrokeColor(Ink.rule.withAlphaComponent(0.7).cgColor)
      ctx.setLineWidth(0.65)
      for slot in book.layout.images where slot.frame.intersects(clip) {
        ctx.stroke(slot.frame)
      }
      ctx.restoreGState()
      ctx.restoreGState()
    }
    line(x, h - 42, Sheet.column)
    label(String(format: "%02d", page + 1), left ? x : end, h - 35, roman(17), Ink.black, align: left ? 0 : 1)
    let running = book.headings.last(where: { $0.page <= page })?.name ?? "精读笔记"
    let text = leaf.isIndex ? "术语表" : running
    label(text, left ? end : x, h - 32, sans(10.5, .medium), Ink.muted, tracking: 0.4, align: left ? 1 : 0)

    ctx.restoreGState()
  }

  func bind(_ page: Int, in ctx: CGContext) {
    let left = page.isMultiple(of: 2)
    let w = Sheet.width
    let h = Sheet.height
    ctx.saveGState()
    ctx.addPath(Self.contour(left: left))
    ctx.clip()
    let values: [CGFloat] = left ? [0.068, 0.045, 0.024, 0.008, 0.04, 0.10] : [0.01, 0, 0.012, 0.03, 0.045, 0.066]
    ctx.gradient(
      values.map { NSColor(hex: 0x382711, alpha: $0) }, [0, 0.22, 0.5, 0.82, 0.94, 1],
      from: .zero, to: CGPoint(x: w, y: 0))
    ctx.image(library.crease, in: CGRect(x: left ? w - 35 : -35, y: 0, width: 47, height: h))
    ctx.restoreGState()
  }

  func glossary(_ x: CGFloat) {
    label("GLOSSARY", x, 78, sans(12, .bold), Ink.red, tracking: 2)
    label("术语表", x, 109, song(33, bold: true))
    var y: CGFloat = 182
    for term in book.glossary {
      line(x, y, Sheet.column)
      label(term.term, x, y + 13, song(18, bold: true))
      label(term.en, x + Sheet.column, y + 15, roman(15, italic: true), Ink.muted, align: 1)
      let definition = Typeset(term.def, font: song(15.5), width: Sheet.column, spacing: 5)
      definition.draw(x, y + 48)
      y += definition.size.height + 71
    }
  }
}
