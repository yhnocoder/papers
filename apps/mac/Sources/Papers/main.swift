import AppKit
import UniformTypeIdentifiers

@MainActor
final class Application: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation {
    private var window: ReaderWindow?
    private var notebook: Notebook?
    private var library: Library!
    private var progress: ReadingProgress!
    private var archive: FeatureArchive!
    private var proof: NSWindow?
    private var transfer: Task<Void, Never>?
    private var pendingImport: URL?

    func application(_ application: NSApplication, open urls: [URL]) {
        guard let url = urls.first else { return }
        if !(window?.contentView is Reader) { pendingImport = url } else { open(url) }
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
        Task { await launch() }
    }

    private func launch() async {
        do {
            library = try Library.configured()
            let db = try LibraryDatabase(library.folder)
            progress = try ReadingProgress(db)
            archive = try FeatureArchive(db)
            let installed = try library.installed()
            let editions = try installed.isEmpty ? Magazine.load().library() : installed
            let initial = editions.first { $0.date == progress.lastIssue } ?? editions[0]
            let cache = library.paginationFolder
            Overview.prepareInk()
            let studio = Studio()
            let preview = OpeningBook(frame: .zero)
            let cover = initial.source.map { progress.opensAtCover($0) } == true && archive[initial.date].completed.isEmpty
            let pagination = Task.detached(priority: .userInitiated) {
                try initial.typeset(cache: cache) {
                    Task { @MainActor in preview.prepare(studio, date: initial.date, cover: cover) }
                }
            }
            let screen = NSScreen.main?.visibleFrame ?? CGRect(x: 0, y: 0, width: 1512, height: 982)
            let size = CGSize(width: min(1600, screen.width - 32), height: min(1030, screen.height - 32))
            let frame = CGRect(x: screen.midX - size.width / 2, y: screen.midY - size.height / 2,
                               width: size.width, height: size.height)
            let window = ReaderWindow(contentRect: frame,
                styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                backing: .buffered, defer: false)
            self.window = window
            window.minSize = CGSize(width: 760, height: 520)
            window.title = "Papers · \(initial.date)"
            window.configureTitlebar()
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: .darkAqua)
            window.backgroundColor = NSColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1)
            window.contentView = preview
            let issue = try await pagination.value
            preview.finishPreview()
            let notebook = Notebook(db: db)
            self.notebook = notebook
            let reader = Reader(issue, editions: [issue], progress: progress, notebook: notebook, archive: archive,
                                studio: studio, preview: preview.visible ? preview : nil)
            reader.glossary = GlossaryStore(db: db)
            window.contentView = reader
            window.delegate = reader
            if window.isVisible { window.makeFirstResponder(reader) }
            let menu = NSMenu()
            let app = NSMenu(title: "Papers")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = app
            app.addItem(withTitle: "设置…", action: #selector(Reader.showReadingSettings(_:)), keyEquivalent: ",").target = reader
            app.addItem(.separator())
            app.addItem(withTitle: "隐藏 Papers", action: #selector(NSApplication.hide(_:)), keyEquivalent: "")
            app.addItem(withTitle: "退出 Papers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            let file = NSMenu(title: "文件")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = file
            file.addItem(withTitle: "打开杂志…", action: #selector(chooseIssue(_:)), keyEquivalent: "").target = self
            file.addItem(withTitle: "刷新书库", action: #selector(refreshLibrary(_:)), keyEquivalent: "r").target = self
            let reading = NSMenu(title: "阅读")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = reading
            let overview = reading.addItem(withTitle: "版面总览", action: #selector(Reader.toggleOverview(_:)), keyEquivalent: "g")
            overview.keyEquivalentModifierMask = []
            overview.target = reader
            reading.addItem(withTitle: "搜索全部刊期…", action: #selector(Reader.findInLibrary(_:)), keyEquivalent: "f").target = reader
            reading.addItem(withTitle: "个人笔记…", action: #selector(Reader.personalNotes(_:)), keyEquivalent: "n").target = reader
            reading.addItem(withTitle: "高亮选区", action: #selector(Reader.markPassage(_:)), keyEquivalent: "").target = reader
            reading.addItem(withTitle: "添加批注…", action: #selector(Reader.annotatePassage(_:)), keyEquivalent: "").target = reader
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
            edit.addItem(withTitle: "复制 Markdown", action: #selector(Reader.copyMarkdown(_:)), keyEquivalent: "c")
                .keyEquivalentModifierMask = [.command, .shift]
            edit.addItem(withTitle: "全选", action: #selector(Reader.selectAll(_:)), keyEquivalent: "a")
            let picture = NSMenu(title: "图片")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = picture
            picture.addItem(withTitle: "放大", action: #selector(Reader.zoomIn(_:)), keyEquivalent: "+")
            picture.addItem(withTitle: "缩小", action: #selector(Reader.zoomOut(_:)), keyEquivalent: "-")
            picture.addItem(withTitle: "适合窗口", action: #selector(Reader.resetZoom(_:)), keyEquivalent: "0")
            let view = NSMenu(title: "窗口")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = view
            view.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
            view.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "")
            view.addItem(withTitle: "进入全屏", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "").target = window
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
                        var book = try await Task.detached(priority: .utility) { try other.typeset(cache: cache) }.value
                        while other.source != nil && book.spacedParagraphs != UserDefaults.standard.bool(forKey: "spacedParagraphs") {
                            book = try await Task.detached(priority: .utility) { try other.typeset(cache: cache) }.value
                        }
                        reader?.addEdition(book)
                    } catch { NSLog("Could not load %@: %@", other.date, String(describing: error)) }
                }
            }
        } catch {
            NSAlert(error: error).runModal()
            NSApp.terminate(nil)
        }
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        notebook?.flush() == false ? .terminateCancel : .terminateNow
    }

    func applicationWillTerminate(_ notification: Notification) {
        transfer?.cancel()
        progress?.flush()
        archive?.flush()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
func drawOverviewReference(_ issue: Magazine, frame: Frame, in ctx: CGContext) {
    let view = Overview(issue: issue, focus: frame.page, geometry: frame.geometry, row: nil, editions: [issue])
    ctx.saveGState()
    ctx.translateBy(x: view.frame.minX, y: view.frame.minY)
    ctx.addPath(PaperStack.outline(view.bounds))
    ctx.clip()
    view.layoutSubtreeIfNeeded()
    view.displayIgnoringOpacity(view.bounds, in: NSGraphicsContext(cgContext: ctx, flipped: true))
    ctx.restoreGState()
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
        if overview { drawOverviewReference(issue, frame: frame, in: context) }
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
func checkReflow(_ issue: Magazine) throws {
    let other = try issue.typeset(spaced: !issue.spacedParagraphs)
    guard let pages = other.publication as? TypesetPages else { throw CocoaError(.fileReadCorruptFile) }
    precondition(!pages.restoredPagination)
    let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: folder) }
    let db = try LibraryDatabase(folder)
    let progress = try ReadingProgress(db)
    var moved = 0
    for page in 1...issue.pages {
        guard let anchor = issue.readingAnchors[page]?.first, let digest = anchor.digest else { continue }
        let target = other.remap(page, from: issue)
        guard pages.readingRuns(on: target).contains(where: { run in
            run.frames[0].minX < 728 && run.mapping.digest == digest &&
            run.mapping.spans(run.visible).contains { $0.start <= anchor.offset && anchor.offset < $0.end }
        }) else { throw MagazineError("Reflow lost \(anchor) on \(page) → \(target)") }
        guard page != target else { continue }
        moved += 1
        progress.remember(ReadingPath(issue, at: page))
        progress.flush()
        let saved = try ReadingProgress(db)
        var path = saved.restore(primary: other, editions: [other])
        precondition(path.focus == target)
        saved.remember(path)
        saved.flush()
        let reopened = try ReadingProgress(db)
        path.replaceIssue(issue, replacing: other, restored: reopened.relocate(path.focus, from: other, to: issue))
        precondition(path.focus == page)
    }
    print("Verified reflow", issue.date, issue.pages, other.pages, moved, "relocated pages")
}

@MainActor
func checkPagination(_ baseline: Magazine, folder: URL) throws -> Magazine {
    let fresh = try baseline.typeset(cache: folder)
    let issue = try baseline.typeset(cache: folder)
    guard let initial = fresh.publication as? TypesetPages, let cached = issue.publication as? TypesetPages,
          !initial.restoredPagination, cached.restoredPagination else { throw MagazineError("未能恢复分页") }
    precondition(fresh.pages == issue.pages && fresh.paperPages == issue.paperPages && fresh.sections == issue.sections)
    precondition(fresh.readingAnchors == issue.readingAnchors && fresh.featuredPages == issue.featuredPages)
    for page in (1...issue.pages).reversed() {
        try autoreleasepool {
            func pixels(_ pages: TypesetPages) throws -> Data {
                let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 0.5)
                try pages.draw(page, in: ctx)
                return Data(bytes: ctx.data!, count: ctx.bytesPerRow * ctx.height)
            }
            guard try pixels(initial) == pixels(cached) else { throw MagazineError("第 \(page) 页缓存绘制不一致") }
            let original = initial.targets(on: page)
            let restored = cached.targets(on: page)
            precondition(original.elementsEqual(restored) { $0.frame == $1.frame && $0.action == $1.action })
        }
    }
    let spread = issue.spread(issue.pages / 2)
    let frame = Frame(size: CGSize(width: 1512, height: 982), scale: 2, page: spread, presentation: .window(buttonBottom: 28))
    let press = try Press(pages: PrintedPages(issue), count: issue.pages)
    let regular = try press.spread(frame)
    var paper: CGImage?
    let staged = try press.spread(frame) { paper = $0.image }
    guard let paper, let plain = paper.dataProvider?.data, let expected = regular.image.dataProvider?.data,
          let actual = staged.image.dataProvider?.data, CFEqual(actual, expected), !CFEqual(plain, actual)
    else { throw MagazineError("显墨前后的跨页不一致") }
    let files = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
    guard let file = files.first, files.count == 1 else { throw MagazineError("缺少分页文件") }
    var input = issue
    input.source?.papers.removeLast()
    guard let changed = PaginationCache(folder: folder, book: input, originals: [:]) else { throw CocoaError(.fileReadCorruptFile) }
    precondition(changed.load() == nil)
    var data = try Data(contentsOf: file)
    data[data.count - 1] ^= 1
    try data.write(to: file)
    let recovered = try baseline.typeset(cache: folder)
    precondition((recovered.publication as? TypesetPages)?.restoredPagination == false)
    precondition(recovered.readingAnchors == issue.readingAnchors)
    print("Verified page cache", issue.date, issue.pages, "pages", data.count, "bytes")
    return issue
}

@MainActor
func checkTypesetting(_ directory: URL, issues: [Magazine]) throws {
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    for baseline in issues {
        let start = Date()
        guard baseline.source != nil else { continue }
        let cache = directory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: cache) }
        let issue = try checkPagination(baseline, folder: cache)
        try checkReflow(issue)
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
            precondition((printed.publication as? TypesetPages)?.restoredPagination == true)
            try checkSelection(printed, sample: true)
            try checkReadingTools(printed, source: source)
            precondition(printed.articles.filter { $0.id == id }.count == 1)
            precondition(printed.paperPages?[id] == 3 && printed.articles.first?.id == id)
            guard let pages = printed.featuredPages[id] else { throw CocoaError(.fileReadCorruptFile) }
            let shown = pages.flatMap { printed.plates[$0] ?? [] }.map(\.file)
            precondition(Set(candidate.figures.keys) == Set(shown))
            func sourceLinks(_ issue: Magazine) -> Set<URL> {
                guard let publication = issue.publication as? TypesetPages else { return [] }
                return Set((1...issue.pages).flatMap(publication.targets(on:)).compactMap { target in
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
        if let json = try LibraryDatabase(directory).rows("SELECT record FROM feature_selections WHERE day=?", [issue.date]).first?["record"],
           let record = try? JSONDecoder().decode(FeatureRecord.self, from: Data(json.utf8)),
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
    Task.detached(priority: .userInitiated) { _ = TypesetFonts.shared }
    let app = NSApplication.shared
    let delegate = Application()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
}
