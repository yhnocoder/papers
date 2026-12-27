import SwiftUI
import MarkdownCore

private enum Marker: String, CaseIterable {
    case wheat = "麦黄", mint = "青绿", rose = "珊瑚"

    var ink: NSColor {
        switch self {
        case .wheat: NSColor(srgbRed: 1, green: 0.76, blue: 0.17, alpha: 1)
        case .mint: NSColor(srgbRed: 0.29, green: 0.77, blue: 0.63, alpha: 1)
        case .rose: NSColor(srgbRed: 1, green: 0.49, blue: 0.40, alpha: 1)
        }
    }
}

@Observable @MainActor
private final class Clipping: Identifiable {
    let passage: ReadingSelection.Passage
    var marker: Marker?
    var comment = ""
    var annotated: Bool { !comment.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    init(passage: ReadingSelection.Passage) {
        self.passage = passage
    }
}

@Observable @MainActor
private final class Journal: Identifiable {
    let title: String
    let date: String
    var body = ""
    var clips = [Clipping]()
    var empty: Bool { clips.isEmpty && body.isEmpty }

    func update(_ clip: Clipping) {
        if clip.marker == nil && !clip.annotated {
            clips.removeAll { $0 === clip }
        } else if !clips.contains(where: { $0 === clip }) {
            clips.append(clip)
        }
    }

    init(_ title: String, day: String) {
        self.title = title
        date = day.replacingOccurrences(of: "-", with: "  /  ")
    }
}

private struct Brushstroke: Shape {
    func path(in rect: CGRect) -> Path {
        var p = Path()
        let points: [(CGFloat,CGFloat)] = [(0.05,0.12),(0.92,0.01),(1,0.1),(0.97,0.95),(0.15,1),(0,0.87)]
        for (i, point) in points.enumerated() {
            let a = CGPoint(x: rect.minX + point.0 * rect.width, y: rect.minY + point.1 * rect.height)
            if i == 0 { p.move(to: a) } else { p.addLine(to: a) }
        }
        p.closeSubpath()
        return p
    }
}

private struct Pens: View {
    @State private var hovered: Marker?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let selected: Marker?
    let choose: (Marker) -> Void

    var body: some View {
        HStack(spacing: 6) {
            ForEach(Marker.allCases, id: \.self) { pen in
                Button { choose(pen) } label: {
                    Brushstroke().fill(Color(nsColor: pen.ink).opacity(0.76))
                        .overlay(Brushstroke().stroke(Color(nsColor: pen.ink), lineWidth: 0.8))
                        .overlay {
                            if pen == selected { Image(systemName: "checkmark").font(.system(size: 10, weight: .bold)) }
                        }
                        .frame(width: 24, height: 13)
                        .overlay(Brushstroke().stroke(.black.opacity(hovered == pen ? 0.45 : 0), lineWidth: 1))
                        .scaleEffect(hovered == pen ? 1.12 : 1)
                        .offset(y: hovered == pen ? -2 : 0)
                        .shadow(color: .black.opacity(hovered == pen ? 0.23 : 0), radius: 1.5, y: 2)
                        .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: hovered)
                        .frame(height: 24).contentShape(Rectangle())
                }.onHover { inside in
                    if inside { hovered = pen }
                    else if hovered == pen { hovered = nil }
                }.pointerStyle(.link)
                .accessibilityAddTraits(selected == pen ? .isSelected : [])
                .accessibilityLabel("\(pen.rawValue)高亮").help("\(pen.rawValue)高亮")
            }
        }.buttonStyle(.plain)
    }
}

