import SwiftUI

private let ink = Color(nsColor: .paperInk)
private let muted = Color(nsColor: .paperMuted)
private let accent = Color(nsColor: .paperAccent)
private let rule = Color(nsColor: .paperLine)
private let paper = Color(red: 0.978, green: 0.968, blue: 0.937)

struct GlossaryPanel: View {
    let store: GlossaryStore
    let books: [Magazine]
    let finish: (GlossaryCitation?) -> Void
    @State private var shelf: GlossaryShelf
    @State private var selected: String?
    @State private var query: String
    @State private var archived: Bool
    @State private var editor: Editor?
    @State private var error: String?
    @FocusState private var focused: Bool

    fileprivate enum Editor: Identifiable {
        case term(GlossaryTerm?)
        case merge(GlossaryTerm)
        case context(GlossaryTerm, GlossaryCitation)
        var id: String {
            switch self {
            case .term(let t): "term-" + (t?.id ?? "")
            case .merge(let t): "merge-" + t.id
            case .context(_, let ref): "note-" + ref.id
            }
        }
    }

    init(store: GlossaryStore, books: [Magazine], term: String?, query: String,
         finish: @escaping (GlossaryCitation?) -> Void) throws {
        self.store = store
        self.books = books
        self.finish = finish
        let data = try GlossaryShelf(store, books: books)
        let pick = term.flatMap { data.byID[$0] }
        let id = pick?.redirect ?? pick?.id ?? data.matches(query).first?.id
        _shelf = State(initialValue: data)
        _selected = State(initialValue: id)
        _archived = State(initialValue: id.flatMap { data.byID[$0]?.archived } ?? false)
        _query = State(initialValue: query)
    }

    private var results: [GlossaryTerm] { shelf.matches(query, archived: archived) }

    private func select(_ id: String) {
        query = ""
        archived = shelf.byID[id]?.archived ?? false
        selected = id
    }

    private func reload(_ id: String?) throws {
        shelf = try GlossaryShelf(store, books: books)
        if let id { select(id) } else { selected = results.first?.id }
        editor = nil
    }

