import Foundation
import MarkdownCore

struct NoteIndex {
  private let text: String
  private let spans: [Range<Int>]
  let references: [Range<Int>: Term]
  let captions: [String: String]

  init(_ document: MarkdownDocument, resources: JournalResources) {
    let source = document.source as NSString
    var text = ""
    var spans: [Range<Int>] = []
    var references: [Range<Int>: Term] = [:]
    var captions: [String: String] = [:]

    func plain(_ range: Range<Int>) {
      text += source.substring(with: NSRange(range))
      spans.append(contentsOf: range.map { $0..<($0 + 1) })
    }

    func inline(_ item: MDInline) {
      let range = item.range
      let display: String
      switch item.kind {
      case .atom(.ref(let label, _)):
        let resolved = resources.reference(label)
        references[range] = resolved?.term
        display = resolved?.title ?? label
      case .atom(.image(let image)):
        display = image.caption
        captions[image.src] = display
      default:
        display = source.substring(with: NSRange(range))
      }
      text += display
      spans.append(contentsOf: repeatElement(range, count: display.utf16.count))
    }

    var cursor = 0
    for block in document.blocks {
      if case .heading = block.kind, let title = block.inlineText?.offsets.first {
        plain(cursor..<block.range.lowerBound)
        cursor = title
      }
      var atoms = [Range<Int>: MDInline]()
      func collect(_ items: [MDInline]) {
        for item in items {
          if case .atom = item.kind { atoms[item.range] = item } else { collect(item.children) }
        }
      }
      collect(block.inlines)
      for hidden in MarkdownEditing.hidden(block.inlines, head: nil) {
        guard hidden.range.lowerBound >= cursor else { continue }
        plain(cursor..<hidden.range.lowerBound)
        if let atom = atoms[hidden.range] { inline(atom) }
        cursor = hidden.range.upperBound
      }
    }
    plain(cursor..<source.length)
    self.text = text
    self.spans = spans
    self.references = references
    self.captions = captions
  }

  func selection(_ source: Range<Int>) -> String {
    guard !source.isEmpty, let start = spans.firstIndex(where: { $0.upperBound > source.lowerBound }),
      let end = spans.lastIndex(where: { $0.lowerBound < source.upperBound }), start <= end
    else { return "" }
    return (text as NSString).substring(with: NSRange(start..<(end + 1)))
      .trimmingCharacters(in: .whitespacesAndNewlines)
  }

  func find(_ query: String) -> [Range<Int>] {
    guard !query.isEmpty else { return [] }
    let string = text as NSString
    var results: [Range<Int>] = []
    var start = 0
    while start < string.length {
      let found = string.range(
        of: query, options: [.caseInsensitive, .widthInsensitive],
        range: NSRange(start..<string.length))
      guard found.location != NSNotFound, found.length > 0 else { break }
      start = NSMaxRange(found)
      let range = spans[found.location].lowerBound..<spans[start - 1].upperBound
      if results.last != range { results.append(range) }
    }
    return results
  }
}