private struct AnnotationButton: ButtonStyle {
    let selected: Bool
    @State private var hovered = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(Color(nsColor: hovered || selected || configuration.isPressed ? .paperAccent : .paperInk))
            .underline(hovered || configuration.isPressed)
            .scaleEffect(configuration.isPressed ? 0.94 : 1)
            .onHover { hovered = $0 }
            .pointerStyle(.link)
            .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

private struct PassageTools: View {
    let annotated: Bool
    let current: Marker?
    let mark: (Marker) -> Void
    let annotate: () -> Void
    let remove: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Pens(selected: current, choose: mark)
            Color(nsColor: .paperLine).frame(width: 1, height: 19)
            Button(action: annotate) {
                HStack(spacing: 4) {
                    Image(systemName: annotated ? "pencil.circle.fill" : "pencil")
                    Text("批注").font(.custom("Songti SC Bold", size: 14))
                }.fixedSize().frame(height: 28).contentShape(Rectangle())
            }.buttonStyle(AnnotationButton(selected: annotated))
            if current != nil {
                Button(action: remove) { Image(systemName: "trash").frame(width: 22, height: 28).contentShape(Rectangle()) }
                    .buttonStyle(AnnotationButton(selected: false))
                    .accessibilityLabel("移除标记").help("移除高亮及批注")
            }
        }.foregroundStyle(Color(nsColor: .paperInk)).buttonStyle(.plain)
            .padding(.horizontal, 15).frame(height: 41)
            .background(Color(red: 1, green: 0.98, blue: 0.92).opacity(0.46), in: Capsule())
            .glassEffect(.regular, in: Capsule())
            .environment(\.colorScheme, .light)
    }
}

private struct NoteSheet: View {
    let journals: [Journal]
    @State var journal: Journal
    @State var editing: Clipping?
    @State private var preview = false
    let close: () -> Void
    let redraw: () -> Void
    private let ink = Color(nsColor: .paperInk)
    private let muted = Color(nsColor: .paperMuted)
    private let accent = Color(nsColor: .paperAccent)
    private let line = Color(red: 0.43, green: 0.32, blue: 0.18).opacity(0.33)

    var body: some View {
        @Bindable var page = journal
        GeometryReader { proxy in
            let compact = proxy.size.height < 535
            VStack(alignment: .leading, spacing: compact ? 10 : 15) {
                HStack(spacing: 8) {
                    if editing != nil {
                        Button("‹  笔记") { editing = nil }.buttonStyle(AnnotationButton(selected: false))
                        Text("批注").foregroundStyle(accent).accessibilityAddTraits(.isSelected)
                    } else {
                        Text("个人笔记").tracking(2).foregroundStyle(accent)
                    }
                    Spacer()
                    Text(journal.date).font(.custom("Georgia", size: 13)).foregroundStyle(muted)
                }.font(.custom("Songti SC Bold", size: 15)).padding(.leading, 40)
                line.frame(height: 0.7)
                if journals.count > 1 && editing == nil {
                    Menu {
                        ForEach(journals) { item in Button(item.title) { journal = item } }
                    } label: {
                        HStack {
                            heading(compact)
                            Spacer(minLength: 5)
                            Image(systemName: "chevron.down").font(.caption)
                        }.contentShape(Rectangle())
                    }.menuStyle(.borderlessButton).menuIndicator(.hidden)
                } else { heading(compact) }
                if let editing {
                    quote(editing, lines: compact ? 3 : 5)
                    Pens(selected: editing.marker) { pen in
                        editing.marker = editing.marker == pen ? nil : pen
                        journal.update(editing)
                        redraw()
                    }
                    pad(comment(for: editing), hint: "写下对这段话的想法…").id(editing.id)
                } else {
                    pad($page.body, hint: "写下自己的想法…").id(page.id).frame(minHeight: 60)
                    if !journal.clips.isEmpty {
                        HStack(spacing: 10) {
                            Text("摘录与批注").tracking(1)
                            Text("\(journal.clips.count)").font(.custom("Georgia", size: 13))
                            line.frame(height: 0.7)
                        }.font(.custom("Songti SC Bold", size: 14)).foregroundStyle(muted)
                        ScrollView {
                            VStack(alignment: .leading, spacing: 16) {
                                ForEach(journal.clips) { clip in
                                    Button { editing = clip } label: {
                                        VStack(alignment: .leading, spacing: 5) {
                                            quote(clip, lines: compact ? 2 : 3)
                                            if clip.annotated {
                                                Text(ReadingRun.plain(MarkdownDocument(clip.comment))).font(.custom("Kaiti SC", size: 17))
                                                    .foregroundStyle(Color(red: 0.1, green: 0.21, blue: 0.31))
                                                    .lineSpacing(4).lineLimit(3)
                                            }
                                        }.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                                    }.help("查看或修改批注")
                                }
                            }.padding(.leading, 29).padding(.bottom, 22)
                        }.frame(height: max(73, floor(proxy.size.height * (compact ? 0.235 : 0.34))))
                            .mask(LinearGradient(stops: [.init(color: .black, location: 0.90), .init(color: .clear, location: 1)],
                                                 startPoint: .top, endPoint: .bottom))
                            .padding(.leading, -29)
                    }
                }
                line.frame(height: 0.7)
                HStack {
                    Button(preview ? "继续编辑" : "预览 Markdown") { preview.toggle() }
                        .font(.custom("Songti SC Bold", size: 14)).foregroundStyle(muted)
                        .disabled((editing?.comment ?? journal.body).isEmpty)
                    Spacer()
                }
            }.buttonStyle(.plain).padding(.top, compact ? 19 : 25).padding(.bottom, compact ? 14 : 22)
                .padding(.leading, 48).padding(.trailing, compact ? 21 : 30)
                .foregroundStyle(ink).tint(accent).environment(\.colorScheme, .light)
                .onChange(of: editing?.id) { preview = false }
                .onChange(of: journal.id) { preview = false }
                .onExitCommand(perform: close)
        }
    }

