import AppKit
import MarkdownCore
import MarkdownUI

@MainActor
final class Discussion {
  struct Exchange {
    var prompt: Question
    let source: Range<Int>?
    var answer = ""
    var note = ""
    var error = false
  }

  let article: Article
  let client: Codex
  var changed: () -> Void = {}
  var exchanges: [Exchange] = []
  var quote: Passage?
  var draft = ""
  var busy = false

  init(article: Article) {
    self.article = article
    client = Codex(article: article)
    client.onEvent = { [weak self] event in self?.accept(event) }
  }

  func send() {
    let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !busy, !text.isEmpty else { return }
    let question = Question(quote: quote?.text ?? "", page: quote?.page ?? 0, text: text)
    exchanges.append(Exchange(prompt: question, source: quote?.range))
    busy = true
    draft = ""
    quote = nil
    changed()
    client.ask(question)
  }

  func repaginate(_ publication: Publication) {
    if let quote, let page = publication.page(containing: quote.range.lowerBound) {
      self.quote = Passage(range: quote.range, text: quote.text, page: page)
    }
    for i in exchanges.indices {
      guard let offset = exchanges[i].source?.lowerBound,
        let page = publication.page(containing: offset)
      else { continue }
      exchanges[i].prompt.page = page
    }
    changed()
  }

  func reset() {
    client.close()
    exchanges.removeAll()
    busy = false
    changed()
  }

  private func accept(_ event: Codex.Event) {
    guard !exchanges.isEmpty, busy else { return }
    let i = exchanges.count - 1
    switch event {
    case .status(let text):
      exchanges[i].note = text
    case .text(let text):
      exchanges[i].note = ""
      exchanges[i].answer = text
    case .complete(let text):
      exchanges[i].note = ""
      exchanges[i].answer = text
      busy = false
    case .failed(let reason):
      exchanges[i].note = reason
      exchanges[i].error = true
      busy = false
    case .stopped:
      exchanges[i].note = "已停止生成"
      busy = false
    }
    changed()
  }
}

struct Quotation {
  let text: String
  let width: CGFloat
  let layout: BlockLayout
  var height: CGFloat { layout.height }

  init(_ content: String, width: CGFloat, resources: JournalResources) {
    self.width = width
    text = content
    let source = content.split(whereSeparator: \.isNewline).joined(separator: " ")
    var theme = MarkdownTheme.answer
    theme.metrics.bodySize = 13
    theme.metrics.lineHeight = 1.54
    theme.colors.ink = MDColor(hex: "#695e4f")
    let cap = source.index(source.startIndex, offsetBy: 98, limitedBy: source.endIndex) ?? source.endIndex
    let math = source.matches(of: /\$\$.*?\$\$|\$[^$]+\$/)
    let cut = math.first { $0.range.contains(cap) }?.range.upperBound ?? cap
    let snippet = String(source[..<cut]) + (cut == source.endIndex ? "" : "…")
    layout = BlockLayout(MarkdownDocument(snippet), width: width, theme: theme, layout: nil, resources: resources)
  }

  func draw(_ x: CGFloat, _ y: CGFloat, scale: CGFloat) {
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.saveGState()
    ctx.translateBy(x: x, y: y)
    let bounds = CGRect(origin: .zero, size: layout.size)
    ctx.clip(to: bounds.insetBy(dx: -2, dy: -1))
    layout.draw(in: ctx, scale: scale, clip: bounds) { _ in nil }
    ctx.restoreGState()
  }
}

final class Reply: Canvas {
  var content: BlockLayout?
  private var selection = 0..<0
  private var anchor = 0
  override var acceptsFirstResponder: Bool { true }

  func compose(text: String, width: CGFloat, resources: JournalResources) -> CGFloat {
    if content?.document.source != text || content?.width != width {
      content = BlockLayout(
        MarkdownDocument(text), width: width, theme: .answer,
        layout: nil, resources: resources)
      selection = 0..<0
      setAccessibilityElement(true)
      setAccessibilityRole(.staticText)
      setAccessibilityValue(text)
      needsDisplay = true
    }
    return content?.height ?? 0
  }

  override func draw(_ dirtyRect: NSRect) {
    guard let content else { return }
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.setFillColor(Ink.selection.cgColor)
    for r in content.selectionRects(selection) { ctx.fill(r) }
    content.draw(in: ctx, scale: window?.backingScaleFactor ?? 2, clip: dirtyRect) { _ in nil }
  }

  override func resetCursorRects() { addCursorRect(bounds, cursor: .iBeam) }

  override func mouseDown(with event: NSEvent) {
    window?.makeFirstResponder(self)
    guard let content else { return }
    let p = convert(event.locationInWindow, from: nil)
    anchor = content.caret(at: p).offset
    selection = 0..<0
    if event.clickCount >= 2, let block = content.document.blocks.first(where: { $0.range.contains(anchor) }) {
      selection = content.atom(at: p) ?? block.range
    }
    needsDisplay = true
  }

