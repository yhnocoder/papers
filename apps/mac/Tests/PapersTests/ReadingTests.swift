import Foundation
import MarkdownUI
import Testing

@testable import Papers

private func sample() throws -> (Edition, JournalResources) {
  let sources = URL(filePath: #filePath).deletingLastPathComponent()
  let root = sources.appending(path: "../../../..").standardizedFileURL
  let url = root.appending(path: "packages/press/test/fixtures/edition-2026-12-10.json")
  let edition = try JSONDecoder().decode(Edition.self, from: Data(contentsOf: url))
  var sizes: [String: CGSize] = [:]
  for note in edition.papers.compactMap({ $0.featured?.note }) {
    for (key, figure) in note.figures {
      sizes[key] = CGSize(width: figure.width, height: figure.height)
    }
  }
  return (edition, JournalResources(terms: edition.terms, dimensions: sizes, engine: try MarkdownAssets.engines()))
}

@Test func formulaSelectionPreservesTheSourceForCodex() throws {
  let (edition, resources) = try sample()
  let article = try #require(edition.articles.first { $0.id == "2612.16829v1" })
  let book = Publication(article, resources: resources, size: 17)
  let formula = #"$R = \alpha\,c + \beta\,c\,Q$"#
  let source = book.layout.document.source as NSString
  let range = try #require(Range(source.range(of: formula)))
  let frame = try #require(book.layout.rects(forAtom: range))
  let selected = try #require(book.layout.atom(at: CGPoint(x: frame.midX, y: frame.midY)))
  #expect(book.selection(selected) == formula)
  #expect(book.index.find(#"\alpha"#).contains(range))
}

@Test func aTermWithAnAliasOpensItsDefinition() throws {
  let (edition, resources) = try sample()
  let article = try #require(edition.articles.first { $0.id == "2612.17319v1" })
  let book = Publication(article, resources: resources, size: 17)
  let source = book.layout.document.source as NSString
  let range = try #require(Range(source.range(of: "[[pvi|逐点 V-信息（pvi）]]")))
  let rect = try #require(book.layout.rects(forAtom: range))
  let hit = try #require(book.reference(at: CGPoint(x: rect.midX, y: rect.midY)))
  #expect(hit.def == edition.terms["pvi"]?.def)
  #expect(book.selection(range) == "逐点 V-信息（pvi）")
  #expect(book.index.find("逐点 V-信息").contains(range))
}

@Test func pagesNeverClipOrRepeatLinesAndFigures() throws {
  let (edition, resources) = try sample()
  for article in edition.articles {
    for size in 15...21 {
      let book = Publication(article, resources: resources, size: CGFloat(size))
      let layout = book.layout
      let all = 0..<layout.document.source.utf16.count
      let lines = layout.selectionRects(all)
      let text = book.pages.indices.filter { !book.pages[$0].isIndex }.map { book.contents(of: $0) }.joined()
      #expect(text.filter { !$0.isWhitespace } == book.selection(all).filter { !$0.isWhitespace })
      let figures = layout.images
      #expect(Set(figures.map(\.src)) == Set(article.figures))
      #expect(figures.allSatisfy { !$0.broken })
      let pages = book.pages.filter { !$0.isIndex }
      #expect(pages.allSatisfy { $0.top + $0.range.upperBound - $0.range.lowerBound <= Sheet.bottom + 0.01 })
      for row in lines + figures.map(\.frame) {
        let positions = pages.filter {
          $0.range.lowerBound <= row.minY + 0.01 && $0.range.upperBound >= row.maxY - 0.01
        }
        try #require(positions.count == 1, "\(article.id) / \(size) pt / \(row)")
      }
    }
  }
}
