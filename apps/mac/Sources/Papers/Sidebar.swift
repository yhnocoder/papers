import AppKit

final class Writer: NSTextView {
  var submit: () -> Void = {}
  var placeholder = "就这篇笔记提问…" { didSet { needsDisplay = true } }

  override func keyDown(with event: NSEvent) {
    if (event.keyCode == 36 || event.keyCode == 76) && !event.modifierFlags.contains(.shift) && !hasMarkedText() {
      submit()
    } else {
      super.keyDown(with: event)
    }
  }

  override func draw(_ dirtyRect: NSRect) {
    super.draw(dirtyRect)
    if string.isEmpty { label(placeholder, 5, 3, sans(14), Ink.light) }
  }
}

final class Sidebar: Canvas, NSTextViewDelegate {
  let close = Action("xmark", tip: "收起对话 (Esc)", dark: true)
  let reset = Action("square.and.pencil", tip: "新建对话", dark: true)
  private let submit = Action("arrow.up", tip: "发送 (↩)")
  private let clear = Action("xmark.circle", tip: "移除引用", dark: true)
  private let locate = Action("arrow.up.left", tip: "查看选中的段落", dark: true)
  private let writer = Writer(frame: .zero)
  private let input = NSScrollView()
  private let log = NSScrollView()
  private let messages = Canvas(frame: .zero)
  private let progress = NSProgressIndicator()
  private var rows = [Dialogue]()
  private var prompts = [Action]()
  private var renderTask: Task<Void, Never>?
  private var inputBox = CGRect.zero
  private var quoteBox = CGRect.zero
  private var quoteText: Quotation?
  private var lastWidth: CGFloat = 0
  private var promptY: CGFloat = 0
  private let resources: JournalResources
  private(set) var discussion: Discussion
  var locateSource: (Range<Int>) -> Void = { _ in }
  var removeQuote: () -> Void = {}
  var onSent: () -> Void = {}

  init(discussion: Discussion, resources: JournalResources) {
    self.discussion = discussion
    self.resources = resources
    super.init(frame: .zero)
    appearance = NSAppearance(named: .aqua)
    layer?.backgroundColor = NSColor(hex: 0xfaf8f2).cgColor
    layer?.shadowRadius = 12
    layer?.shadowOpacity = 0.13
    layer?.shadowOffset = CGSize(width: -3, height: 0)
    for view in [close, reset, submit, clear, locate] { addSubview(view) }
    clear.iconSize = 13
    locate.iconSize = 12
    close.iconSize = 13
    reset.iconSize = 15
    submit.corner = 15
    submit.iconSize = 15
    submit.execute = { [weak self] in self?.sendOrStop() }
    clear.execute = { [weak self] in
      self?.setQuote(nil)
      self?.removeQuote()
    }
    locate.execute = { [weak self] in
      if let self, let quote = self.discussion.quote { self.locateSource(quote.range) }
    }
    reset.execute = { [weak self] in self?.confirmReset() }

    progress.style = .spinning
    progress.controlSize = .small
    progress.isDisplayedWhenStopped = false
    addSubview(progress)
    log.hasVerticalScroller = true
    log.autohidesScrollers = true
    log.drawsBackground = false
    log.documentView = messages
    addSubview(log)
    input.drawsBackground = false
    input.hasVerticalScroller = true
    input.autohidesScrollers = true
    input.documentView = writer
    writer.delegate = self
    writer.drawsBackground = false
    writer.font = sans(14)
    writer.textColor = Ink.black
    writer.insertionPointColor = Ink.red
    writer.isRichText = false
    writer.allowsUndo = true
    writer.isAutomaticQuoteSubstitutionEnabled = false
    writer.isAutomaticDashSubstitutionEnabled = false
    writer.isAutomaticTextReplacementEnabled = false
    writer.isVerticallyResizable = true
    writer.isHorizontallyResizable = false
    writer.textContainerInset = CGSize(width: 0, height: 3)
    writer.textContainer?.widthTracksTextView = true
    writer.textContainer?.containerSize = CGSize(width: 300, height: CGFloat.greatestFiniteMagnitude)
    writer.autoresizingMask = [.width]
    writer.submit = { [weak self] in
      guard let self, !self.discussion.busy else { return }
      self.sendOrStop()
    }
    writer.setAccessibilityLabel("向 Codex 提问")
    addSubview(input)
    for _ in 0..<3 {
      let item = Action("arrow.up.left", tip: "填入问题", dark: true)
      item.iconSize = 12
      item.foreground = Ink.black
      item.execute = { [weak self, weak item] in
        guard let self, let text = item?.title else { return }
        self.writer.string = text
        self.textDidChange(Notification(name: NSText.didChangeNotification))
        self.focus()
        self.writer.setSelectedRange(NSRange(location: (text as NSString).length, length: 0))
      }
      addSubview(item)
      prompts.append(item)
    }
    bind(discussion)
  }

