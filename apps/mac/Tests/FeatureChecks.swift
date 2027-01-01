import AppKit
import CryptoKit

extension NavigationChecks {
    private static func checkFeatureBar() {
        var bar = FeatureBarState()
        bar.update([.completed])
        precondition(bar.group == nil)
        bar.update([.candidates, .completed])
        precondition(bar.group == .candidates)
        bar.toggle()
        bar.update([.candidates, .completed])
        bar.update([.active, .completed])
        bar.update([.candidates, .active, .completed])
        precondition(bar.group == nil)
        bar.toggle()
        bar.select(.active)
        bar.update([.candidates, .completed])
        precondition(bar.group == .candidates)
        bar.update([.active, .completed])
        precondition(bar.group == .active)
        bar.update([.candidates, .active, .completed])
        precondition(bar.group == .candidates)
        bar.update([.active, .completed])
        bar.select(.completed)
        bar.update([.active, .completed])
        precondition(bar.group == .completed)
        bar.update([.completed])
        precondition(bar.group == nil)
        bar.toggle()
        bar.update([.completed])
        precondition(bar.group == .completed)
        bar.update([])
        precondition(bar.group == nil)
        bar.update([.candidates])
        precondition(bar.group == .candidates)
        bar.update([])
        precondition(bar.group == nil)
        bar.update([.candidates])
        bar.toggle()
        bar.update([])
        bar.update([.candidates])
        precondition(bar.group == .candidates)
    }

    @MainActor static func checkParallelJobs(_ issue: Magazine) async throws {
        var book = issue
        let folder = URL(filePath: CommandLine.arguments[1]).deletingLastPathComponent()
        let data = try Data(contentsOf: folder.appending(path: "magazine.json"))
        let source = try EditionSource.decode(data)
        book.source = source
        let base = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        book.dayRevision = base
        let papers = source.papers.filter { $0.tier == "interested" }
        for (i, article) in book.articles.enumerated() {
            guard let note = article.note, let paper = papers.first(where: { $0.id == article.id }) else { continue }
            var updated = note
            updated.version = paper.version
            book.articles[i] = .init(id: article.id, title: article.title, page: article.page,
                                     summary: article.summary, figure: article.figure, note: updated)
        }
        let ids = papers.map(\.id)
        let refs = papers.map(\.reference)
        let hashes = papers.map { item in
            SHA256.hash(data: Data(item.title.utf8)).map { String(format: "%02x", $0) }.joined()
        }
        let undo = FeatureDraft(book, record: FeatureRecord()) { _, _ in fatalError("Cancelled pick started writing") }
        undo.toggle(ids[0])
        let first = undo.countdown!
        precondition(undo.canUndo(ids[0]) && first.duration == .seconds(5))
        undo.toggle(ids[1])
        precondition(undo.countdown?.id == ids[1])
        undo.toggle(ids[1])
        precondition(undo.countdown?.deadline == first.deadline)
        undo.toggle(ids[0])
        precondition(!undo.generating && undo.countdown == nil)
        var downloaded = book
        downloaded.dayRevision = nil
        let readOnly = FeatureDraft(downloaded, record: FeatureRecord()) { _, _ in fatalError("Edited a downloaded issue") }
        let published = readOnly.record
        readOnly.toggle(ids[0])
        precondition(!readOnly.editable && readOnly.record == published)
        let jobs = Jobs()
        let draft = FeatureDraft(book, record: FeatureRecord(), grace: .zero, run: jobs.run)
        draft.toggle(ids[0])
        draft.toggle(ids[1])
        draft.toggle(ids[2])
        try await jobs.wait(for: refs[0], refs[1], refs[2])
        precondition(draft.busy && draft.detail(ids[0]).contains("撰写初稿  ·  翻译完成"))
        jobs.finish(refs[2], result: .success("/work/" + hashes[2]))
        jobs.finish(refs[1], result: .failure(MagazineError("Write failed")))
        try await waitUntil { draft.record.active == [ids[0]] }
        precondition(!draft.publishing && draft.counter == "1/2" && draft.ids(.candidates) == [ids[1]])
        let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let archive = try FeatureArchive(LibraryDatabase(root))
        archive[book.date] = draft.record
        archive.flush()
        let saved = try FeatureArchive(LibraryDatabase(root))[book.date]
        precondition(saved == draft.record)
        draft.suspend()
        jobs.finish(refs[0], result: .failure(CancellationError()))
        let resumed = FeatureDraft(book, record: saved, grace: .zero, run: jobs.run)
        resumed.resume()
        try await jobs.wait(for: refs[0])
        jobs.finish(refs[0], result: .success("/work/" + hashes[0]))
        try await jobs.wait(for: book.date)
        precondition(resumed.busy && resumed.status == "整理术语")
        let release = ["magazine", "publish-featured", book.date, "--base", base,
                       "--add", refs[0] + "@" + hashes[0], "--add", refs[2] + "@" + hashes[2]]
        precondition(jobs.commands[book.date] == release)
        var edited = book
        edited.dayRevision = hashes[4]
        let conflict = FeatureDraft(edited, record: resumed.record) { _, _ in fatalError("Overwrote a newer Day") }
        conflict.resume()
        precondition(conflict.paused && !conflict.publishing && conflict.record.revisions == resumed.record.revisions)
        for id in [ids[0], ids[2]] {
            let article = edited.articles.remove(at: edited.articles.firstIndex { $0.id == id }!)
            edited.articles.insert(.init(id: id, title: article.title, page: article.page, summary: article.summary,
                                         figure: article.figure, note: nil), at: edited.featuredCount)
            edited.featuredCount += 1
        }
        let recovered = FeatureDraft(edited, record: resumed.record) { _, _ in fatalError("Repeated a committed publication") }
        recovered.resume()
        precondition(!recovered.generating && recovered.record.unread == [ids[0], ids[2]])
        precondition(recovered.record.completed.suffix(2) == [ids[0], ids[2]] && recovered.record.revisions.isEmpty)
        jobs.finish(book.date, result: .failure(MagazineError("Glossary unavailable")))
        try await waitUntil { resumed.paused }
        precondition(resumed.record.batch == [ids[0], ids[2]] && !resumed.record.completed.contains(ids[2]))
        resumed.retryPublication()
        try await jobs.wait(for: book.date)
        precondition(jobs.commands[book.date] == release)
        resumed.toggle(ids[3])
        try await jobs.wait(for: refs[3])
        jobs.finish(refs[3], result: .success("/work/" + hashes[3]))
        try await waitUntil { resumed.record.active.isEmpty }
        jobs.finish(book.date, result: .success(hashes[4]))
        try await jobs.wait(for: book.date)
        precondition(jobs.commands[book.date] == ["magazine", "publish-featured", book.date,
                     "--base", hashes[4], "--add", refs[3] + "@" + hashes[3]])
        jobs.finish(book.date, result: .success(hashes[5]))
        try await waitUntil { !resumed.generating }
        precondition(resumed.record.completed.suffix(3) == [ids[0], ids[2], ids[3]])
        resumed.markRead([ids[0]])
        precondition(resumed.record.unread == [ids[2], ids[3]])
        resumed.removeCompleted(ids[0])
        try await jobs.wait(for: book.date)
        precondition(jobs.commands[book.date] == ["magazine", "publish-featured", book.date,
                     "--base", hashes[5], "--remove", refs[0]])
        jobs.finish(book.date, result: .success(hashes[4]))
        try await waitUntil { !resumed.generating }
        precondition(!resumed.selected.contains(ids[0]) && jobs.commands.isEmpty)
        let exiting = FeatureDraft(book, record: saved, grace: .zero, run: jobs.run)
        exiting.resume()
        try await jobs.wait(for: refs[0])
        let stopped = exiting.stopForExit()
        precondition(!exiting.busy && exiting.paused && stopped.count == 1 && stopped[0].isCancelled)
        precondition(exiting.record.candidates.contains(ids[0]) && exiting.record.revisions[ids[2]] == hashes[2])
        jobs.finish(refs[0], result: .failure(CancellationError()))
        await stopped[0].value
        precondition(jobs.commands.isEmpty)
        let pending = FeatureDraft(book, record: exiting.record, grace: .zero, run: jobs.run)
        pending.resume()
        precondition(!pending.busy && pending.paused)
        pending.retryPublication()
        try await jobs.wait(for: book.date)
        let publishing = pending.stopForExit()
        precondition(pending.paused && publishing.count == 1 && publishing[0].isCancelled)
        jobs.finish(book.date, result: .failure(CancellationError()))
        await publishing[0].value
        precondition(!pending.busy && pending.record.revisions[ids[2]] == hashes[2])
        print("Verified progress, stopping generation and publication, retained drafts and manual retry")
        print("Verified undo, overlapping writes, restart, conflicts, recovery after commit, draft pinning, retry and restore")
    }

