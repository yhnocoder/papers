import AppKit
import MarkdownUI

struct Passage {
  let range: Range<Int>
  let text: String
  let page: Int
}

final class Reader: Canvas {
  struct Flight {
    let from: Int
    let to: Int
    let front: Int
    let back: Int
    let twist: CGFloat
    var t: CGFloat = 0
    var start: CGFloat = 0
    var end: CGFloat = 1
    var began: CFTimeInterval = 0
    var duration: CFTimeInterval = 0.68
  }

  var press: Press {
    didSet {
      finish(false)
      warm?.cancel()
      sheets.removeAll()
      metal?.reset()
      clearSelection()
      needsDisplay = true
    }
  }
  var book: Publication { press.book }
  var preferSingle = false
  var spread: Spread { Spread(bounds: bounds, page: page, preferSingle: preferSingle) }
  private(set) var page = 0
  private(set) var flight: Flight?
  private(set) var passage: Passage?
  private let metal: MetalPage?
  private let film: Film?
  private var link: CADisplayLink?
  private var warm: Task<Void, Never>?
  private var lastScroll: TimeInterval = 0
  private var scroll: CGFloat = 0
  private var scrollUsed = false
  private var trackingScroll = 0
  private var dragDistance: CGFloat = 0
  private var anchor: Int?
  private var origin: CGPoint = .zero
  private var edge = 0
  private var pending = 0
  private var highlight: Range<Int>? { didSet { markSelection() } }
  private var sheets = [Int: CGImage]()
  private let marker = Marker(frame: .zero)
  var onChange: () -> Void = {}
  var onSelection: (Passage?, CGRect?) -> Void = { _, _ in }
  var onTerm: (Term, CGRect) -> Void = { _, _ in }
  var onPicture: (CGImage, String) -> Void = { _, _ in }
  var onAsk: () -> Void = {}
  var onBoundary: (Int) -> Void = { _ in }
  override var acceptsFirstResponder: Bool { true }
  override var focusRingType: NSFocusRingType {
    get { .none }
    set {}
  }

  init(press: Press, metal: MetalPage?) {
    self.press = press
    self.metal = metal
    film = metal.map { Film(device: $0.device) }
    super.init(frame: .zero)
    addSubview(marker)
    if let film { addSubview(film) }
    setAccessibilityElement(true)
    setAccessibilityRole(.staticText)
    setAccessibilityHelp("方向键翻页，⌘F 查找正文，⌘J 询问 Codex")
    setAccessibilityLabel(press.book.article.title)
  }

  override func accessibilityValue() -> Any? {
    spread.visible.filter(book.pages.indices.contains).map { book.contents(of: $0) }.joined(separator: "\n\n")
  }

  override func layout() {
    super.layout()
    if film?.frame != bounds, flight != nil { finish(true) }
    marker.frame = bounds
    markSelection()
    film?.fit(bounds, scale: window?.backingScaleFactor ?? 2)
  }

  override func viewDidChangeBackingProperties() {
    super.viewDidChangeBackingProperties()
    needsLayout = true
    needsDisplay = true
  }

  override func draw(_ dirtyRect: NSRect) {
    guard bounds.width > 10 else { return }
    let ctx = NSGraphicsContext.current!.cgContext
    let s = spread
    s.stack(ctx, total: book.pages.count)
    var still = Array(s.visible)
    if let f = flight {
      still = s.single ? [max(f.from, f.to)] : [min(f.from, f.to), max(f.from, f.to) + 1]
    }
    for p in still {
      let frame = s.frame(p)
      guard dirtyRect.intersects(frame) else { continue }
      ctx.saveGState()
      ctx.translateBy(x: frame.minX, y: frame.minY)
      ctx.scaleBy(x: s.scale, y: s.scale)
      ctx.interpolationQuality = .high
      ctx.image(sheet(p), in: Sheet.rect)
      if !s.single { press.bind(p, in: ctx) }
      ctx.restoreGState()
    }
  }

  private func sheet(_ page: Int) -> CGImage {
    if let cached = sheets[page] { return cached }
    let result = press.raster(page)
    sheets[page] = result
    return result
  }

  private func markSelection() {
    guard let highlight, !highlight.isEmpty else {
      marker.rects = []
      return
    }
    let lines = book.layout.selectionRects(highlight)
    let s = spread
    var rects: [CGRect] = []
    for p in s.visible where book.pages.indices.contains(p) {
      let body = book.bodyRect(p)
      let origin = book.origin(p)
      for row in lines {
        let r = row.offsetBy(dx: origin.x, dy: origin.y).intersection(body)
        if !r.isEmpty { rects.append(s.canvas(r, page: p)) }
      }
    }
    marker.rects = rects
  }

