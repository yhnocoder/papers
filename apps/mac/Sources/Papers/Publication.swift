import AppKit
import MarkdownCore
import MarkdownUI

enum Sheet {
  static let width: CGFloat = 626
  static let height: CGFloat = 800
  static let outside: CGFloat = 44
  static let inside: CGFloat = 58
  static let column = width - outside - inside
  static let top: CGFloat = 65
  static let bottom = height - 58
  static let size = CGSize(width: width, height: height)
  static let rect = CGRect(origin: .zero, size: size)
}

struct Opening {
  let title: Typeset
  let english: Typeset
  let authors: Typeset
  let englishY: CGFloat
  let authorsY: CGFloat
  let bottom: CGFloat

  init(_ article: Article) {
    title = Typeset(article.title, font: song(33, bold: true), width: Sheet.column, spacing: 3, balance: true)
    english = Typeset(
      article.english, font: roman(17.5, italic: true), color: Ink.muted,
      width: Sheet.column, spacing: 1.6, balance: true)
    authors = Typeset(
      article.authors, font: sans(11.8, .medium), color: Ink.muted,
      width: Sheet.column, spacing: 2, balance: true)
    englishY = Sheet.top + 35 + title.size.height + 11
    authorsY = englishY + english.size.height + 12
    bottom = authorsY + authors.size.height + 31
  }

  func draw(_ article: Article, at x: CGFloat) {
    let y = Sheet.top
    line(x, y + 2, 4, Ink.red, 16)
    label("FEATURED", x + 12, y + 3, sans(11.5, .bold), Ink.red, tracking: 1.75)
    label(article.topics.joined(separator: "   /   "), x + Sheet.column, y + 1, sans(12, .medium), Ink.muted, align: 1)
    title.draw(x, y + 35)
    english.draw(x, englishY)
    authors.draw(x, authorsY)
    line(x, bottom - 17, Sheet.column)
  }
}

struct Leaf {
  let top: CGFloat
  let range: Range<CGFloat>
  var isIndex: Bool { range.isEmpty }
}

struct Publication {
  let article: Article
  let opening: Opening
  let layout: BlockLayout
  let index: NoteIndex
  let pageStarts: [Int]
  let pages: [Leaf]
  let headings: [(name: String, page: Int)]
  let glossary: [Term]

  init(_ article: Article, resources: JournalResources, size: CGFloat) {
    self.article = article
    let opening = Opening(article)
    self.opening = opening
    let body = NoteText.prepare(article.body)
    let document = MarkdownDocument(body)
    let layout = BlockLayout(
      document, width: Sheet.column, theme: .journal(size: size),
      layout: nil, resources: resources)
    self.layout = layout
    let index = NoteIndex(document, resources: resources)
    self.index = index
    let pages = Pagination.make(layout, first: opening.bottom)
    self.pages = pages
    pageStarts = pages.map { leaf in
      guard !leaf.isIndex, let i = layout.blockFrames.firstIndex(where: { $0.maxY > leaf.range.lowerBound + 0.01 })
      else { return body.utf16.count }
      if layout.blockFrames[i].minY >= leaf.range.lowerBound - 0.01 { return document.blocks[i].range.lowerBound }
      return layout.caret(at: CGPoint(x: 0, y: leaf.range.lowerBound + 2)).offset
    }
    headings = zip(document.blocks, layout.blockFrames).compactMap { block, rect in
      guard case .heading = block.kind else { return nil }
      let text = (body as NSString).substring(with: NSRange(block.range))
      let page = pages.firstIndex { $0.range.contains(rect.midY) } ?? 0
      return (String(text.drop(while: { $0 == "#" || $0 == " " })), page)
    }
    var seen = Set<String>()
    glossary = index.references.sorted { $0.key.lowerBound < $1.key.lowerBound }
      .compactMap { seen.insert($0.value.term).inserted ? $0.value : nil }
  }

  func selection(_ range: Range<Int>) -> String { index.selection(range) }

  func contents(of page: Int) -> String {
    if pages[page].isIndex {
      return glossary.map { "\($0.term)  \($0.en)\n\($0.def)" }.joined(separator: "\n\n")
    }
    let end = page + 1 < pages.count ? pageStarts[page + 1] : layout.document.source.utf16.count
    return selection(pageStarts[page]..<end)
  }

  func point(_ local: CGPoint, on page: Int) -> CGPoint {
    let body = origin(page)
    return CGPoint(x: local.x - body.x, y: local.y - body.y)
  }

  func origin(_ page: Int) -> CGPoint {
    CGPoint(
      x: page.isMultiple(of: 2) ? Sheet.outside : Sheet.inside,
      y: pages[page].top - pages[page].range.lowerBound)
  }

  func bodyRect(_ page: Int) -> CGRect {
    let leaf = pages[page]
    return CGRect(
      x: origin(page).x, y: leaf.top, width: Sheet.column, height: leaf.range.upperBound - leaf.range.lowerBound)
  }

  func page(containing offset: Int) -> Int? {
    pageStarts.lastIndex { $0 <= offset }
  }

  func reference(at p: CGPoint) -> Term? {
    guard let range = layout.atom(at: p) else { return nil }
    return index.references[range]
  }
}

enum Pagination {
  private struct Break {
    let bottom: CGFloat
    let next: CGFloat
    let penalty: CGFloat
  }

  static func make(_ layout: BlockLayout, first: CGFloat) -> [Leaf] {
    let frames = layout.blockFrames
    var breaks = [Break(bottom: 0, next: 0, penalty: 0)]
    for (index, block) in layout.document.blocks.enumerated() {
      let frame = frames[index]
      if case .heading = block.kind { continue }
      let lines = layout.selectionRects(block.range).filter { $0.height > 0 }
      if lines.count >= 4 {
        for i in 2...(lines.count - 2) {
          let cut = (lines[i - 1].maxY + lines[i].minY) / 2
          guard lines[i - 1].maxY <= lines[i].minY + 0.1, cut > frame.minY, cut < frame.maxY else { continue }
          breaks.append(Break(bottom: cut, next: cut, penalty: 1700))
        }
      }
      let after = index + 1 < frames.count ? frames[index + 1].minY : layout.height
      breaks.append(Break(bottom: frame.maxY, next: after, penalty: 0))
    }
    let end = breaks.count - 1
    var cost = [CGFloat](repeating: .infinity, count: breaks.count)
    var step = [Int](repeating: end, count: breaks.count)
    cost[end] = 0
    for i in (0..<end).reversed() {
      let capacity = Sheet.bottom - (i == 0 ? first : Sheet.top)
      for j in (i + 1)...end {
        let gap = capacity - (breaks[j].bottom - breaks[i].next)
        if gap < -0.01 { break }
        let score = cost[j] + breaks[j].penalty + gap * gap * (j == end ? 0.08 : 1) + 6400
        if score < cost[i] {
          cost[i] = score
          step[i] = j
        }
      }
    }
    var result: [Leaf] = []
    var i = 0
    while i < end {
      let j = step[i]
      result.append(Leaf(top: i == 0 ? first : Sheet.top, range: breaks[i].next..<breaks[j].bottom))
      i = j
    }
    if !result.count.isMultiple(of: 2) {
      result.append(Leaf(top: Sheet.top, range: layout.height..<layout.height))
    }
    return result
  }
}
