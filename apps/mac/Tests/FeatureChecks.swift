import AppKit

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
        let ids = issue.articles.compactMap { $0.note == nil ? nil : $0.id }
        var pending = FeatureRecord()
        pending.candidates = [ids[0], ids[1], ids[2]]
        pending.confirm()
        pending.complete(ids[2])
        pending.complete(ids[1])
        let draft = FeatureDraft(issue, record: pending)
        precondition(draft.ids(.active) == [ids[0]] && draft.counter == "2/3")
        precondition(draft.proofs.compactMap(\.article.id) == [ids[1], ids[2]])
        draft.toggle(ids[3])
        draft.generate()
        precondition(draft.ids(.active) == [ids[0], ids[3]] && draft.counter == "2/4")
        precondition(draft.record.batch.first == pending.batch.first)
        draft.cancel()
        precondition(!draft.generating && draft.ids(.candidates) == [ids[0], ids[3]])
        precondition(draft.record.completed == [ids[1], ids[2]])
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
        let draft = FeatureDraft(shared)
        draft.toggle(second.id!)
        draft.toggle(first.id!)
        draft.toggle(second.id!)
        precondition(draft.selected == [first.id!] && draft.edition() == nil)
        draft.generate()
        let firstJob = draft.record.batch[0]
        draft.toggle(second.id!)
        precondition(draft.counter == "0/1" && draft.ids(.active) == [first.id!] && draft.ids(.candidates) == [second.id!])
        draft.generate()
        precondition(draft.counter == "0/2" && draft.ids(.active) == [first.id!, second.id!])
        precondition(draft.record.batch[0] == firstJob)
        draft.cancel()
        precondition(!draft.generating && draft.remaining == 2)

        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let archive = try FeatureArchive(LibraryDatabase(folder))
        var record = draft.record
        record.confirm()
        record.complete(second.id!)
        record.complete(second.id!)
        precondition(record.active == [first.id!] && record.completed == [second.id!])
        var filtered = record
        filtered.retain([second.id!])
        precondition(!filtered.generating && filtered.completed == [second.id!])
        record.candidates = [notes[3].id!]
        record.confirm()
        record.candidates = [notes[4].id!]
        archive[issue.date] = record
        archive.flush()
        let reopened = try FeatureArchive(LibraryDatabase(folder))
        precondition(reopened[other.date].selected.isEmpty)
        let restored = reopened[issue.date]
        precondition(restored.completed == [second.id!] && !restored.generating)
        precondition(restored.candidates == [first.id!, notes[3].id!, notes[4].id!])
        precondition(reopened.restoring([issue])[0].insert == nil)
        precondition(reopened[issue.date].completed.isEmpty)
        record.complete(first.id!)
        precondition(record.completed == [first.id!, second.id!] && record.active == [notes[3].id!])
        record.stop()
        precondition(record.candidates == [notes[3].id!, notes[4].id!] && record.completed == [first.id!, second.id!])
        let done = FeatureDraft(issue, record: record)
        precondition(done.proofs.map(\.article.id) == [first.id!, second.id!] && done.record.unread.count == 2)
        done.markRead()
        precondition(done.record.unread.isEmpty)
        done.removeCompleted(first.id!)
        precondition(done.edition()?.insert?.start(of: second.id!) == 3)
        done.removeCompleted(second.id!)
        precondition(done.edition() == nil && done.remaining == 2)

        let plates = issue.plates.values.flatMap { $0 }
        let proofs = [second, first].map { article in
            FeatureProof(article: article, note: article.note!, source: plates.first { $0.file == article.figure })
        }
        let printed = FeaturedInsert(in: issue, proofs: proofs).publish()
        precondition(printed.featuredCount == 4 && printed.pages == issue.pages + 4)
        precondition(printed.sections["Featured"] == 3 && printed.sections["Interested"] == 18)
        precondition(printed.articles.prefix(4).map(\.page) == [3, 5, 7, 13])
        precondition(printed.links[1]?.map(\.target) == [3, 5, 7, 13, 18, 33])
        precondition(printed.links[20]?.map(\.target) == notes.map { $0.page + 4 })
        precondition(printed.links[37]?.map(\.target) == [3, 18, 33])
        precondition(printed.plates[3]?.first?.file == second.figure && printed.plates[5] == nil)
        precondition(printed.originalPage(3) == second.page && printed.originalPage(4) == second.page)
        precondition(printed.originalPage(5) == first.page && printed.originalPage(6) == first.page)
        precondition(printed.originalPage(1) == 1 && printed.originalPage(2) == 2)
        for n in 3...issue.pages {
            precondition(printed.originalPage(n + 4) == n)
            precondition(printed.remap(n, from: issue) == n + 4)
        }
        for count in [printed.pages, 182] {
            var long = printed
            long.pages = count
            let menu = Navigation(issue: long, page: count - 1, size: size, previous: count - 5, trailingSpace: 169)
            let boxes = menu.controls().map(\.0)
            precondition(boxes[0].minX > 0 && boxes.last!.maxX <= size.width - 169)
            for (a, b) in zip(boxes, boxes.dropFirst()) { precondition(!a.intersects(b)) }
            var bar = menu
            bar.selecting = true
            for page in [1, 5, long.spread(count)] {
                let nav = Navigation(issue: long, page: page, size: size, selecting: true)
                let turns = [page - 2, page + 2].filter { (1...count).contains($0) }
                let controls = nav.controls()
                precondition(controls.map(\.1) == [.jump] + turns.map(Navigation.Destination.turn))
                precondition(controls.allSatisfy { $0.0.minX > 0 && $0.0.maxX < nav.selectionInset })
                precondition(controls.dropFirst().allSatisfy { !$0.0.intersects(nav.jumpRect) })
            }
            bar.showingContents = true
            precondition(bar.controls().map(\.1) == [.contents])
        }
        var path = ReadingPath(issue, at: 20)
        path.move(.open(other, 11))
        path.move(.open(issue, 23))
        path.replaceIssue(printed)
        path.move(.jump(3))
        precondition(path.previous == 27 && path.positions[other.date] == 11)
        path.move(.turn(5))
        let replacement = FeaturedInsert(in: printed, proofs: [proofs[1]]).publish()
        path.replaceIssue(replacement)
        precondition(path.focus == 3 && path.issue.pages == issue.pages + 2)
        path.move(.back)
        precondition(path.focus == 25)
        path.move(.back)
        precondition(path.focus == 11 && path.issue.date == other.date)
        path.move(.back)
        precondition(path.focus == 22 && path.issue.insert === replacement.insert)
        var history = ReadingPath(issue, at: 20)
        history.move(.open(other, 15))
        history.replaceIssue(printed, replacing: issue)
        precondition(history.issue.date == other.date && history.positions[issue.date] == 24)
        history.move(.back)
        precondition(history.issue.insert === printed.insert && history.focus == 24)
        let progress = try ReadingProgress(LibraryDatabase(folder))
        for page in [4, 6, 23, 29, 37] {
            progress.remember(ReadingPath(printed, at: page))
            progress.flush()
            let restored = try ReadingProgress(LibraryDatabase(folder)).restore(primary: issue, editions: [issue])
            precondition(restored.focus == printed.originalPage(page))
            let reopened = try ReadingProgress(LibraryDatabase(folder)).restore(primary: printed, editions: [printed])
            precondition(reopened.focus == page)
            let changed = try ReadingProgress(LibraryDatabase(folder)).restore(primary: replacement, editions: [replacement])
            precondition(changed.focus == replacement.remap(page, from: printed))
        }
        // Old progress files store a page relative to the original issue.
        progress.remember(ReadingPath(issue, at: 13))
        progress.flush()
        let previous = try ReadingProgress(LibraryDatabase(folder)).restore(primary: printed, editions: [printed])
        precondition(previous.focus == 17)
        print("Verified selection bar transitions, per-title selection, completion order, interrupted jobs, Featured pages, navigation and progress")
    }
}