    private func comment(for clip: Clipping) -> Binding<String> {
        Binding(get: { clip.comment }, set: { value in
            let annotated = clip.annotated
            clip.comment = value
            guard annotated != clip.annotated else { return }
            journal.update(clip)
            redraw()
        })
    }

    @ViewBuilder private func pad(_ text: Binding<String>, hint: String) -> some View {
        if preview {
            ScrollView { NotePreview(source: text.wrappedValue) }
        } else {
            GeometryReader { space in
                WritingPad(text: text, hint: hint).frame(height: WritingPad.ruledHeight(space.size.height))
            }
        }
    }

    private func heading(_ compact: Bool) -> some View {
        Text(journal.title).font(.custom("Songti SC Bold", size: compact ? 17 : 21)).lineSpacing(3).lineLimit(3)
            .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
    }

    private func quote(_ clip: Clipping, lines: Int) -> some View {
        Text(clip.passage.quote).font(.custom("Songti SC", size: 15)).lineSpacing(4)
            .lineLimit(lines).multilineTextAlignment(.leading).foregroundStyle(ink.opacity(0.85))
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay(alignment: .topLeading) {
                if let marker = clip.marker {
                    Brushstroke().fill(Color(nsColor: marker.ink).opacity(0.74))
                        .frame(width: 18, height: 9).rotationEffect(.degrees(-5)).offset(x: -29, y: 5)
                }
            }
    }
}

@MainActor
final class ReadingNotes: NSView {
    private struct Key: Hashable {
        let day: String
        let paper: String?
        let revision: String?
    }

    private var journals = [Key: Journal]()
    private var marks = [(clip: Clipping, rects: [CGRect])]()
    private var tools: NSView?
    private var sheet: Notepaper?
    private var onLeft = false
    private var ink = Marker.wheat
    private var spread: ReadingSelection?
    private var issue: Magazine?
    var onChange: (() -> Void)?
    var clearSelection: (() -> Void)?
    var editing: Bool { sheet != nil }
    var showingTools: Bool { tools != nil }
    override var isFlipped: Bool { true }

    override func hitTest(_ point: NSPoint) -> NSView? {
        let hit = super.hitTest(point)
        return hit === self ? nil : hit
    }

