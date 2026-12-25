import AppKit

final class Workspace: Canvas {
  let library: Library
  let reader: Reader
  let desk: Desk
  let findBar: FindBar
  let sidebar: Sidebar
  let conversations: [Discussion]
  let directory = Action("list.bullet", "目录", tip: "本期目录 (⌘O)")
  let ask = Action("text.bubble", "Codex", tip: "打开对话或引用选区 (⌘J)")
  let format = Action("textformat.size", tip: "字号与版式")
  let previous = Action("chevron.left", tip: "上一页 (←)")
  let next = Action("chevron.right", tip: "下一页 (→)")
  let counter = Action("", tip: "跳转到指定页")
  let selection = SelectionBar()
  let loupe = Loupe()
  let definition = NSPopover()
  private var articleIndex = 0
  private var typeSize: CGFloat = 17
  private var mode = 0
  private var bookmarks = [Int: Int]()
  private var readerWidth: CGFloat = 0
  private var publication: Publication { reader.book }

  init(library: Library) {
    self.library = library
    let book = Publication(library.articles[0], resources: library.resources, size: 17)
    let metal = MTLCreateSystemDefaultDevice().flatMap { device -> MetalPage? in
      do { return try MetalPage(device: device) } catch {
        NSLog("Metal: %@", error.localizedDescription)
        return nil
      }
    }
    reader = Reader(press: Press(library: library, book: book), metal: metal)
    findBar = FindBar(reader: reader)
    desk = Desk(grain: library.oil, metal: metal)
    conversations = library.articles.map(Discussion.init)
    sidebar = Sidebar(discussion: conversations[0], resources: library.resources)
    super.init(frame: .zero)
    appearance = NSAppearance(named: .darkAqua)
    for view in [desk, reader, directory, ask, format, previous, next, counter, sidebar, findBar, selection, loupe] {
      addSubview(view)
    }
    sidebar.isHidden = true
    ask.background = NSColor.white.withAlphaComponent(0.11)
    ask.corner = 15
    counter.font = NSFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .medium)
    counter.foreground = Ink.cream.withAlphaComponent(0.95)
    previous.iconSize = 13
    next.iconSize = 13
    directory.execute = { [weak self] in self?.openDirectory() }
    format.execute = { [weak self] in self?.showFormat() }
    ask.execute = { [weak self] in self?.toggleChat() }
    previous.execute = { [weak self] in self?.reader.turn(-1) }
    next.execute = { [weak self] in self?.reader.turn(1) }
    counter.execute = { [weak self] in self?.jumpMenu() }
    selection.ask.execute = { [weak self] in self?.openChat() }
    selection.copyText.execute = { [weak self] in
      self?.reader.copy(nil)
      self?.selection.isHidden = true
    }
    reader.onAsk = { [weak self] in self?.openChat() }
    reader.onSelection = { [weak self] quote, rect in self?.selected(quote, rect) }
    reader.onTerm = { [weak self] term, rect in self?.showTerm(term, rect) }
    reader.onPicture = { [weak self] picture, caption in self?.loupe.show(picture, caption: caption) }
    reader.onChange = { [weak self] in self?.syncNavigation() }
    reader.onBoundary = { [weak self] direction in self?.otherArticle(direction) }
    sidebar.close.execute = { [weak self] in self?.closeChat() }
    sidebar.removeQuote = { [weak self] in self?.reader.clearSelection() }
    sidebar.onSent = { [weak self] in self?.reader.retainHighlight() }
    sidebar.locateSource = { [weak self] source in self?.reader.reveal(source) }
    loupe.dismiss = { [weak self] in
      guard let self else { return }
      loupe.isHidden = true
      loupe.picture = nil
      window?.makeFirstResponder(reader)
    }
    definition.behavior = .transient
    definition.appearance = NSAppearance(named: .aqua)
  }

  override func layout() {
    super.layout()
    let side: CGFloat = sidebar.isHidden ? 0 : min(451, max(352, floor(bounds.width * 0.33)))
    let w = bounds.width - side
    let h = bounds.height
    desk.frame = bounds
    reader.frame = CGRect(x: 0, y: 0, width: w, height: h)
    reader.preferSingle = mode == 1 || (!sidebar.isHidden && mode == 0 && w / h < 1.25)
    directory.frame = CGRect(x: 87, y: 9, width: 76, height: 31)
    ask.frame = CGRect(x: w - 112, y: 9, width: 93, height: 31)
    format.frame = CGRect(x: (sidebar.isHidden ? ask.frame.minX : w - 9) - 46, y: 9, width: 39, height: 31)
    let available = format.frame.minX - directory.frame.maxX - 12
    let searchWidth = min(415, available)
    findBar.frame = CGRect(
      x: directory.frame.maxX + 6 + (available - searchWidth) / 2, y: 9,
      width: searchWidth, height: 31)
    counter.frame = CGRect(x: w / 2 - 53, y: h - 39, width: 106, height: 32)
    previous.frame = CGRect(x: counter.frame.minX - 34, y: h - 39, width: 34, height: 32)
    next.frame = CGRect(x: counter.frame.maxX, y: h - 39, width: 34, height: 32)
    sidebar.frame = CGRect(x: w, y: 0, width: max(352, side), height: h)
    loupe.frame = bounds
    if readerWidth != w {
      readerWidth = w
      selection.isHidden = true
    }
    syncNavigation()
  }

  func syncNavigation() {
    let s = reader.spread
    let no = s.single ? "\(s.first + 1)" : "\(s.first + 1) – \(s.first + 2)"
    let description = "\(no)   /   \(publication.pages.count)"
    if counter.title != description { counter.title = description }
    previous.isEnabled = s.first > 0 || articleIndex > 0
    next.isEnabled = s.visible.upperBound < publication.pages.count || articleIndex < library.articles.count - 1
    previous.toolTip = s.first == 0 && previous.isEnabled ? "上一篇" : "上一页 (←)"
    next.toolTip = s.visible.upperBound == publication.pages.count && next.isEnabled ? "下一篇" : "下一页 (→)"
    definition.close()
  }

  private func selected(_ quote: Passage?, _ rect: CGRect?) {
    definition.close()
    guard let quote, let rect else {
      selection.isHidden = true
      return
    }
    if !sidebar.isHidden { sidebar.setQuote(quote) }
    let w = selection.frame.width
    let x = max(10, min(rect.midX - w / 2, reader.bounds.width - w - 10))
    let y = rect.maxY + 50 < bounds.height ? rect.maxY + 5 : rect.minY - 45
    selection.setFrameOrigin(CGPoint(x: x, y: y))
    selection.isHidden = false
  }

  private func showTerm(_ term: Term, _ rect: CGRect) {
    let controller = NSViewController()
    controller.view = Definition(term)
    definition.contentViewController = controller
    definition.contentSize = controller.view.frame.size
    definition.show(relativeTo: rect, of: reader, preferredEdge: .maxY)
  }

  @objc func find() {
    guard loupe.isHidden else { return }
    selection.isHidden = true
    findBar.show()
  }

  @objc func findNext() { if loupe.isHidden { findBar.advance(1) } }
  @objc func findPrevious() { if loupe.isHidden { findBar.advance(-1) } }

  func openChat() {
    guard loupe.isHidden else { return }
    selection.isHidden = true
    if !findBar.isHidden { findBar.dismiss() }
    if let quote = reader.passage {
      sidebar.setQuote(quote)
      if reader.spread.visible.contains(quote.page) { reader.follow(quote.page) }
    }
    sidebar.isHidden = false
    ask.isHidden = true
    needsLayout = true
    layoutSubtreeIfNeeded()
    reader.refresh()
    sidebar.focus()
  }

  func closeChat() {
    sidebar.isHidden = true
    ask.isHidden = false
    selection.isHidden = true
    needsLayout = true
    layoutSubtreeIfNeeded()
    reader.refresh()
    window?.makeFirstResponder(reader)
  }

  @objc func toggleChat() {
    if sidebar.isHidden || !selection.isHidden || !findBar.isHidden { openChat() } else { closeChat() }
  }

  @objc func cancel() {
    if !loupe.isHidden {
      loupe.dismiss()
    } else if definition.isShown {
      definition.close()
    } else if !findBar.isHidden {
      findBar.dismiss()
    } else if !selection.isHidden {
      reader.clearSelection()
    } else if !sidebar.isHidden {
      closeChat()
    } else {
      reader.clearSelection()
    }
  }

  @objc func increase() { resizeType(min(typeSize + 1, 21)) }
  @objc func decrease() { resizeType(max(typeSize - 1, 15)) }
  @objc func standard() { resizeType(17) }

  private func resizeType(_ value: CGFloat) {
    guard value != typeSize, reader.flight == nil else { return }
    let selected = reader.passage?.range
    let offset = selected?.lowerBound ?? publication.pageStarts[reader.page]
    typeSize = value
    let updated = Publication(publication.article, resources: library.resources, size: value)
    reader.press = Press(library: library, book: updated)
    sidebar.discussion.repaginate(updated)
    if let selected { reader.reveal(selected) } else { reader.jump(updated.page(containing: offset) ?? 0) }
  }

  private func otherArticle(_ direction: Int) {
    let i = articleIndex + direction
    guard library.articles.indices.contains(i) else { return }
    show(i, page: direction > 0 ? 0 : Int.max)
  }

  func show(_ index: Int, page: Int? = nil) {
    guard reader.flight == nil, library.articles.indices.contains(index) else { return }
    if !findBar.isHidden { findBar.dismiss() }
    if articleIndex != index {
      bookmarks[articleIndex] = publication.pageStarts[reader.page]
      articleIndex = index
      sidebar.bind(conversations[index])
      let updated = Publication(library.articles[index], resources: library.resources, size: typeSize)
      reader.press = Press(library: library, book: updated)
      sidebar.discussion.repaginate(updated)
      reader.setAccessibilityLabel(updated.article.title)
    }
    reader.jump(page ?? publication.page(containing: bookmarks[index] ?? 0) ?? 0)
    window?.makeFirstResponder(reader)
  }

  @objc func choosePaper(_ sender: NSMenuItem) { show(sender.tag) }
  @objc private func choosePage(_ sender: NSMenuItem) { reader.jump(sender.tag) }
  @objc private func chooseSize(_ sender: NSMenuItem) { resizeType(CGFloat(sender.tag)) }
  @objc private func chooseMode(_ sender: NSMenuItem) {
    mode = sender.tag
    needsLayout = true
    layoutSubtreeIfNeeded()
    reader.jump(reader.page)
  }

  private func add(_ menu: NSMenu, _ title: String, _ selector: Selector, tag: Int, checked: Bool = false) {
    let item = menu.addItem(withTitle: title, action: selector, keyEquivalent: "")
    item.target = self
    item.tag = tag
    item.state = checked ? .on : .off
  }

  @objc func openDirectory() {
    let menu = NSMenu()
    menu.addItem(.sectionHeader(title: "精选论文  ·  \(publication.article.date)"))
    for (i, article) in library.articles.enumerated() {
      add(
        menu, "\(article.index)   \(article.title.excerpt(31))", #selector(choosePaper), tag: i,
        checked: articleIndex == i)
    }
    menu.addItem(.separator())
    menu.addItem(.sectionHeader(title: "本篇章节"))
    add(menu, "01   精读笔记", #selector(choosePage), tag: 0)
    for (name, page) in publication.headings {
      add(menu, String(format: "%02d   ", page + 1) + name, #selector(choosePage), tag: page)
    }
    if publication.pages.last?.isIndex == true {
      add(menu, "\(publication.pages.count)   术语表", #selector(choosePage), tag: publication.pages.count - 1)
    }
    menu.popUp(positioning: nil, at: CGPoint(x: 0, y: directory.bounds.maxY + 3), in: directory)
  }

  private func jumpMenu() {
    let menu = NSMenu()
    let s = reader.spread
    for i in stride(from: 0, to: publication.pages.count, by: s.step) {
      add(
        menu, s.single ? "第 \(i + 1) 页" : "第 \(i + 1) – \(i + 2) 页", #selector(choosePage), tag: i,
        checked: i == s.first)
    }
    menu.popUp(positioning: menu.items.first(where: { $0.state == .on }), at: .zero, in: counter)
  }

  private func showFormat() {
    let menu = NSMenu()
    menu.addItem(.sectionHeader(title: "版式"))
    for (i, name) in ["自动", "单页"].enumerated() {
      add(menu, name, #selector(chooseMode), tag: i, checked: mode == i)
    }
    menu.addItem(.separator())
    menu.addItem(.sectionHeader(title: "正文字号"))
    for size in 15...21 {
      add(menu, "\(size) pt", #selector(chooseSize), tag: size, checked: size == Int(typeSize))
    }
    menu.popUp(positioning: nil, at: CGPoint(x: 0, y: format.bounds.maxY + 3), in: format)
  }
}