  func bind(_ next: Discussion) {
    discussion.changed = {}
    renderTask?.cancel()
    renderTask = nil
    for row in rows { row.removeFromSuperview() }
    rows = []
    discussion = next
    writer.string = next.draft
    discussion.changed = { [weak self] in self?.schedule() }
    updateSuggestions()
    needsLayout = true
    needsDisplay = true
    lastWidth = 0
  }

  private func updateSuggestions() {
    let questions =
      discussion.quote == nil
      ? ["这篇论文最重要的发现是什么？", "哪组对照实验最有说服力？", "有哪些结论还不能下？"]
      : ["用一个具体的例子解释这段话", "文中的哪些实验支持这个说法？", "这里有哪些隐含假设？"]
    for (button, question) in zip(prompts, questions) {
      button.title = question
      button.setAccessibilityLabel(question)
      button.needsDisplay = true
    }
    writer.placeholder = discussion.quote == nil ? "就这篇笔记提问…" : "就选中的内容提问…"
  }

  private func confirmReset() {
    guard let window, !discussion.exchanges.isEmpty else { return }
    let alert = NSAlert()
    alert.messageText = "开始新对话？"
    alert.informativeText = "这篇笔记当前的对话将被清除。"
    alert.addButton(withTitle: "新对话")
    alert.addButton(withTitle: "取消")
    alert.beginSheetModal(for: window) { [weak self] result in
      if result == .alertFirstButtonReturn {
        self?.discussion.reset()
        self?.focus()
      }
    }
  }

  func focus() { window?.makeFirstResponder(writer) }

  func setQuote(_ quote: Passage?) {
    discussion.quote = quote
    updateSuggestions()
    needsLayout = true
    needsDisplay = true
  }

  private func sendOrStop() {
    if discussion.busy {
      discussion.client.stop()
      return
    }
    guard !writer.string.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
    discussion.draft = writer.string
    writer.string = ""
    discussion.send()
    onSent()
    updateSuggestions()
    redraw(scrollToEnd: true)
    focus()
  }

  func textDidChange(_ notification: Notification) {
    discussion.draft = writer.string
    needsDisplay = true
    updateSendButton()
  }

  private func updateSendButton() {
    let active = discussion.busy
    submit.icon = active ? "stop.fill" : "arrow.up"
    submit.isEnabled = active || !writer.string.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    submit.background = active ? Ink.black : (submit.isEnabled ? Ink.red : NSColor(hex: 0xc4bdb1))
    submit.toolTip = active ? "停止生成" : "发送 (↩)"
    submit.setAccessibilityLabel(submit.toolTip)
  }

  private func schedule() {
    if discussion.busy, renderTask != nil { return }
    renderTask?.cancel()
    renderTask = Task { [weak self] in
      try? await Task.sleep(for: .milliseconds(55))
      guard let self, !Task.isCancelled else { return }
      self.renderTask = nil
      self.redraw()
    }
  }

  private func redraw(scrollToEnd: Bool = false) {
    guard bounds.width > 1 else { return }
    let scroll = scrollToEnd || messages.frame.height < log.contentView.bounds.maxY + 50
    needsLayout = true
    layoutSubtreeIfNeeded()
    render(scroll: scroll)
    needsDisplay = true
  }

  private func render(scroll: Bool) {
    let width = log.contentSize.width
    guard width > 80 else { return }
    let empty = discussion.exchanges.isEmpty
    for item in prompts { item.isHidden = !empty }
    log.isHidden = empty
    reset.isEnabled = !empty
    if discussion.busy { progress.startAnimation(nil) } else { progress.stopAnimation(nil) }
    updateSendButton()
    while rows.count > discussion.exchanges.count { rows.removeLast().removeFromSuperview() }
    var y: CGFloat = 16
    for (i, turn) in discussion.exchanges.enumerated() {
      if rows.count == i {
        let row = Dialogue()
        row.returnTo = { [weak self] range in self?.locateSource(range) }
        messages.addSubview(row)
        rows.append(row)
      }
      let row = rows[i]
      let h = row.render(turn, width: width - 48, resources: resources)
      row.frame = CGRect(x: 24, y: y, width: width - 48, height: h)
      y += h
    }
    messages.frame.size = CGSize(width: width, height: max(log.contentSize.height, y))
    if scroll {
      log.contentView.scroll(to: CGPoint(x: 0, y: max(0, messages.frame.height - log.contentSize.height)))
      log.reflectScrolledClipView(log.contentView)
    }
  }