  func follow(_ at: Int) { page = at }

  func reveal(_ range: Range<Int>) {
    guard let target = book.page(containing: range.lowerBound) else { return }
    jump(target)
    select(range, present: false)
  }

  func jump(_ at: Int) {
    if flight != nil { finish(false) }
    clearSelection()
    page = max(0, min(book.pages.count - 1, at))
    refresh()
  }

  func refresh() {
    needsDisplay = true
    window?.invalidateCursorRects(for: self)
    onChange()
    NSAccessibility.post(element: self, notification: .valueChanged)
    warm?.cancel()
    warm = Task { [weak self] in
      try? await Task.sleep(for: .milliseconds(85))
      guard let self, !Task.isCancelled, flight == nil else { return }
      let s = spread
      let pages: Set<Int> = s.single ? [s.first - 1, s.first] : [s.first - 1, s.first, s.first + 1, s.first + 2]
      let near = (s.first - s.step)..<(s.first + 2 * s.step)
      sheets = sheets.filter { near.contains($0.key) }
      let printJob = press
      for i in near where book.pages.indices.contains(i) && sheets[i] == nil {
        let image = await Task.detached(priority: .utility) { printJob.raster(i) }.value
        guard !Task.isCancelled else { return }
        sheets[i] = image
      }
      metal?.prepare(pages.intersection(book.pages.indices), source: sheet)
    }
  }

  func turn(_ direction: Int) {
    if flight != nil {
      if link != nil { pending = direction }
      return
    }
    let target = spread.first + direction * spread.step
    guard book.pages.indices.contains(target) else {
      onBoundary(direction)
      return
    }
    if begin(direction, twist: 0.34) { animate(1) } else { jump(target) }
  }

  @discardableResult
  private func begin(_ direction: Int, twist: CGFloat) -> Bool {
    let s = spread
    let target = s.first + direction * s.step
    guard book.pages.indices.contains(target), !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion,
      let metal, let film
    else { return false }
    clearSelection()
    warm?.cancel()
    let start = min(s.first, target)
    let face = s.single ? start : start + 1
    let other = s.single ? face : face + 1
    metal.prepare([face, other], source: sheet)
    flight = Flight(from: s.first, to: target, front: face, back: other, twist: twist)
    film.isHidden = false
    needsDisplay = true
    displayIfNeeded()
    paint()
    return true
  }

  private func paint() {
    guard let flight, let film, let metal, let drawable = film.surface.nextDrawable() else { return }
    let s = spread
    let t = flight.from < flight.to ? flight.t : 1 - flight.t
    _ = metal.render(
      target: drawable.texture, frame: s.right, extent: bounds.size,
      front: flight.front, back: flight.back, single: s.single,
      progress: t, twist: flight.twist, drawable: drawable)
  }