    func display(_ selection: ReadingSelection?, in issue: Magazine) {
        spread = selection
        self.issue = issue
        refresh()
    }

    private func journal(_ paper: String?) -> Journal {
        let source = paper.flatMap { id in issue?.source?.papers.first { $0.id == id } }
        let key = Key(day: issue?.date ?? "", paper: paper, revision: source?.revision ?? issue?.revision)
        if let existing = journals[key] { return existing }
        let entry = Journal(source?.title ?? "本期笔记", day: key.day)
        journals[key] = entry
        return entry
    }

    private func refresh() {
        marks.removeAll()
        if let spread {
            let ids = Set(spread.areas.map { Optional($0.id) } + [nil])
            for id in ids {
                for clip in journal(id).clips {
                    let boxes = spread.rects(for: clip.passage)
                    if !boxes.isEmpty { marks.append((clip, boxes)) }
                }
            }
        }
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext, let reader = superview as? Reader else { return }
        let geo = reader.geometry
        for (clip, rects) in marks {
            for rect in rects where rect.width > 0 {
                let box = geo.rect(rect, side: 0).insetBy(dx: -1.2, dy: 1.0)
                let slant = min(box.width/5, box.height * 0.17)
                let l = box.minX, r = box.maxX, t = box.minY, b = box.maxY
                if let mark = clip.marker?.ink {
                    ctx.setFillColor(mark.withAlphaComponent(0.31).cgColor)
                    ctx.move(to: CGPoint(x: l+slant, y: t))
                    ctx.addQuadCurve(to: CGPoint(x: r, y: t+0.45), control: CGPoint(x: box.midX, y: t-1.2))
                    ctx.addLine(to: CGPoint(x: r-slant, y: b))
                    ctx.addQuadCurve(to: CGPoint(x: l, y: b-0.3), control: CGPoint(x: box.midX, y: b+0.8))
                    ctx.fillPath()
                    ctx.setStrokeColor(mark.withAlphaComponent(0.4).cgColor)
                    ctx.setLineWidth(1.5)
                    ctx.move(to: CGPoint(x: l+slant, y: t))
                    ctx.addLine(to: CGPoint(x: l, y: b))
                    ctx.move(to: CGPoint(x: r, y: t))
                    ctx.addLine(to: CGPoint(x: r-slant, y: b))
                    ctx.strokePath()
                }
                if clip.annotated {
                    let line = clip.marker?.ink.blended(withFraction: 0.25, of: .black) ?? .paperMuted
                    ctx.setStrokeColor(line.cgColor)
                    ctx.setLineWidth(1.2)
                    ctx.move(to: CGPoint(x: l, y: b))
                    ctx.addQuadCurve(to: CGPoint(x: r, y: b-0.3), control: CGPoint(x: box.midX, y: b+0.8))
                    ctx.strokePath()
                }
            }
        }
    }

    func fit() {
        if let sheet {
            let w = min(498, bounds.width * 0.415)
            let h = min(666, bounds.height - 94)
            let x = onLeft ? max(22, bounds.midX - 0.25 * bounds.width - w/2) : bounds.midX + 0.25 * bounds.width - w/2
            sheet.place(CGRect(x: round(x), y: round((bounds.height - h) / 2), width: floor(w), height: floor(h)))
        }
        needsDisplay = true
    }

    func hideTools() {
        tools?.removeFromSuperview()
        tools = nil
    }

    func containsPaper(_ event: NSEvent) -> Bool {
        guard let sheet else { return false }
        return sheet.content.frame.contains(sheet.convert(event.locationInWindow, from: nil))
    }