    var body: some View {
        HStack(spacing: 0) {
            sidebar.frame(width: 264)
            rule.frame(width: 1)
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 16) {
                    if let entry = selected.flatMap({ shelf.byID[$0] }) {
                        if entry.archived {
                            Button("恢复词条") { archive(entry) }
                        } else {
                            Button("编辑") { editor = .term(entry) }
                            Button { toggleProtection(entry) } label: {
                                Label(entry.locked ? "已锁定" : "未锁定", systemImage: entry.locked ? "lock.fill" : "lock.open")
                                    .foregroundStyle(entry.locked ? accent : muted)
                            }
                            .help(entry.locked ? "解锁，允许 Agent 在后续整理中修订词条" : "锁定，保留当前词条，不接受 Agent 修改")
                            Menu {
                                Button("合并到其他词条…") { editor = .merge(entry) }
                                Button("归档") { archive(entry) }
                            } label: { Image(systemName: "ellipsis.circle") }
                            .menuIndicator(.hidden).fixedSize().help("更多操作")
                        }
                    }
                    Spacer()
                    Button { finish(nil) } label: { Image(systemName: "xmark").padding(4) }
                        .keyboardShortcut(.cancelAction).help("关闭词典")
                }
                .foregroundStyle(muted).buttonStyle(.plain).padding(.horizontal, 26).frame(height: 56)
                if let entry = selected.flatMap({ shelf.byID[$0] }) {
                    detail(entry).id(entry.id)
                } else {
                    ContentUnavailableView(archived ? "暂无归档" : "没有匹配的词条", systemImage: "character.book.closed")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
        }
        .foregroundStyle(ink).background(paper).tint(accent).environment(\.colorScheme, .light)
        .onAppear { focused = true }
        .sheet(item: $editor) { edit in
            GlossaryEditor(shelf: shelf, store: store, reload: reload, edit: edit, query: query)
        }
        .alert("无法更新词典", isPresented: .init(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("好") { error = nil }
        } message: { Text(error ?? "") }
    }

    private func toggleProtection(_ term: GlossaryTerm) {
        do {
            try store.setLocked(!term.locked, for: term)
            shelf = try GlossaryShelf(store, books: books)
        } catch { self.error = String(describing: error) }
    }

    private func archive(_ term: GlossaryTerm) {
        do {
            if term.archived { try store.restore(term.id) } else { try store.archive(term.id) }
            try reload(term.archived ? term.id : nil)
        } catch { self.error = String(describing: error) }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("词典").font(.system(size: 21, weight: .semibold, design: .serif))
                Spacer()
                Button { editor = .term(nil) } label: { Image(systemName: "plus").padding(4) }
                    .buttonStyle(.plain).help("新增词条").accessibilityLabel("新增词条")
            }.padding(.horizontal, 20).frame(height: 56)
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(muted)
                TextField("搜索名称、别名或缩写", text: $query)
                    .textFieldStyle(.plain).focused($focused)
                    .onSubmit { if let first = results.first { selected = first.id } }
                    .onChange(of: query) { _, value in
                        if !value.isEmpty || selected == nil { selected = results.first?.id }
                    }
                if !query.isEmpty {
                    Button { query = "" } label: { Image(systemName: "xmark.circle.fill").foregroundStyle(muted) }
                        .buttonStyle(.plain)
                }
            }.padding(9).background(.white.opacity(0.65), in: RoundedRectangle(cornerRadius: 7)).padding(.horizontal, 14)
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 2) {
                        ForEach(results) { term in
                            Button { selected = term.id } label: {
                                HStack {
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(term.name).font(.system(size: 14, weight: .medium))
                                        if term.name != term.english {
                                            Text(term.english).font(.system(size: 12, design: .serif)).foregroundStyle(muted)
                                        }
                                    }
                                    Spacer(minLength: 4)
                                    if term.locked { Image(systemName: "lock.fill").font(.caption2).foregroundStyle(muted) }
                                    Text("\(shelf.citations[term.id]?.count ?? 0)").font(.caption.monospacedDigit()).foregroundStyle(muted)
                                }
                                .lineLimit(1).padding(.horizontal, 10).frame(height: 52)
                                .background(selected == term.id ? accent.opacity(0.10) : .clear, in: RoundedRectangle(cornerRadius: 6))
                                .contentShape(Rectangle())
                            }.buttonStyle(.plain).id(term.id)
                        }
                    }.padding(.horizontal, 10)
                }.padding(.vertical, 12)
                .onAppear { if let selected { proxy.scrollTo(selected) } }
                .onChange(of: selected) { _, id in if let id { proxy.scrollTo(id) } }
            }
            rule.frame(height: 1)
            HStack {
                Button(archived ? "全部词条" : "已归档") {
                    archived.toggle()
                    query = ""
                    selected = results.first?.id
                }.buttonStyle(.plain)
                Spacer()
                Text("\(results.count) 个词条")
            }.font(.callout).foregroundStyle(muted).padding(.horizontal, 20).frame(height: 44)
        }.background(ink.opacity(0.035))
    }

    private func detail(_ entry: GlossaryTerm) -> some View {
        let refs = shelf.citations[entry.id] ?? []
        return ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(entry.name).font(.system(size: 29, weight: .semibold, design: .serif))
                    if entry.english != entry.name {
                        Text(entry.english).font(.custom("Georgia-Italic", size: 16)).foregroundStyle(muted)
                    }
                }.textSelection(.enabled)
                Text(entry.definition).font(.custom("Songti SC", size: 17)).lineSpacing(6).textSelection(.enabled)
                if !entry.aliases.isEmpty {
                    Text("别名    " + entry.aliases.joined(separator: "  ·  ")).foregroundStyle(muted).textSelection(.enabled)
                }
                if !entry.related.isEmpty {
                    HStack(alignment: .top, spacing: 14) {
                        Text("关联").foregroundStyle(muted)
                        VStack(alignment: .leading, spacing: 7) {
                            ForEach(entry.related, id: \.self) { id in
                                Button(shelf.byID[id]?.name ?? id) { select(id) }.buttonStyle(.plain).foregroundStyle(accent)
                            }
                        }
                    }
                }
                rule.frame(height: 1).padding(.top, 10)
                Text("相关论文  ·  \(refs.count)").font(.system(size: 13, weight: .medium)).foregroundStyle(muted)
                ForEach(refs) { ref in
                    VStack(alignment: .leading, spacing: 8) {
                        Button { finish(ref) } label: {
                            Text(ref.title).font(.system(size: 16, weight: .semibold, design: .serif))
                                .multilineTextAlignment(.leading).lineSpacing(3)
                        }.buttonStyle(.plain)
                        if let context = ref.context {
                            Text(context).font(.custom("Songti SC", size: 15)).lineSpacing(5).textSelection(.enabled)
                        }
                        HStack {
                            Text("\(ref.date)   ·   \(ref.id)")
                            Spacer()
                            if !entry.archived && ref.revision != nil {
                                Button(ref.context == nil ? "添加本文解释" : "编辑本文解释") { editor = .context(entry, ref) }
                                    .buttonStyle(.plain).foregroundStyle(accent)
                            }
                        }.font(.caption).foregroundStyle(muted)
                    }
                    rule.frame(height: 1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 32).padding(.top, 4).padding(.bottom, 26)
        }
    }
}