    @MainActor private static func waitUntil(_ test: () -> Bool) async throws {
        let end = ContinuousClock.now + .seconds(5)
        while !test() {
            if ContinuousClock.now >= end { throw MagazineError("Featured queue timed out") }
            await Task.yield()
        }
    }

    @MainActor private final class Jobs {
        var commands = [String: [String]]()
        var waiting = [String: CheckedContinuation<String, Error>]()

        func run(_ arguments: [String], progress: FeatureProgress) async throws -> String {
            let id = arguments[2]
            precondition(waiting[id] == nil)
            progress.receive(arguments[0] == "papers" ? "writing\ntranslated\n" : "glossary\n")
            commands[id] = arguments
            return try await withCheckedThrowingContinuation { waiting[id] = $0 }
        }

        func wait(for ids: String...) async throws {
            try await waitUntil { ids.allSatisfy { waiting[$0] != nil } }
        }

        func finish(_ id: String, result: Result<String, Error>) {
            commands[id] = nil
            waiting.removeValue(forKey: id)!.resume(with: result)
        }
    }

    @MainActor static func checkFeatures(_ issue: Magazine, _ other: Magazine) throws {
        checkFeatureBar()
        let notes = Array(issue.articles.dropFirst(issue.featuredCount))
        precondition(notes.count == 6 && notes.allSatisfy { $0.id != nil && $0.note != nil })
        precondition(notes[2].note!.heading.minY > 250)
        let first = notes[1]
        let second = notes[2]
        var shared = issue
        shared.articles[issue.featuredCount + 2].page = first.page
        let size = CGSize(width: 760, height: 520)
        for presentation in [Presentation.window(buttonBottom: 26), .immersive(safeTop: 32)] {
            let geometry = SpreadGeometry(size, presentation: presentation)
            for spread in [1, 3, 15] {
                precondition(TitleTarget.visible(in: shared, spread: spread, geometry: geometry).isEmpty)
            }
            let targets = TitleTarget.visible(in: shared, spread: first.page, geometry: geometry)
            precondition(targets.map(\.id) == [first.id!, second.id!])
            for target in targets {
                let title = CGPoint(x: target.title.midX, y: target.title.midY)
                precondition(target.near(title) && targets.filter { $0.near(title) }.count == 1)
                precondition(target.button.maxX <= target.title.minX && target.title.maxY < size.height - 43)
                precondition(!target.near(CGPoint(x: target.title.midX, y: geometry.origin.y + 35 * geometry.zoom)))
            }
        }
    }
}