    func close() {
        hideTools()
        guard let sheet else { return }
        self.sheet = nil
        window?.makeFirstResponder(superview)
        onChange?()
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            sheet.removeFromSuperview()
            return
        }
        sheet.dismiss()
    }

    private func attach(_ view: NSView) {
        addSubview(view)
        view.wantsLayer = true
        if view === tools { view.clipsToBounds = false }
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0
        fade.toValue = 1
        fade.duration = 0.13
        view.layer?.add(fade, forKey: "fade")
        if view === sheet {
            let land = CABasicAnimation(keyPath: "transform.scale")
            land.fromValue = 1.035
            land.toValue = 1
            land.duration = 0.23
            land.timingFunction = CAMediaTimingFunction(name: .easeOut)
            view.layer?.add(land, forKey: "place")
        }
    }

    private func clip(_ passage: ReadingSelection.Passage) -> Clipping {
        journal(passage.article).clips.first { $0.passage == passage } ?? Clipping(passage: passage)
    }

    func mark(_ passage: ReadingSelection.Passage) {
        let entry = journal(passage.article)
        let mark = clip(passage)
        mark.marker = ink
        entry.update(mark)
        finishSelection()
    }

    private func finishSelection() {
        hideTools()
        clearSelection?()
        refresh()
    }

    func tap(at point: CGPoint) -> Bool {
        guard let hit = marks.last(where: { entry in entry.rects.contains { $0.contains(point) } }) else { return false }
        if hit.clip.annotated {
            open(hit.clip.passage.article, passage: hit.clip.passage)
        } else {
            show(hit.clip.passage, boxes: hit.rects, current: hit.clip)
        }
        return true
    }

    func hasAnnotation(_ passage: ReadingSelection.Passage) -> Bool {
        journal(passage.article).clips.contains { $0.passage == passage && $0.annotated }
    }

    func offerTools() {
        guard let spread, let passage = spread.passage else { return }
        show(passage, boxes: spread.rects,
             current: journal(passage.article).clips.first { $0.passage == passage })
    }

    private func show(_ passage: ReadingSelection.Passage, boxes: [CGRect], current: Clipping?) {
        hideTools()
        guard let last = boxes.last, let first = boxes.first, let reader = superview as? Reader else { return }
        let bar = PassageTools(annotated: current?.annotated == true, current: current?.marker, mark: { [weak self] color in
            self?.ink = color
            self?.mark(passage)
        }, annotate: { [weak self] in
            self?.open(passage.article, passage: passage)
        }, remove: { [weak self] in
            self?.journal(passage.article).clips.removeAll { $0.passage == passage }
            self?.finishSelection()
        })
        let host = NSHostingView(rootView: bar.fixedSize())
        let size = host.intrinsicContentSize
        let below = reader.geometry.rect(last, side: 0)
        let above = reader.geometry.rect(first, side: 0)
        let x = min(max(10, below.midX - size.width / 2), bounds.width - size.width - 10)
        let y = below.maxY + size.height + 50 < bounds.height ? below.maxY + 8 : max(12, above.minY - size.height - 8)
        host.frame = CGRect(origin: CGPoint(x: floor(x), y: floor(y)), size: size)
        tools = host
        attach(host)
    }

    func open(_ article: String?, passage: ReadingSelection.Passage? = nil) {
        if editing { close() }
        let entry = journal(article)
        let clip = passage.map { self.clip($0) }
        let point = passage.flatMap { spread?.rects(for: $0).first } ?? spread?.areas.first { $0.id == article }?.frame
        onLeft = (point?.midX ?? 0) >= 728
        finishSelection()
        var choices = [entry]
        for area in spread?.areas ?? [] {
            let other = journal(area.id)
            if !choices.contains(where: { $0 === other }) { choices.append(other) }
        }
        for (key, other) in journals.sorted(by: { $0.value.title < $1.value.title }) where key.day == issue?.date && !other.empty {
            if !choices.contains(where: { $0 === other }) { choices.append(other) }
        }
        let view = NoteSheet(journals: choices, journal: entry, editing: clip, close: { [weak self] in
            self?.close()
        }, redraw: { [weak self] in self?.refresh() })
        let host = NSHostingView(rootView: view)
        host.sizingOptions = []
        let paper = Notepaper(host)
        sheet = paper
        fit()
        attach(paper)
        onChange?()
    }
}
