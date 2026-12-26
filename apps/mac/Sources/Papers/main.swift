import AppKit
import UniformTypeIdentifiers

@MainActor
final class Application: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var window: ReaderWindow?
    private var proof: NSWindow?

    @objc func compareTypesetting(_ sender: Any?) {
        if let proof { proof.makeKeyAndOrderFront(nil); return }
        do {
            let preview = try ProofComparison(issue: Magazine.load())
            let screen = NSScreen.main?.visibleFrame.size ?? CGSize(width: 1440, height: 900)
            let scale = min(1, min((screen.width - 32) / 1520, (screen.height - 94) / 988))
            let rect = CGRect(x: 0, y: 0, width: 1520 * scale, height: 988 * scale + 42)
            let window = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .resizable, .miniaturizable],
                                  backing: .buffered, defer: false)
            window.title = "Papers · 排版对照"
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: .darkAqua)
            window.delegate = self
            window.contentView = preview
            window.minSize = CGSize(width: 660, height: 490)
            window.center()
            try preview.show()
            proof = window
            window.makeKeyAndOrderFront(nil)
            window.makeFirstResponder(preview)
        } catch { NSAlert(error: error).runModal() }
    }

    func windowWillClose(_ notification: Notification) {
        if notification.object as? NSWindow === proof { proof = nil }
    }

    private let progress = ReadingProgress(file: URL.applicationSupportDirectory
        .appending(path: "net.yhnocoder.papers/ReadingProgress.json"))
    private let archive = FeatureArchive(file: URL.applicationSupportDirectory
        .appending(path: "net.yhnocoder.papers/Featured.json"))

    func applicationDidChangeScreenParameters(_ notification: Notification) {
        window?.fitDisplay()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if CommandLine.arguments.contains("--proof") {
            let menu = NSMenu()
            let app = NSMenu(title: "Papers")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = app
            app.addItem(withTitle: "关闭对照窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
            app.addItem(withTitle: "退出 Papers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            NSApp.mainMenu = menu
            compareTypesetting(nil)
            NSApp.activate(ignoringOtherApps: true)
            return
        }
        do {
            let primary = try Magazine.load()
            let editions = try primary.library()
            let initial = editions.first { $0.date == progress.lastIssue } ?? primary
            let issue = try initial.typeset()
            let reader = Reader(issue, editions: [issue], progress: progress, archive: archive)
            let screen = NSScreen.main?.visibleFrame ?? CGRect(x: 0, y: 0, width: 1512, height: 982)
            let size = CGSize(width: min(1600, screen.width - 32), height: min(1030, screen.height - 32))
            let frame = CGRect(x: screen.midX - size.width / 2, y: screen.midY - size.height / 2,
                               width: size.width, height: size.height)
            let window = ReaderWindow(contentRect: frame,
                styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                backing: .buffered, defer: false)
            self.window = window
            window.minSize = CGSize(width: 760, height: 520)
            window.title = "Papers · \(reader.issue.date)"
            window.configureTitlebar()
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: .darkAqua)
            window.backgroundColor = NSColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1)
            window.contentView = reader
            window.delegate = reader
            let menu = NSMenu()
            let app = NSMenu(title: "Papers")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = app
            app.addItem(withTitle: "隐藏 Papers", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
            app.addItem(withTitle: "退出 Papers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            let reading = NSMenu(title: "阅读")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = reading
            let overview = reading.addItem(withTitle: "版面总览", action: #selector(Reader.toggleOverview(_:)), keyEquivalent: "g")
            overview.keyEquivalentModifierMask = []
            overview.target = reader
            reading.addItem(withTitle: "搜索全部刊期…", action: #selector(Reader.findInLibrary(_:)), keyEquivalent: "f").target = reader
            reading.addItem(withTitle: "前往页码…", action: #selector(Reader.promptForPage(_:)), keyEquivalent: "g").target = reader
            reading.addItem(withTitle: "选稿条", action: #selector(Reader.toggleFeatureTray(_:)), keyEquivalent: "").target = reader
            let back = reading.addItem(withTitle: "返回上次阅读位置", action: #selector(Reader.goBack(_:)), keyEquivalent: "\u{8}")
            back.keyEquivalentModifierMask = []
            back.target = reader
            let edit = NSMenu(title: "编辑")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = edit
            edit.addItem(withTitle: "复制", action: #selector(Reader.copy(_:)), keyEquivalent: "c")
            edit.addItem(withTitle: "全选", action: #selector(Reader.selectAll(_:)), keyEquivalent: "a")
            let picture = NSMenu(title: "图片")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = picture
            picture.addItem(withTitle: "放大", action: #selector(Reader.zoomIn(_:)), keyEquivalent: "+")
            picture.addItem(withTitle: "缩小", action: #selector(Reader.zoomOut(_:)), keyEquivalent: "-")
            picture.addItem(withTitle: "适合窗口", action: #selector(Reader.resetZoom(_:)), keyEquivalent: "0")
            let view = NSMenu(title: "窗口")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = view
            view.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
            view.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
            let fullScreen = view.addItem(withTitle: "进入全屏", action: #selector(NSWindow.toggleFullScreen(_:)),
                                          keyEquivalent: "f")
            fullScreen.keyEquivalentModifierMask = [.command, .control]
            fullScreen.target = window
            let debug = view.addItem(withTitle: "翻页调试盘", action: #selector(Reader.toggleTurnPanel(_:)), keyEquivalent: "t")
            debug.keyEquivalentModifierMask = [.command, .option]
            debug.target = reader
            let meter = view.addItem(withTitle: "显示帧率仪表盘", action: #selector(Reader.toggleMeter(_:)), keyEquivalent: "p")
            meter.keyEquivalentModifierMask = [.command, .option]
            meter.target = reader
            view.addItem(withTitle: "排版对照", action: #selector(compareTypesetting(_:)), keyEquivalent: "").target = self
            NSApp.mainMenu = menu
            window.makeKeyAndOrderFront(nil)
            window.makeFirstResponder(reader)
            NSApp.activate(ignoringOtherApps: true)
            Task { [weak reader] in
                for other in editions where other.date != initial.date {
                    guard reader != nil else { return }
                    do {
                        let book = try await Task.detached(priority: .utility) { try other.typeset() }.value
                        reader?.addEdition(book)
                    } catch { NSLog("Could not load %@: %@", other.date, String(describing: error)) }
                }
            }
        } catch {
            NSAlert(error: error).runModal()
            NSApp.terminate(nil)
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        progress.flush()
        archive.flush()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
func drawOverviewReference(_ issue: Magazine, frame: Frame, in ctx: CGContext) throws {
    let rect = OverviewLayout.frame(for: frame.geometry)
    let layout = OverviewLayout(issue: issue, size: rect.size)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
    ctx.saveGState()
    defer {
        ctx.restoreGState()
        NSGraphicsContext.restoreGraphicsState()
    }
    ctx.setShadow(offset: CGSize(width: 0, height: -8 * frame.scale), blur: 28 * frame.scale,
                  color: CGColor(gray: 0, alpha: 0.55))
    ctx.setFillColor(NSColor.paperInk.cgColor)
    ctx.fill(rect.insetBy(dx: 4, dy: 4))
    ctx.setShadow(offset: .zero, blur: 0, color: nil)
    ctx.translateBy(x: rect.minX, y: rect.minY)
    layout.drawSheet(in: ctx)
    func draw(_ item: OverviewLayout.Item, active: Bool) throws {
        let picture = try item.figure.map { try image($0, limit: item.imageLimit) }
        ctx.saveGState()
        ctx.translateBy(x: item.frame.minX, y: item.frame.minY)
        item.draw(in: ctx, image: picture, current: active, hover: false)
        ctx.restoreGState()
    }
    for item in layout.header { try draw(item, active: item.destination == .section("Featured")) }
    ctx.clip(to: layout.scrollFrame)
    ctx.translateBy(x: 0, y: layout.headerHeight)
    for item in layout.items { try draw(item, active: item.destination == .page(frame.page)) }
}

@MainActor
func exportSpreads(to folder: URL) throws {
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let issue = try Magazine.load()
    let press = try Press(pages: PrintedPages(issue), count: issue.pages)
    func export(_ frame: Frame, named name: String) throws {
        let scene = try press.draw(frame)
        let context = CGContext.canvas(frame.size, scale: frame.scale)
        context.paint(scene, at: CGRect(origin: .zero, size: frame.size))
        let overview = name == "Overview"
        _ = Navigation(issue: issue, page: frame.page, size: frame.size, showingContents: overview).controls(in: context)
        if overview { try drawOverviewReference(issue, frame: frame, in: context) }
        let path = folder.appending(path: name + ".png")
        guard let output = CGImageDestinationCreateWithURL(path as CFURL, UTType.png.identifier as CFString, 1, nil),
              let image = context.makeImage() else { throw CocoaError(.fileWriteUnknown) }
        CGImageDestinationAddImage(output, image, nil)
        if !CGImageDestinationFinalize(output) { throw CocoaError(.fileWriteUnknown) }
    }
    let viewport = CGSize(width: 1728, height: 1080)
    try export(Frame(size: viewport, scale: 2, page: 25, presentation: .window(buttonBottom: 28)), named: "Window")
    try export(Frame(size: viewport, scale: 2, page: 25, presentation: .fullScreen), named: "Fullscreen")
    try export(Frame(size: CGSize(width: 1728, height: 1117), scale: 2, page: 3,
                     presentation: .immersive(safeTop: 37)), named: "Immersive")
    for page in stride(from: 1, through: issue.pages, by: 2) {
        for size in [CGSize(width: 1512, height: 982), CGSize(width: 1280, height: 800)] {
            let small = size.width == 1280
            if small && page != 3 { continue }
            try autoreleasepool {
                let frame = Frame(size: size, scale: 2, page: page, presentation: .reference)
                if small || [1,3,9,19,21,33].contains(page) {
                    try export(frame, named: "\(page)\(small ? "-small" : "")")
                    if page == 3 && !small { try export(frame, named: "Overview") }
                } else {
                    _ = try press.draw(frame)
                }
            }
        }
    }
    print("Rendered \(issue.pages) pages")
}

@MainActor
func checkTypesetting(_ directory: URL) throws {
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    for baseline in try Magazine.load().library() {
        let start = Date()
        let issue = try baseline.typeset()
        guard issue.publication != nil else { continue }
        try checkSelection(issue)
        let range = 1...issue.pages
        precondition(issue.pages.isMultiple(of: 2))
        let source = try JSONDecoder().decode(EditionSource.self, from: Data(contentsOf: asset(issue.resource("edition.json"))))
        try checkReadingTools(issue, source: source)
        let ids = source.papers.filter { $0.tier != "out" }.map { $0.basic.id }
        precondition(Set(ids) == Set(issue.paperPages?.keys.map { $0 } ?? []))
        precondition(source.papers.filter { $0.tier == "interested" }.count == issue.articles.count - issue.featuredCount)
        if baseline.pages > 0 {
            precondition(issue.articles.map(\.id) == baseline.articles.map(\.id))
            precondition(Set(issue.paperPages?.keys.map { $0 } ?? []) == Set(baseline.paperPages?.keys.map { $0 } ?? []))
            precondition(issue.plates.values.flatMap { $0.map(\.file) }.sorted() == baseline.plates.values.flatMap { $0.map(\.file) }.sorted())
        }
        precondition(issue.links.values.joined().allSatisfy { range.contains($0.target) && SpreadGeometry.page.contains($0.frame) })
        precondition(issue.articles.allSatisfy { article in
            guard let id = article.id else { return false }
            return issue.paperPages?[id] == article.page && range.contains(article.page)
        })
        print(issue.date, issue.pages, issue.sections, issue.articles.count, "articles", issue.links.values.joined().count, "links", Date().timeIntervalSince(start))
        if let candidate = issue.articles.first(where: { $0.note != nil && $0.figure != nil }),
           let id = candidate.id {
            let began = Date()
            var record = FeatureRecord()
            record.candidates = [id]
            record.confirm()
            record.complete(id)
            let draft = FeatureDraft(issue, record: record)
            guard let preview = draft.edition() else { throw CocoaError(.fileReadCorruptFile) }
            precondition(preview.articles.contains { $0.id == id && $0.note != nil })
            draft.markRead()
            guard let printed = draft.edition() else { throw CocoaError(.fileReadCorruptFile) }
            try checkSelection(printed, sample: true)
            try checkReadingTools(printed, source: source)
            precondition(printed.articles.filter { $0.id == id }.count == 1)
            precondition(printed.paperPages?[id] == 3 && printed.articles.first?.id == id)
            precondition(printed.plates[3]?.first?.file == candidate.figure)
            precondition(printed.links.values.joined().allSatisfy { (1...printed.pages).contains($0.target) })
            for page in range { precondition((1...printed.pages).contains(printed.remap(page, from: issue))) }
            for page in 1...printed.pages {
                precondition(range.contains(issue.remap(page, from: printed)))
                let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 0.25)
                try PrintedPages(printed).draw(page, in: ctx)
            }
            precondition(FeatureDraft(issue, record: draft.record).edition()?.articles.map(\.id) == printed.articles.map(\.id))
            print("Verified Featured promotion and restoration", id, Date().timeIntervalSince(began))
        }
        if let records = try? Data(contentsOf: directory.appending(path: "Featured.json")),
           let record = try JSONDecoder().decode([String: FeatureRecord].self, from: records)[issue.date],
           let bound = FeatureDraft(issue, record: record).edition() {
            let boundPages = PrintedPages(bound)
            for page in 1...bound.pages {
                try autoreleasepool {
                    let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 0.6)
                    ctx.setFillColor(CGColor(gray: 1, alpha: 1))
                    ctx.fill(SpreadGeometry.page)
                    try boundPages.draw(page, in: ctx)
                    if page == 1, let picture = ctx.makeImage() {
                        try NSBitmapImageRep(cgImage: picture).representation(using: .png, properties: [:])?
                            .write(to: directory.appending(path: "contents-\(issue.date).png"))
                    }
                }
            }
        }
        let pages = PrintedPages(issue)
        for page in range {
            try autoreleasepool {
                let context = CGContext.canvas(SpreadGeometry.page.size, scale: 0.8)
                context.setFillColor(CGColor(srgbRed: 0.965, green: 0.95, blue: 0.91, alpha: 1))
                context.fill(SpreadGeometry.page)
                try pages.draw(page, in: context)
                guard let image = context.makeImage(),
                      let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
                    throw CocoaError(.fileWriteUnknown)
                }
                try data.write(to: directory.appending(path: "\(issue.date)-\(page).png"))
            }
        }
    }
}

if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--check-typesetting" {
    _ = NSApplication.shared
    try checkTypesetting(URL(filePath: CommandLine.arguments[2]))
} else if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--export-proof" {
    _ = NSApplication.shared
    try ProofComparison(issue: Magazine.load()).export(to: URL(filePath: CommandLine.arguments[2]))
} else if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--export" {
    try exportSpreads(to: URL(filePath: CommandLine.arguments[2]))
} else {
    let app = NSApplication.shared
    let delegate = Application()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
}
