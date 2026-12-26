import AppKit

@MainActor
final class ProofComparison: NSView {
    private let native: Press
    private let web: Press
    private let spreads: [Int]
    private let picture = NSImageView()
    private let mode = NSSegmentedControl(labels: ["原生", "Web"], trackingMode: .selectOne, target: nil, action: nil)
    private let section = NSSegmentedControl(labels: ["Featured", "Interested"], trackingMode: .selectOne, target: nil, action: nil)
    private let pager = NSSegmentedControl(labels: ["‹", "", "›"], trackingMode: .momentary, target: nil, action: nil)
    private var index = 0
    private var pair = [Int: NSImage]()

    init(issue: Magazine) throws {
        let pages = try TypesetPages(issue)
        native = try Press(pages: pages, count: issue.pages)
        web = try Press(pages: PrintedPages(issue), count: issue.pages)
        spreads = pages.spreads
        super.init(frame: .zero)
        picture.imageScaling = .scaleProportionallyUpOrDown
        addSubview(picture)
        mode.selectedSegment = 0
        pager.setWidth(80, forSegment: 1)
        pager.setEnabled(false, forSegment: 1)
        for control in [mode, section, pager] {
            control.target = self
            control.action = #selector(change(_:))
        }
        let bar = NSStackView(views: [section, pager, mode])
        bar.spacing = 22
        bar.translatesAutoresizingMaskIntoConstraints = false
        addSubview(bar)
        NSLayoutConstraint.activate([bar.centerXAnchor.constraint(equalTo: centerXAnchor),
                                     bar.bottomAnchor.constraint(equalTo: bottomAnchor, constant: -10)])
    }

    required init?(coder: NSCoder) { nil }
    override var acceptsFirstResponder: Bool { true }

    override func layout() {
        super.layout()
        picture.frame = CGRect(x: 0, y: 42, width: bounds.width, height: max(0, bounds.height - 42))
    }

    private func render(_ page: Int, webVersion: Bool) throws -> NSImage {
        let frame = Frame(size: CGSize(width: 1520, height: 988), scale: 2, page: page, presentation: .reference)
        let bitmap = try (webVersion ? web : native).draw(frame)
        return NSImage(cgImage: bitmap, size: frame.size)
    }

    func show(_ position: Int = 0) throws {
        guard spreads.indices.contains(position) else { return }
        if position != index { pair.removeAll() }
        index = position
        let page = spreads[index]
        section.selectedSegment = page < 19 ? 0 : 1
        pager.setLabel("\(page)–\(page + 1)", forSegment: 1)
        pager.setEnabled(index > 0, forSegment: 0)
        pager.setEnabled(index + 1 < spreads.count, forSegment: 2)
        let key = mode.selectedSegment
        if pair[key] == nil { pair[key] = try render(page, webVersion: key == 1) }
        picture.image = pair[key]
        window?.makeFirstResponder(self)
    }

    @objc private func change(_ sender: NSSegmentedControl) {
        var next = index
        if sender === pager { next += sender.selectedSegment - 1 }
        if sender === section { next = spreads.firstIndex(of: sender.selectedSegment == 0 ? 3 : 19) ?? 0 }
        do { try show(next) } catch { presentError(error) }
    }

    override func keyDown(with event: NSEvent) {
        do {
            switch event.keyCode {
            case 49:
                if !event.isARepeat { mode.selectedSegment = 1 - mode.selectedSegment; try show(index) }
            case 123: try show(index - 1)
            case 124: try show(index + 1)
            default: super.keyDown(with: event)
            }
        } catch { presentError(error) }
    }

    func export(to folder: URL) throws {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for page in spreads {
            for version in ["Native", "Web"] {
                try autoreleasepool {
                    let proof = try render(page, webVersion: version == "Web")
                    guard let image = proof.cgImage(forProposedRect: nil, context: nil, hints: nil),
                          let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
                        throw CocoaError(.fileWriteUnknown)
                    }
                    try data.write(to: folder.appending(path: "\(version)-\(page).png"))
                }
            }
        }
    }
}