  override func layout() {
    super.layout()
    guard bounds.width > 140, bounds.height > 250 else { return }
    let w = bounds.width
    close.frame = CGRect(x: w - 46, y: 12, width: 31, height: 31)
    reset.frame = close.frame.offsetBy(dx: -37, dy: 0)
    progress.frame = CGRect(x: 109, y: 20, width: 15, height: 15)
    inputBox = CGRect(x: 18, y: bounds.height - 145, width: w - 36, height: 124)
    submit.frame = CGRect(x: inputBox.maxX - 41, y: inputBox.maxY - 41, width: 30, height: 30)
    input.frame = CGRect(x: inputBox.minX + 9, y: inputBox.minY + 10, width: inputBox.width - 18, height: 68)
    if writer.minSize != input.contentSize || lastWidth != w {
      writer.minSize = input.contentSize
      writer.frame.size.width = input.contentSize.width
      writer.textContainer?.containerSize.width = input.contentSize.width
      writer.sizeToFit()
      writer.frame.size.width = input.contentSize.width
    }
    if let quote = discussion.quote {
      if quoteText?.text != quote.text || quoteText?.width != w - 70 {
        quoteText = Quotation(quote.text, width: w - 70, resources: resources)
      }
    } else {
      quoteText = nil
    }
    let qh = (quoteText?.height ?? 0) + 53
    quoteBox = CGRect(x: 19, y: inputBox.minY - 11 - qh, width: w - 38, height: qh)
    clear.isHidden = quoteText == nil
    locate.isHidden = clear.isHidden
    clear.frame = CGRect(x: quoteBox.maxX - 34, y: quoteBox.minY + 5, width: 26, height: 25)
    locate.frame = clear.frame.offsetBy(dx: -28, dy: 0)
    let bottom = (quoteText == nil ? inputBox.minY : quoteBox.minY) - 9
    log.frame = CGRect(x: 0, y: 57, width: w, height: max(40, bottom - 57))
    promptY = max(75, 57 + (log.frame.height - 245) * 0.42)
    for (index, item) in prompts.enumerated() {
      item.frame = CGRect(x: 18, y: promptY + 126 + 38 * CGFloat(index), width: w - 36, height: 35)
    }
    if lastWidth != w {
      lastWidth = w
      render(scroll: true)
    }
  }

  override func draw(_ dirtyRect: NSRect) {
    let w = bounds.width
    line(0, 55, w, Ink.rule.withAlphaComponent(0.65))
    symbol("text.bubble", size: 17, tint: Ink.red, at: CGPoint(x: 30, y: 28))
    label("Codex", 48, 17, sans(17, .semibold))
    if discussion.exchanges.isEmpty {
      symbol("text.quote", size: 28, weight: .light, tint: Ink.red, at: CGPoint(x: w / 2, y: promptY + 17))
      label(
        discussion.quote == nil ? "一起读这篇论文" : "讨论选中的内容", w / 2, promptY + 49,
        song(22, bold: true), Ink.black, align: 0.5)
      label("arXiv  \(discussion.article.id)", w / 2, promptY + 86, mono(11.5), Ink.muted, align: 0.5)
    }
    if let quoteText, let quote = discussion.quote {
      NSColor(hex: 0xefeadd).setFill()
      NSBezierPath(roundedRect: quoteBox, xRadius: 11, yRadius: 11).fill()
      label("引自第 \(quote.page + 1) 页", quoteBox.minX + 15, quoteBox.minY + 10, sans(12, .medium), Ink.red)
      quoteText.draw(quoteBox.minX + 15, quoteBox.minY + 35, scale: window?.backingScaleFactor ?? 2)
    }
    let rim = NSBezierPath(roundedRect: inputBox, xRadius: 16, yRadius: 16)
    NSColor.white.setFill()
    rim.fill()
    Ink.rule.setStroke()
    rim.lineWidth = 0.85
    rim.stroke()
    label("⇧ ↩ 换行", inputBox.minX + 16, inputBox.maxY - 33, sans(11), Ink.light)
  }
}