  override func mouseDragged(with event: NSEvent) {
    let head = content?.caret(at: convert(event.locationInWindow, from: nil)).offset ?? anchor
    selection = min(head, anchor)..<max(head, anchor)
    needsDisplay = true
  }

  override func selectAll(_ sender: Any?) {
    selection = 0..<(content?.document.source.utf16.count ?? 0)
    needsDisplay = true
  }

  @objc func copy(_ sender: Any?) {
    guard !selection.isEmpty, let content else { return }
    let text = (content.document.source as NSString).substring(with: NSRange(selection))
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
  }
}

final class Dialogue: Canvas {
  private let reply = Reply(frame: .zero)
  private let copyAnswer = Action("doc.on.doc", tip: "复制回答", dark: true)
  private let sourceButton = Action("arrow.up.left", tip: "回到引用位置", dark: true)
  private var question: Typeset?
  private var passage: Quotation?
  private var note: Typeset?
  private var quoteNumber = ""
  private var answer = ""
  private var bubble = CGRect.zero
  private var labelY: CGFloat = 0
  private var statusY: CGFloat = 0
  private var source: Range<Int>?
  var returnTo: (Range<Int>) -> Void = { _ in }

  init() {
    super.init(frame: .zero)
    addSubview(reply)
    addSubview(copyAnswer)
    addSubview(sourceButton)
    copyAnswer.iconSize = 12
    copyAnswer.execute = { [weak self] in
      guard let self else { return }
      NSPasteboard.general.clearContents()
      NSPasteboard.general.setString(answer, forType: .string)
      copyAnswer.icon = "checkmark"
      Task { [weak self] in
        try? await Task.sleep(for: .seconds(1.4))
        self?.copyAnswer.icon = "doc.on.doc"
      }
    }
    sourceButton.iconSize = 11
    sourceButton.execute = { [weak self] in
      if let self, let source { returnTo(source) }
    }
  }

  func render(_ exchange: Discussion.Exchange, width: CGFloat, resources: JournalResources) -> CGFloat {
    let prompt = exchange.prompt
    let hasQuote = !prompt.quote.isEmpty
    let inner = width - 54
    let natural = Typeset(prompt.text, font: sans(14))
    let w = hasQuote ? inner : min(inner, max(44, natural.size.width + 2))
    question = Typeset(prompt.text, font: sans(14), width: w, spacing: 4.5)
    source = exchange.source
    quoteNumber = "第 \(prompt.page + 1) 页"
    if !hasQuote {
      passage = nil
    } else if passage?.text != prompt.quote || passage?.width != inner - 8 {
      passage = Quotation(prompt.quote, width: inner - 8, resources: resources)
    }
    let quotedHeight = (passage?.height ?? 0) + (hasQuote ? 34 : 0)
    let h = (question?.size.height ?? 0) + 24 + quotedHeight
    bubble = CGRect(x: width - w - 28, y: 0, width: w + 28, height: h)
    sourceButton.frame = CGRect(x: bubble.maxX - 34, y: 6, width: 25, height: 23)
    sourceButton.isHidden = !hasQuote
    labelY = h + 20
    copyAnswer.frame = CGRect(x: width - 25, y: labelY - 4, width: 27, height: 24)
    answer = exchange.answer
    copyAnswer.isHidden = answer.isEmpty
    reply.isHidden = answer.isEmpty
    let replyHeight = answer.isEmpty ? 0 : reply.compose(text: answer, width: width, resources: resources)
    reply.frame = CGRect(x: 0, y: labelY + 26, width: width, height: replyHeight)
    statusY = reply.frame.maxY + (answer.isEmpty ? 0 : 6)
    note =
      exchange.note.isEmpty
      ? nil
      : Typeset(
        exchange.note, font: sans(13), color: exchange.error ? Ink.red : Ink.muted,
        width: width, spacing: 4)
    needsDisplay = true
    return statusY + (note?.size.height ?? 0) + 29
  }

  override func draw(_ dirtyRect: NSRect) {
    NSColor(hex: 0xede8dc).setFill()
    NSBezierPath(roundedRect: bubble, xRadius: 13, yRadius: 13).fill()
    if let passage {
      label(quoteNumber, bubble.minX + 14, 10, sans(11, .semibold), Ink.red)
      line(bubble.minX + 14, 31, 2, Ink.rule, passage.height)
      passage.draw(bubble.minX + 22, 30, scale: window?.backingScaleFactor ?? 2)
    }
    if let question { question.draw(bubble.minX + 14, bubble.maxY - 12 - question.size.height) }
    symbol("text.bubble", size: 13, tint: Ink.red, at: CGPoint(x: 9, y: labelY + 8))
    label("Codex", 23, labelY, sans(13, .semibold), Ink.black)
    note?.draw(0, statusY)
  }
}

extension String {
  func excerpt(_ count: Int) -> String {
    let compact = split(whereSeparator: \.isNewline).joined(separator: " ")
    return compact.count > count ? String(compact.prefix(count)) + "…" : compact
  }
}