private struct GlossaryEditor: View {
    let shelf: GlossaryShelf
    let store: GlossaryStore
    let reload: (String?) throws -> Void
    let edit: GlossaryPanel.Editor
    @State private var draft: GlossaryTerm
    @State private var aliases: String
    @State private var context: String
    @State private var target = ""
    @State private var filter = ""
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    init(shelf: GlossaryShelf, store: GlossaryStore, reload: @escaping (String?) throws -> Void,
         edit: GlossaryPanel.Editor, query: String) {
        self.shelf = shelf
        self.store = store
        self.reload = reload
        self.edit = edit
        var term = GlossaryTerm()
        var text = ""
        switch edit {
        case .term(let original):
            if let original { term = original } else { term.name = query }
        case .merge(let source): term = source
        case .context(let source, let ref): term = source; text = ref.context ?? ""
        }
        _draft = State(initialValue: term)
        _aliases = State(initialValue: term.aliases.joined(separator: "，"))
        _context = State(initialValue: text)
    }

    private func save() {
        do {
            switch edit {
            case .term(let original):
                draft.aliases = aliases.components(separatedBy: CharacterSet(charactersIn: ",，\n"))
                let saved = try store.save(draft, replacing: original)
                try reload(saved.id)
            case .merge:
                try store.merge(draft.id, into: target)
                try reload(target)
            case .context(_, let ref):
                guard let revision = ref.revision else { throw MagazineError("缺少笔记版本。") }
                try store.editContext(context, paper: ref.id, revision: revision, term: draft.id)
                try reload(draft.id)
            }
        } catch { self.error = String(describing: error) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            switch edit {
            case .term(let original):
                Text(original == nil ? "新增词条" : "编辑词条").font(.title2.bold())
                Grid(alignment: .leading, verticalSpacing: 11) {
                    GridRow { Text("常用名"); TextField("例如 OPSD", text: $draft.name) }
                    GridRow { Text("英文全称"); TextField("On-Policy Self-Distillation", text: $draft.english) }
                    GridRow { Text("定义"); TextField("对所有论文通用的解释", text: $draft.definition, axis: .vertical).lineLimit(3...6) }
                    GridRow { Text("别名"); TextField("多个别名用逗号分隔", text: $aliases) }
                    if original == nil {
                        GridRow { Text("标识"); TextField("留空时根据英文全称生成", text: $draft.id) }
                    }
                }
                if !draft.related.isEmpty {
                    ScrollView(.horizontal) {
                        HStack {
                            ForEach(draft.related, id: \.self) { key in
                                Button { draft.related.removeAll { $0 == key } } label: {
                                    Label(shelf.byID[key]?.name ?? key, systemImage: "xmark")
                                }
                            }
                        }
                    }
                }
                picker(merging: false)
                Text("保存后自动锁定词条。解锁后，Agent 可以在后续整理时修订它。").font(.callout).foregroundStyle(muted)
            case .merge(let term):
                Text("将 \(term.name) 合并到…").font(.title2.bold())
                Text("保留目标词条的定义，迁入原词条的别名、关联和论文引用。合并后原标识会指向目标词条，无法撤销。").foregroundStyle(muted)
                picker(merging: true)
                if let destination = shelf.byID[target] {
                    Text(destination.name).bold()
                    Text(destination.definition).lineLimit(5)
                }
            case .context(let term, let ref):
                Text("\(term.name) · 本文解释").font(.title2.bold())
                Text(ref.title).foregroundStyle(muted)
                TextField("只补充这篇论文中独有的用法", text: $context, axis: .vertical).lineLimit(4...9)
                Text("仅修改当前笔记版本。清空后只显示通用定义。").font(.callout).foregroundStyle(muted)
            }
            if let error { Text(error).foregroundStyle(accent).fixedSize(horizontal: false, vertical: true) }
            HStack {
                Spacer()
                Button("取消") { dismiss() }.keyboardShortcut(.cancelAction)
                if case .merge = edit {
                    Button("确认合并", role: .destructive) { save() }.disabled(target.isEmpty)
                } else {
                    Button("保存") { save() }.keyboardShortcut(.defaultAction)
                }
            }
        }.padding(24).frame(width: 530).background(paper).foregroundStyle(ink).tint(accent).environment(\.colorScheme, .light)
    }

