import AppKit

private final class SearchPaper: NSView {
    override var isFlipped: Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.addPath(CGPath(roundedRect: bounds, cornerWidth: 8, cornerHeight: 8, transform: nil))
        ctx.clip()
        Stationery.fill(bounds, in: ctx)
        if bounds.height > 56 {
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(CGRect(x: 18, y: 55, width: bounds.width - 36, height: 1))
        }
    }
}

private final class SearchRow: NSTableRowView {
    override func drawSelection(in dirtyRect: NSRect) {
        NSColor.paperAccent.withAlphaComponent(0.09).setFill()
        NSBezierPath(roundedRect: bounds.insetBy(dx: 5, dy: 1), xRadius: 5, yRadius: 5).fill()
    }
}

final class LibrarySearch: NSView, NSTextFieldDelegate, NSTableViewDataSource, NSTableViewDelegate {
    private let paper = SearchPaper()
    private let field = NSTextField()
    private let count = NSTextField(labelWithString: "")
    private let scroll = NSScrollView()
    private let table = NSTableView()
    private let column = NSTableColumn(identifier: .init("match"))
    private let index: SearchIndex
    private var editions: [Magazine]
    private var task: Task<Void, Never>?
    private var matches = [SearchMatch]()
    private let rowHeight: CGFloat = 62
    var query: String { field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines) }
    var onFinish: ((SearchMatch?) -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(index: SearchIndex, editions: [Magazine], query: String) {
        self.index = index
        self.editions = editions
        super.init(frame: .zero)
        appearance = NSAppearance(named: .aqua)
        paper.wantsLayer = true
        addSubview(paper)
        let icon = NSImageView(image: NSImage(systemSymbolName: "magnifyingglass", accessibilityDescription: "搜索")!)
        icon.contentTintColor = .paperMuted
        icon.frame = CGRect(x: 18, y: 17, width: 22, height: 22)
        icon.imageScaling = .scaleProportionallyUpOrDown
        paper.addSubview(icon)
        field.font = .systemFont(ofSize: 18)
        field.textColor = .paperInk
        field.isBordered = false
        field.focusRingType = .none
        field.drawsBackground = false
        field.usesSingleLineMode = true
        field.placeholderString = "搜索全部刊期"
        field.setAccessibilityLabel("搜索全部刊期")
        field.stringValue = query
        field.delegate = self
        paper.addSubview(field)
        count.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        count.textColor = .paperMuted
        count.alignment = .right
        paper.addSubview(count)
        table.headerView = nil
        table.style = .plain
        table.backgroundColor = .clear
        table.intercellSpacing = .zero
        table.rowHeight = rowHeight
        table.addTableColumn(column)
        table.dataSource = self
        table.delegate = self
        table.target = self
        table.action = #selector(choose)
        table.focusRingType = .none
        table.setAccessibilityLabel("搜索结果")
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.scrollerStyle = .overlay
        scroll.documentView = table
        paper.addSubview(scroll)
    }

    required init?(coder: NSCoder) { nil }

    func fit(_ bounds: CGRect) {
        frame = bounds
        let w = min(650, bounds.width - 44)
        let top = min(120, floor(bounds.height * 0.14))
        let h = max(0, min(CGFloat(matches.count) * rowHeight, 7 * rowHeight, bounds.height - top - 108))
        paper.frame = CGRect(x: floor((bounds.width - w) / 2), y: top, width: w, height: h > 0 ? h + 72 : 56)
        Stationery.shadow(paper, radius: 22, offset: 8, inset: 2)
        field.frame = CGRect(x: 49, y: 16, width: w - 155, height: 26)
        count.frame = CGRect(x: w - 105, y: 19, width: 86, height: 19)
        scroll.frame = CGRect(x: 6, y: 64, width: w - 12, height: max(0, h))
        scroll.isHidden = matches.isEmpty
        column.width = w - 12
        paper.needsDisplay = true
    }

    func show() {
        focus()
        update(editions)
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            let fade = CABasicAnimation(keyPath: "opacity")
            fade.fromValue = 0
            fade.toValue = 1
            fade.duration = 0.14
            paper.layer?.add(fade, forKey: "appear")
        }
    }

    func handleEditing(_ event: NSEvent) -> Bool {
        guard event.modifierFlags.intersection([.command, .option, .control]) == .command,
              let editor = field.currentEditor() else { return false }
        switch event.charactersIgnoringModifiers?.lowercased() {
        case "a": editor.selectAll(nil)
        case "x": editor.cut(nil)
        case "c": editor.copy(nil)
        case "v": editor.paste(nil)
        default: return false
        }
        return true
    }

    func focus() {
        window?.makeFirstResponder(field)
        field.selectText(nil)
    }

    func update(_ books: [Magazine]) {
        editions = books
        task?.cancel()
        let value = query
        display([])
        guard !value.isEmpty else { return }
        count.stringValue = "…"
        task = Task { [weak self, index] in
            do {
                try await Task.sleep(for: .milliseconds(100))
                let found = try await index.find(value, in: books)
                try Task.checkCancellation()
                self?.display(found)
            } catch is CancellationError {}
            catch { self?.count.stringValue = "搜索失败" }
        }
    }

    private func display(_ results: [SearchMatch]) {
        matches = results
        count.stringValue = query.isEmpty ? "" : results.isEmpty ? "无结果" : "\(results.count) 处"
        fit(bounds)
        table.reloadData()
        if !results.isEmpty { select(0) }
    }

    func controlTextDidChange(_ obj: Notification) {
        if (field.currentEditor() as? NSTextView)?.hasMarkedText() == true { return }
        update(editions)
    }

    private func select(_ row: Int) {
        guard !matches.isEmpty else { return }
        let i = min(matches.count - 1, max(0, row))
        table.selectRowIndexes(IndexSet(integer: i), byExtendingSelection: false)
        table.scrollRowToVisible(i)
    }

    func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
        switch command {
        case #selector(moveUp(_:)): select(table.selectedRow - 1)
        case #selector(moveDown(_:)): select(table.selectedRow + 1)
        case #selector(insertNewline(_:)): choose()
        case #selector(cancelOperation(_:)): onFinish?(nil)
        default: return false
        }
        return true
    }

    @objc private func choose() {
        if matches.indices.contains(table.selectedRow) { onFinish?(matches[table.selectedRow]) }
    }

    func close() {
        task?.cancel()
        removeFromSuperview()
    }

    override func mouseDown(with event: NSEvent) {
        if paper.frame.contains(convert(event.locationInWindow, from: nil)) { focus() }
        else { onFinish?(nil) }
    }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.black.withAlphaComponent(0.14).setFill()
        bounds.fill()
    }

    func numberOfRows(in tableView: NSTableView) -> Int { matches.count }

    func tableView(_ tableView: NSTableView, rowViewForRow row: Int) -> NSTableRowView? { SearchRow() }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let result = matches[row]
        let width = column.width
        let cell = NSView(frame: CGRect(x: 0, y: 0, width: width, height: rowHeight))
        func label(_ value: String, font: NSFont, color: NSColor, rect: CGRect) -> NSTextField {
            let label = NSTextField(labelWithString: value)
            label.textColor = color
            label.font = font
            label.lineBreakMode = .byTruncatingTail
            label.frame = rect
            label.autoresizingMask = .width
            cell.addSubview(label)
            return label
        }
        let date = label("\(result.date)    p. \(result.page)", font: .monospacedDigitSystemFont(ofSize: 11, weight: .regular),
                         color: .paperMuted, rect: CGRect(x: width - 161, y: 33, width: 141, height: 17))
        date.alignment = .right
        date.autoresizingMask = .minXMargin
        let titleFont = Stationery.serif("SemiBold", size: 15, fallback: "Songti SC Bold")
        if result.headline {
            let title = label(result.title, font: titleFont, color: .paperInk,
                              rect: CGRect(x: 16, y: 10, width: width - 184, height: 42))
            title.cell?.wraps = true
            title.maximumNumberOfLines = 2
            title.lineBreakMode = .byWordWrapping
            let text = NSMutableAttributedString(attributedString: title.attributedStringValue)
            text.addAttribute(.foregroundColor, value: NSColor.paperAccent, range: NSRange(result.range))
            title.attributedStringValue = text
            let height = min(42, title.cell?.cellSize(forBounds: title.bounds).height ?? 42)
            title.frame.origin.y = floor((rowHeight - height) / 2)
            title.frame.size.height = height
            return cell
        }
        _ = label(result.title, font: titleFont,
                  color: .paperInk, rect: CGRect(x: 16, y: 31, width: width - 184, height: 21))
        let excerpt = label(result.excerpt, font: .systemFont(ofSize: 13), color: .paperMuted,
                            rect: CGRect(x: 16, y: 8, width: width - 36, height: 19))
        let text = NSMutableAttributedString(attributedString: excerpt.attributedStringValue)
        text.addAttributes([.foregroundColor: NSColor.paperAccent, .font: NSFont.systemFont(ofSize: 13, weight: .semibold)],
                           range: result.emphasis)
        excerpt.attributedStringValue = text
        return cell
    }
}