  private func animate(_ end: CGFloat) {
    guard var f = flight else { return }
    f.start = f.t
    f.end = end
    f.duration = (spread.single ? 0.50 : 0.65) * max(0.30, abs(f.end - f.t))
    f.began = CACurrentMediaTime()
    flight = f
    let timer = displayLink(target: self, selector: #selector(tick(_:)))
    timer.add(to: .main, forMode: .common)
    link = timer
  }

  @objc private func tick(_ timer: CADisplayLink) {
    guard var f = flight else { return }
    let fraction = min(1, max(0, (timer.targetTimestamp - f.began) / f.duration))
    if fraction >= 1 {
      finish(f.end == 1)
      return
    }
    let eased = f.start > 0 ? 1 - pow(1 - fraction, 2) : Curl.ease(fraction)
    f.t = f.start + (f.end - f.start) * eased
    flight = f
    paint()
  }

  private func finish(_ commit: Bool) {
    link?.invalidate()
    link = nil
    guard let f = flight else { return }
    flight = nil
    trackingScroll = 0
    film?.isHidden = true
    page = commit ? f.to : f.from
    refresh()
    if pending != 0 {
      let direction = pending
      pending = 0
      if commit { turn(direction) }
    }
  }

  func retainHighlight() {
    passage = nil
    onSelection(nil, nil)
  }

  func clearSelection() {
    highlight = nil
    retainHighlight()
  }

  func select(_ range: Range<Int>, present: Bool = true) {
    let text = book.selection(range)
    guard !text.isEmpty else {
      clearSelection()
      return
    }
    highlight = range
    let p = book.page(containing: range.lowerBound) ?? page
    let selected = Passage(range: range, text: text, page: p)
    passage = selected
    if present {
      let rects = book.layout.selectionRects(range)
      let last = spread.visible.reversed().compactMap { visible -> CGRect? in
        let origin = book.origin(visible)
        let body = book.bodyRect(visible)
        guard let rect = rects.last(where: { body.contains(CGPoint(x: origin.x + 1, y: origin.y + $0.midY)) })
        else { return nil }
        return spread.canvas(rect.offsetBy(dx: origin.x, dy: origin.y), page: visible)
      }.first
      onSelection(selected, last)
    }
  }

  private func hit(_ point: CGPoint) -> (page: Int, local: CGPoint, content: CGPoint)? {
    let s = spread
    guard let p = s.visible.first(where: { s.frame($0).contains(point) }) else { return nil }
    let local = s.local(point, page: p)
    return (p, local, book.point(local, on: p))
  }

  override func resetCursorRects() {
    super.resetCursorRects()
    let s = spread
    for p in s.visible where book.pages.indices.contains(p) {
      let frame = s.frame(p)
      if !book.pages[p].isIndex {
        addCursorRect(s.canvas(book.bodyRect(p), page: p), cursor: .iBeam)
      }
      for range in book.index.references.keys {
        guard let rect = book.layout.rects(forAtom: range), book.pages[p].range.contains(rect.midY) else { continue }
        let at = book.origin(p)
        addCursorRect(s.canvas(rect.offsetBy(dx: at.x, dy: at.y), page: p), cursor: .pointingHand)
      }
      if !p.isMultiple(of: 2) {
        addCursorRect(
          s.canvas(CGRect(x: Sheet.width - 205, y: 12, width: 168, height: 34), page: p), cursor: .pointingHand)
      }
      for image in book.layout.images where book.pages[p].range.contains(image.frame.midY) {
        let at = book.origin(p)
        addCursorRect(s.canvas(image.frame.offsetBy(dx: at.x, dy: at.y), page: p), cursor: .zoomIn)
      }
      if p == s.visible.lowerBound {
        addCursorRect(
          CGRect(x: 0, y: frame.minY, width: frame.minX + 36 * s.scale, height: frame.height),
          cursor: .pointingHand)
      }
      if p == s.visible.upperBound - 1 {
        addCursorRect(
          CGRect(
            x: frame.maxX - 36 * s.scale, y: frame.minY,
            width: bounds.width - frame.maxX + 36 * s.scale, height: frame.height), cursor: .pointingHand)
      }
    }
  }

  override func mouseDown(with event: NSEvent) {
    guard flight == nil else { return }
    window?.makeFirstResponder(self)
    clearSelection()
    anchor = nil
    edge = 0
    origin = convert(event.locationInWindow, from: nil)
    let s = spread
    if s.right.minY...s.right.maxY ~= origin.y {
      if origin.x < s.frame(s.first).minX + 39 * s.scale {
        edge = -1
        return
      }
      if origin.x > s.right.maxX - 39 * s.scale {
        edge = 1
        return
      }
    }
    guard let h = hit(origin) else { return }
    if !h.page.isMultiple(of: 2), h.local.y < 47, h.local.x > Sheet.width - 205 {
      NSWorkspace.shared.open(book.article.url)
      return
    }
    guard book.bodyRect(h.page).contains(h.local) else { return }
    if let image = book.layout.images.first(where: { $0.frame.contains(h.content) }),
      let cg = press.library.images[image.src]
    {
      onPicture(cg, book.index.captions[image.src] ?? "")
      return
    }
    let offset = book.layout.caret(at: h.content).offset
    if event.clickCount >= 2 {
      if let atom = book.layout.atom(at: h.content) {
        select(atom)
        return
      }
      if let block = book.layout.document.blocks.first(where: { $0.range.contains(offset) }) {
        if event.clickCount >= 3 {
          select(block.range)
          return
        }
        let source = NSAttributedString(string: book.layout.document.source)
        let word = source.doubleClick(at: min(offset, source.length - 1))
        select(word.location..<(word.location + word.length))
      }
    } else {
      anchor = offset
    }
  }

  override func mouseDragged(with event: NSEvent) {
    guard link == nil else { return }
    let at = convert(event.locationInWindow, from: nil)
    let dx = at.x - origin.x
    if edge != 0 {
      let travel = -dx * CGFloat(edge)
      if flight == nil, travel > 4 {
        let twist = (origin.y - spread.right.midY) / spread.right.height
        begin(edge, twist: max(-0.46, min(0.46, twist)))
      }
      if let f = flight {
        dragDistance = max(0, travel / spread.right.width)
        let v = (origin.y - spread.right.minY) / spread.right.height
        flight?.t = Curl.progress(
          distance: dragDistance, forward: f.from < f.to, height: v, twist: f.twist, single: spread.single)
        paint()
      }
      return
    }
    guard let anchor, let h = hit(at), !book.pages[h.page].isIndex else { return }
    let range = book.pages[h.page].range
    let local = CGPoint(x: h.content.x, y: min(range.upperBound - 1, max(range.lowerBound + 1, h.content.y)))
    let focus = book.layout.caret(at: local).offset
    let next = min(focus, anchor)..<max(focus, anchor)
    if highlight != next {
      highlight = next
    }
  }

  override func mouseUp(with event: NSEvent) {
    guard link == nil else { return }
    defer {
      edge = 0
      anchor = nil
    }
    if flight != nil, trackingScroll == 0 {
      animate(dragDistance > 0.24 ? 1 : 0)
      return
    }
    if edge != 0 {
      turn(edge)
      return
    }
    guard anchor != nil else { return }
    if let highlight, !highlight.isEmpty {
      select(highlight)
      return
    }
    if let h = hit(origin), let term = book.reference(at: h.content), let range = book.layout.atom(at: h.content),
      let rect = book.layout.rects(forAtom: range)
    {
      let offset = book.origin(h.page)
      onTerm(term, spread.canvas(rect.offsetBy(dx: offset.x, dy: offset.y), page: h.page))
    }
  }

  override func scrollWheel(with event: NSEvent) {
    guard event.momentumPhase.isEmpty else {
      if trackingScroll != 0 {
        trackingScroll = 0
        animate(abs(scroll) > 55 ? 1 : 0)
      }
      return
    }
    let dx = event.scrollingDeltaX
    let dy = event.scrollingDeltaY
    let delta = abs(dx) > abs(dy) ? dx : dy
    if event.hasPreciseScrollingDeltas, !event.phase.isEmpty {
      let end = event.phase.contains(.ended) || event.phase.contains(.cancelled)
      if event.phase.contains(.began) {
        if trackingScroll != 0 { finish(false) }
        scrollUsed = false
        scroll = 0
      }
      if trackingScroll != 0 {
        scroll += dx
        let distance = max(0, -CGFloat(trackingScroll) * scroll / 230)
        if end {
          trackingScroll = 0
          animate(distance > 0.3 && !event.phase.contains(.cancelled) ? 1 : 0)
        } else {
          flight?.t = Curl.progress(
            distance: distance, forward: trackingScroll == 1, height: 0.68, twist: 0.28, single: spread.single)
          paint()
        }
        return
      }
      guard !scrollUsed, flight == nil, !end else { return }
      scroll += delta
      let direction = scroll < 0 ? 1 : -1
      if abs(dx) > abs(dy), abs(scroll) > 9, begin(direction, twist: 0.28) {
        trackingScroll = direction
        scrollUsed = true
      } else if abs(scroll) > 35 {
        scrollUsed = true
        turn(direction)
      }
    } else if abs(delta) > 0, event.timestamp - lastScroll > 0.48 {
      lastScroll = event.timestamp
      turn(delta < 0 ? 1 : -1)
    }
  }

  @objc func copy(_ sender: Any?) {
    guard let passage else { return }
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(passage.text, forType: .string)
  }

  override func selectAll(_ sender: Any?) {
    select(0..<book.layout.document.source.utf16.count)
  }

  override func menu(for event: NSEvent) -> NSMenu? {
    guard passage != nil else { return nil }
    let menu = NSMenu()
    menu.addItem(withTitle: "问 Codex", action: #selector(ask), keyEquivalent: "j").target = self
    menu.addItem(withTitle: "复制", action: #selector(copy(_:)), keyEquivalent: "c").target = self
    return menu
  }

  @objc private func ask() { onAsk() }

  override func keyDown(with event: NSEvent) {
    switch event.keyCode {
    case 123, 126, 116: turn(-1)
    case 124, 125, 121, 49: turn(1)
    case 115: jump(0)
    case 119: jump(book.pages.count - 1)
    case 53: clearSelection()
    default: super.keyDown(with: event)
    }
  }
}