    private func picker(merging: Bool) -> some View {
        VStack(spacing: 6) {
            TextField(merging ? "搜索合并目标" : "搜索并勾选关联词条", text: $filter)
            ScrollView {
                LazyVStack(spacing: 2) {
                    ForEach(shelf.matches(filter).filter { $0.id != draft.id }) { term in
                        let chosen = merging ? target == term.id : draft.related.contains(term.id)
                        Button {
                            if merging { target = term.id }
                            else if chosen { draft.related.removeAll { $0 == term.id } }
                            else { draft.related.append(term.id) }
                        } label: {
                            HStack {
                                Image(systemName: merging ? (chosen ? "largecircle.fill.circle" : "circle") :
                                      (chosen ? "checkmark.square.fill" : "square")).foregroundStyle(chosen ? accent : muted)
                                Text(term.name)
                                if term.name != term.english { Text(term.english).foregroundStyle(muted) }
                                Spacer()
                            }.lineLimit(1).padding(5).contentShape(Rectangle())
                        }.buttonStyle(.plain)
                    }
                }
            }.frame(height: merging ? 192 : 116)
        }
    }
}


extension GlossaryPanel {
    static func present(in window: NSWindow, store: GlossaryStore, books: [Magazine], term: String?, query: String,
                        completion: @escaping (GlossaryCitation?) -> Void) throws {
        let size = window.contentLayoutRect.size
        let rect = CGRect(x: 0, y: 0, width: min(886, size.width - 32), height: min(606, size.height - 36))
        let panel = NSPanel(contentRect: rect, styleMask: [.titled, .fullSizeContentView], backing: .buffered, defer: false)
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.title = "词典"
        panel.appearance = NSAppearance(named: .aqua)
        var choice: GlossaryCitation?
        let view = try GlossaryPanel(store: store, books: books, term: term, query: query) { [weak panel, weak window] ref in
            guard let panel else { return }
            choice = ref
            window?.endSheet(panel)
        }
        let host = NSHostingView(rootView: view)
        host.sizingOptions = []
        host.frame = rect
        panel.contentView = host
        window.beginSheet(panel) { _ in completion(choice) }
    }
}
