import AppKit

final class FindBar: Canvas, NSSearchFieldDelegate {
  private let field = NSSearchField()
  private let backward = Action("chevron.up", tip: "上一个匹配项 (⇧⌘G)")
  private let forward = Action("chevron.down", tip: "下一个匹配项 (⌘G)")
  private let close = Action("xmark", tip: "结束查找 (Esc)")
  private let counter = NSTextField(labelWithString: "")
  private let reader: Reader
  private var matches = [Range<Int>]()
  private var position = 0

  init(reader: Reader) {
    self.reader = reader
    super.init(frame: .zero)
    field.placeholderString = "在笔记中查找"
    field.setAccessibilityLabel("在笔记中查找")
    field.delegate = self
    field.sendsSearchStringImmediately = true
    counter.alignment = .center
    counter.textColor = Ink.cream
    counter.font = NSFont.monospacedDigitSystemFont(ofSize: 11, weight: .medium)
    for item in [backward, forward, close] {
      item.iconSize = 11
      addSubview(item)
    }
    addSubview(field)
    addSubview(counter)
    backward.execute = { [weak self] in self?.advance(-1) }
    forward.execute = { [weak self] in self?.advance(1) }
    close.execute = { [weak self] in self?.dismiss() }
    isHidden = true
  }

  override func layout() {
    super.layout()
    let width = max(90, bounds.width - 143)
    field.frame = CGRect(x: 0, y: 3, width: width, height: 25)
    counter.frame = CGRect(x: width, y: 8, width: 65, height: 17)
    backward.frame = CGRect(x: width + 65, y: 2, width: 26, height: 27)
    forward.frame = backward.frame.offsetBy(dx: 26, dy: 0)
    close.frame = forward.frame.offsetBy(dx: 26, dy: 0)
  }

  func show() {
    if let text = reader.passage?.text, text.count < 70, !text.contains("\n") { field.stringValue = text }
    isHidden = false
    search()
    window?.makeFirstResponder(field)
    field.selectText(nil)
  }

  func dismiss() {
    isHidden = true
    window?.makeFirstResponder(reader)
  }

  func controlTextDidChange(_ notification: Notification) {
    guard (field.currentEditor() as? NSTextView)?.hasMarkedText() != true else { return }
    search()
  }

  func control(_ control: NSControl, textView: NSTextView, doCommandBy commandSelector: Selector) -> Bool {
    guard commandSelector == #selector(NSResponder.insertNewline(_:)) else { return false }
    advance(NSApp.currentEvent?.modifierFlags.contains(.shift) == true ? -1 : 1)
    return true
  }

  private func search() {
    matches = reader.book.index.find(field.stringValue)
    let start = reader.book.pageStarts[reader.spread.first]
    position = matches.firstIndex { $0.lowerBound >= start } ?? 0
    forward.isEnabled = !matches.isEmpty
    backward.isEnabled = !matches.isEmpty
    if matches.isEmpty {
      counter.stringValue = field.stringValue.isEmpty ? "" : "无匹配"
      reader.clearSelection()
    } else {
      reveal()
    }
  }

  func advance(_ step: Int) {
    guard !isHidden else {
      show()
      return
    }
    guard !matches.isEmpty else { return }
    position = (position + matches.count + step) % matches.count
    reveal()
  }

  private func reveal() {
    counter.stringValue = "\(position + 1) / \(matches.count)"
    reader.reveal(matches[position])
  }
}
