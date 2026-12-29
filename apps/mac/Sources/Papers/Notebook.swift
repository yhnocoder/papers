import AppKit
import Observation

enum Marker: String, CaseIterable {
    case wheat, mint, rose

    var label: String {
        switch self {
        case .wheat: "麦黄"
        case .mint: "青绿"
        case .rose: "珊瑚"
        }
    }

    var ink: NSColor {
        switch self {
        case .wheat: NSColor(srgbRed: 1, green: 0.76, blue: 0.17, alpha: 1)
        case .mint: NSColor(srgbRed: 0.29, green: 0.77, blue: 0.63, alpha: 1)
        case .rose: NSColor(srgbRed: 1, green: 0.49, blue: 0.40, alpha: 1)
        }
    }
}

@Observable @MainActor
final class Clipping: Identifiable {
    let id: UUID
    let passage: ReadingSelection.Passage
    var marker: Marker?
    var comment = ""
    var annotated: Bool { !comment.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    init(id: UUID = UUID(), passage: ReadingSelection.Passage) {
        self.id = id
        self.passage = passage
    }
}

@Observable @MainActor
final class PersonalNote {
    let target: String
    var body: String

    init(_ target: String, _ body: String) {
        self.target = target
        self.body = body
    }
}

@Observable @MainActor
final class Journal: Identifiable {
    let title: String
    let date: String
    let personal: PersonalNote
    let paper: String
    let revision: String
    private(set) var clips: [Clipping]
    private unowned let notebook: Notebook

    var body: String {
        get { personal.body }
        set {
            personal.body = newValue
            notebook.changed(personal)
        }
    }

    var empty: Bool { clips.isEmpty && body.isEmpty }

    func update(_ clip: Clipping, typing: Bool = false) {
        if clip.marker == nil && !clip.annotated {
            clips.removeAll { $0 === clip }
        } else if !clips.contains(where: { $0 === clip }) {
            clips.append(clip)
        }
        notebook.changed(clip, in: self, typing: typing)
    }

    func flush() -> Bool { notebook.flush() }

    func remove(_ passage: ReadingSelection.Passage) {
        guard let clip = clips.first(where: { $0.passage == passage }) else { return }
        clip.marker = nil
        clip.comment = ""
        update(clip)
    }

    init(_ title: String, day: String, personal: PersonalNote, paper: String, revision: String,
         clips: [Clipping], notebook: Notebook) {
        self.title = title
        date = day.replacingOccurrences(of: "-", with: "  /  ")
        self.personal = personal
        self.paper = paper
        self.revision = revision
        self.clips = clips
        self.notebook = notebook
    }
}

@MainActor
final class Notebook {
    private let db: LibraryDatabase
    private var personal = [String: PersonalNote]()
    private var notes = [String: PersonalNote]()
    private var changes = [UUID: (Journal, Clipping)]()
    private var pending: Task<Void, Never>?

    init(db: LibraryDatabase) {
        self.db = db
    }

    func load(_ source: EditionSource.Paper?, id: String?, day: String, revision: String) throws -> Journal {
        let target = id ?? "issue:" + day
        let paper = source?.reference ?? target
        let note: PersonalNote
        if let cached = personal[target] {
            note = cached
        } else {
            let row = try db.rows("SELECT body FROM personal_notes WHERE target=?", [target]).first
            note = PersonalNote(target, row?["body"] ?? "")
            personal[target] = note
        }
        let rows = try db.rows("SELECT * FROM annotations WHERE paper=? AND revision=? ORDER BY created_at, rowid",
                                [paper, revision])
        let clips = try rows.map { row in
            guard let key = row["id"].flatMap(UUID.init(uuidString:)), let quote = row["quote"],
                  let json = row["anchor"] else { throw CocoaError(.fileReadCorruptFile) }
            let anchor = try JSONDecoder().decode(ReadingSelection.Passage.Anchor.self, from: Data(json.utf8))
            guard anchor.encoding == "utf16" else { throw MagazineError("无法识别批注位置编码") }
            let clip = Clipping(id: key, passage: .init(article: id, quote: quote, spans: anchor.spans))
            clip.comment = row["comment"] ?? ""
            clip.marker = row["color"].flatMap(Marker.init(rawValue:))
            return clip
        }
        return Journal(source?.title ?? "本期笔记", day: day, personal: note, paper: paper, revision: revision,
                       clips: clips, notebook: self)
    }

    func changed(_ note: PersonalNote) {
        notes[note.target] = note
        schedule()
    }

    func changed(_ clip: Clipping, in journal: Journal, typing: Bool) {
        changes[clip.id] = (journal, clip)
        if typing { schedule() } else { flush() }
    }

    private func schedule() {
        pending?.cancel()
        pending = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(500))
            if !Task.isCancelled { self?.flush() }
        }
    }

    @discardableResult
    func flush() -> Bool {
        pending?.cancel()
        pending = nil
        guard !notes.isEmpty || !changes.isEmpty else { return true }
        do {
            try db.transaction {
                for note in notes.values {
                    if note.body.isEmpty {
                        try db.execute("DELETE FROM personal_notes WHERE target=?", [note.target])
                    } else {
                        try db.execute("""
                            INSERT INTO personal_notes(target,body) VALUES(?,?)
                            ON CONFLICT(target) DO UPDATE SET body=excluded.body,updated_at=CURRENT_TIMESTAMP
                            """, [note.target, note.body])
                    }
                }
                for (journal, clip) in changes.values {
                    if clip.marker == nil && !clip.annotated {
                        try db.execute("DELETE FROM annotations WHERE id=?", [clip.id.uuidString])
                    } else {
                        try db.execute("""
                            INSERT INTO annotations(id,paper,revision,anchor,quote,color,comment) VALUES(?,?,?,?,?,?,?)
                            ON CONFLICT(id) DO UPDATE SET color=excluded.color,comment=excluded.comment,updated_at=CURRENT_TIMESTAMP
                            """, [clip.id.uuidString, journal.paper, journal.revision, try jsonText(clip.passage.anchor),
                                  clip.passage.quote, clip.marker?.rawValue, clip.annotated ? clip.comment : nil])
                    }
                }
            }
            notes.removeAll()
            changes.removeAll()
            return true
        } catch {
            NSApp.presentError(MagazineError("笔记尚未保存。\(error.localizedDescription)"))
            return false
        }
    }
}
