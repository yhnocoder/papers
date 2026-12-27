import AppKit
import UniformTypeIdentifiers

@MainActor
final class Application: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation {
    private var window: ReaderWindow?
    private var library: Library!
    private var progress: ReadingProgress!
    private var archive: FeatureArchive!
    private var proof: NSWindow?
    private var transfer: Task<Void, Never>?
    private var pendingImport: URL?

    func application(_ application: NSApplication, open urls: [URL]) {
        guard let url = urls.first else { return }
        if window == nil { pendingImport = url } else { open(url) }
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(refreshLibrary(_:)), #selector(chooseIssue(_:)):
            return transfer == nil && (window?.contentView as? Reader)?.editingAvailable == true
        default:
            return true
        }
    }

    @objc func chooseIssue(_ sender: Any?) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.allowedContentTypes = [.json]
        panel.message = "选择 magazine.json 或包含它的文件夹"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        open(url)
    }

    private func open(_ url: URL) {
        receive { [library = library!] reader in
            let issue = try await library.importIssue(url)
            reader.install(issue, open: true)
        }
    }

    @objc func refreshLibrary(_ sender: Any?) {
        receive { [library = library!] reader in
            var first = true
            try await library.synchronize(skipping: reader.revisions) { book in
                reader.install(book, open: first)
                first = false
            }
        }
    }

    private func receive(_ load: @escaping (Reader) async throws -> Void) {
        guard transfer == nil, let reader = window?.contentView as? Reader else { return }
        transfer = Task {
            defer { transfer = nil }
            do {
                try await load(reader)
            } catch {
                if !Task.isCancelled { NSApp.presentError(error) }
            }
        }
    }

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
            library = try Library.configured()
            progress = ReadingProgress(file: library.folder.appending(path: "ReadingProgress.json"))
            archive = FeatureArchive(file: library.folder.appending(path: "Featured.json"))
            let installed = try library.installed()
            let editions = try installed.isEmpty ? Magazine.load().library() : installed
            let initial = editions.first { $0.date == progress.lastIssue } ?? editions[0]
            let issue = try initial.typeset()
            let reader = Reader(issue, editions: [issue], progress: progress, archive: archive)
            reader.glossary = try GlossaryStore(db: LibraryDatabase(library.folder))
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
            let file = NSMenu(title: "文件")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = file
            file.addItem(withTitle: "打开杂志…", action: #selector(chooseIssue(_:)), keyEquivalent: "o").target = self
            file.addItem(withTitle: "刷新书库", action: #selector(refreshLibrary(_:)), keyEquivalent: "r").target = self
            let reading = NSMenu(title: "阅读")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = reading
            let overview = reading.addItem(withTitle: "版面总览", action: #selector(Reader.toggleOverview(_:)), keyEquivalent: "g")
            overview.keyEquivalentModifierMask = []
            overview.target = reader
            reading.addItem(withTitle: "搜索全部刊期…", action: #selector(Reader.findInLibrary(_:)), keyEquivalent: "f").target = reader
            reading.addItem(withTitle: "个人笔记…", action: #selector(Reader.personalNotes(_:)), keyEquivalent: "n").target = reader
            reading.addItem(withTitle: "高亮选区", action: #selector(Reader.markPassage(_:)), keyEquivalent: "H").target = reader
            reading.addItem(withTitle: "添加批注…", action: #selector(Reader.annotatePassage(_:)), keyEquivalent: "M").target = reader
            reading.addItem(withTitle: "词典…", action: #selector(Reader.openGlossary(_:)), keyEquivalent: "d").target = reader
            reading.addItem(withTitle: "前往页码…", action: #selector(Reader.promptForPage(_:)), keyEquivalent: "g").target = reader
            reading.addItem(withTitle: "选稿条", action: #selector(Reader.toggleFeatureTray(_:)), keyEquivalent: "").target = reader
            let back = reading.addItem(withTitle: "返回上次阅读位置", action: #selector(Reader.goBack(_:)), keyEquivalent: "\u{8}")
            back.keyEquivalentModifierMask = []
            back.target = reader
            let edit = NSMenu(title: "编辑")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = edit
            edit.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
            edit.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
            edit.addItem(.separator())
            edit.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
            edit.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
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
            NSApp.activate(ignoringOtherApps: true)
            if let url = pendingImport {
                open(url)
                pendingImport = nil
            } else if let argument = CommandLine.arguments.dropFirst().first, !argument.hasPrefix("-") {
                open(URL(filePath: argument))
            }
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
        transfer?.cancel()
        progress?.flush()
        archive?.flush()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
func drawOverviewReference(_ issue: Magazine, frame: Frame, paper: CGImage, in ctx: CGContext) throws {
    let rect = OverviewLayout.frame(for: frame.geometry)
    let layout = OverviewLayout(issue: issue, size: rect.size, resume: frame.page)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
    ctx.saveGState()
    defer {
        ctx.restoreGState()
        NSGraphicsContext.restoreGraphicsState()
    }
    ctx.translateBy(x: rect.minX, y: rect.minY)
    let factor = layout.scale / frame.geometry.zoom
    ctx.paint(paper, at: CGRect(x: layout.indexWidth - frame.geometry.origin.x*factor, y: -frame.geometry.origin.y*factor,
                                width: frame.size.width*factor, height: frame.size.height*factor))
    layout.drawSheet(in: ctx)
    let index = IssueIndex(editions: [issue], reading: issue.date)
    index.fit(width: layout.indexWidth, height: rect.height)
    ctx.saveGState()
    ctx.translateBy(x: index.frame.minX, y: index.frame.minY)
    index.displayIgnoringOpacity(index.bounds, in: NSGraphicsContext(cgContext: ctx, flipped: true))
    ctx.restoreGState()
    func draw(_ item: OverviewLayout.Item, active: Bool, selected: Bool = false) {
        ctx.saveGState()
        ctx.translateBy(x: item.frame.minX, y: item.frame.minY)
        item.draw(in: ctx, current: active, selected: selected, hover: false)
        ctx.restoreGState()
    }
    guard let first = layout.leaves.first else { return }
    for item in layout.header + layout.foot(of: 0) { draw(item, active: item.destination == .section(first.section)) }
    let row = layout.previewRow(on: 0)
    if let row, let story = layout.items[row].story {
        ctx.saveGState()
        ctx.translateBy(x: layout.previewFrame.minX, y: layout.previewFrame.minY)
        let picture = try story.plate.map { try image(issue.resource($0.file), limit: 1728) }
        OverviewPreview(story, size: layout.previewFrame.size).draw(in: ctx, image: picture)
        ctx.restoreGState()
    }
    ctx.clip(to: layout.scrollFrame)
    ctx.translateBy(x: layout.scrollFrame.minX, y: layout.scrollFrame.minY)
    for i in first.rows { draw(layout.items[i], active: i == layout.current, selected: i == row) }
}

@MainActor
func exportSpreads(to folder: URL) throws {
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let issue = try Magazine.load()
    let press = try Press(pages: PrintedPages(issue), count: issue.pages)
    func export(_ frame: Frame, named name: String) throws {
        let overview = name == "Overview"
        let scene = try overview ? press.spread(frame).backdrop : press.draw(frame)
        let context = CGContext.canvas(frame.size, scale: frame.scale)
        context.paint(scene, at: CGRect(origin: .zero, size: frame.size))
        _ = Navigation(issue: issue, page: frame.page, size: frame.size, showingContents: overview).controls(in: context)
        if overview { try drawOverviewReference(issue, frame: frame, paper: press.endpaper(frame), in: context) }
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
func checkTypesetting(_ directory: URL, issues: [Magazine]) throws {
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    for baseline in issues {
        let start = Date()
        let issue = try baseline.typeset()
        guard issue.publication != nil else { continue }
        try checkSelection(issue)
        let range = 1...issue.pages
        precondition(issue.pages.isMultiple(of: 2))
        guard let source = issue.source else { throw CocoaError(.fileReadCorruptFile) }
        try checkReadingTools(issue, source: source)
        let ids = source.papers.filter { $0.tier != "out" }.map { $0.id }
        let figures = source.papers.flatMap { $0.figures.keys }
        precondition(Set(figures) == Set(issue.plates.values.joined().map(\.file)))
        precondition(Set(ids) == Set(issue.paperPages?.keys.map { $0 } ?? []))
        precondition(source.papers.filter { $0.tier == "interested" }.count == issue.interestedCount)
        precondition(source.papers.filter { $0.tier == "skim" }.count == issue.skimCount)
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
        let candidates = source.papers.filter { $0.tier == "interested" && !$0.figures.isEmpty }
        if let candidate = candidates.max(by: { $0.figures.count < $1.figures.count }) {
            let id = candidate.id
            let began = Date()
            var record = FeatureRecord()
            record.candidates = [id]
            record.confirm()
            record.complete(id)
            let draft = FeatureDraft(issue, record: record)
            guard let preview = draft.edition() else { throw CocoaError(.fileReadCorruptFile) }
            precondition(preview.articles.filter { $0.id == id }.count == 1 && preview.articles.first?.id == id)
            draft.markRead()
            guard let printed = draft.edition() else { throw CocoaError(.fileReadCorruptFile) }
            try checkSelection(printed, sample: true)
            try checkReadingTools(printed, source: source)
            precondition(printed.articles.filter { $0.id == id }.count == 1)
            precondition(printed.paperPages?[id] == 3 && printed.articles.first?.id == id)
            guard let pages = printed.featuredPages[id] else { throw CocoaError(.fileReadCorruptFile) }
            let shown = pages.flatMap { printed.plates[$0] ?? [] }.map(\.file)
            precondition(Set(candidate.figures.keys) == Set(shown))
            func sourceLinks(_ issue: Magazine) -> Set<URL> {
                guard let publication = issue.publication as? TypesetPages else { return [] }
                return Set(publication.targets.values.joined().compactMap { target in
                    guard case .paper(let url) = target.action, url.path.contains(candidate.reference) else { return nil }
                    return url
                })
            }
            let links = sourceLinks(issue)
            precondition(links == sourceLinks(printed))
            print("Verified Featured content", id, shown.count, "figures", links.count, "source links")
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
            if bound.interestedCount == 0, let guide = source.guides["interested"] ?? nil, !guide.isEmpty {
                guard let page = bound.sections["Interested"] else { throw MagazineError("精选后缺少 Interested 导读") }
                let next = bound.sections.values.filter { $0 > page }.min() ?? bound.pages
                let links = Set((page..<next).flatMap { bound.links[$0] ?? [] }.map(\.target))
                let mentioned = source.papers.filter { guide.contains("[[@\($0.reference)|") }
                precondition(mentioned.allSatisfy { paper in
                    guard let target = bound.paperPages?[paper.id] else { return false }
                    return links.contains(target)
                })
                print("Verified original guide at", page, "with", mentioned.count, "destinations after promoting", bound.featuredCount)
            }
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

if CommandLine.arguments.count >= 3, CommandLine.arguments[1] == "--check-typesetting" {
    _ = NSApplication.shared
    do {
        let destination = URL(filePath: CommandLine.arguments[2])
        let library = Library(folder: destination.appending(path: "Library"))
        let args = CommandLine.arguments.dropFirst(3)
        for argument in args where argument != "--offline" {
            if let url = URL(string: argument), ["http", "https"].contains(url.scheme) {
                let remote = Library(folder: library.folder, server: url)
                try await remote.synchronize { print("Downloaded", $0.date) }
            } else {
                _ = try await library.importIssue(URL(filePath: argument))
            }
        }
        let issues = try args.isEmpty ? Magazine.load().library() : library.installed()
        guard !issues.isEmpty else { throw MagazineError("没有可读取的本地刊期。") }
        try checkTypesetting(destination, issues: issues)
    } catch {
        FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
        exit(1)
    }
} else if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--export-proof" {
    _ = NSApplication.shared
    try ProofComparison(issue: Magazine.load()).export(to: URL(filePath: CommandLine.arguments[2]))
} else if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--export" {
    _ = NSApplication.shared
    try exportSpreads(to: URL(filePath: CommandLine.arguments[2]))
} else {
    let app = NSApplication.shared
    let delegate = Application()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
}
