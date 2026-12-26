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
        var durations: [TimeInterval] = [180, 60, 75]
        pending.confirm(at: Date().addingTimeInterval(-90)) { durations.removeFirst() }
        let draft = FeatureDraft(issue, record: pending)
        draft.resume()
        draft.resume()
        let deadline = ContinuousClock.now + .seconds(5)
        while draft.record.completed.count < 2 && ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(10))
        }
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
        precondition(draft.record.batch[0] == firstJob && draft.record.batch.allSatisfy { $0.interval != nil })
        draft.cancel()
        precondition(!draft.generating && draft.remaining == 2)

        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let journal = folder.appending(path: "featured.json")
        let archive = FeatureArchive(file: journal)
        var record = draft.record
        let now = Date(timeIntervalSinceReferenceDate: 1000)
        record.confirm(at: now)
        precondition(record.batch.allSatisfy { $0.interval?.start == now && (60...180).contains($0.interval!.duration) })
        let intervals = record.batch.compactMap(\.interval)
        let midpoint = now.addingTimeInterval(30)
        let expected = intervals.reduce(0.0) { $0 + 30 / $1.duration } / 2
        precondition(abs(record.batchProgress(at: midpoint)! - expected) < 1e-6)
        record.complete(second.id!)
        record.complete(second.id!)
        precondition(record.active == [first.id!] && record.completed == [second.id!])
        precondition(record.batch[0].interval == intervals[0] && record.batch[1].interval == nil)
        precondition(abs(record.batchProgress(at: midpoint)! - (0.5 + 15 / intervals[0].duration)) < 1e-6)
        var filtered = record
        filtered.retain([second.id!])
        precondition(!filtered.generating && filtered.completed == [second.id!])
        record.candidates = [notes[3].id!]
        record.confirm(at: midpoint)
        precondition(record.batch[0].interval == intervals[0] && record.batch[2].interval?.start == midpoint)
        record.candidates = [notes[4].id!]
        archive[issue.date] = record
        archive.flush()
        let reopened = FeatureArchive(file: journal)
        precondition(reopened[other.date].selected.isEmpty)
        let restoredBook = reopened.restoring([issue, other], at: midpoint)[0]
        precondition(restoredBook.insert?.articleID(on: 3) == second.id && restoredBook.pages == issue.pages + 2)
        let restoredDraft = FeatureDraft(restoredBook, record: reopened[issue.date])
        precondition(restoredDraft.counter == "1/3" && restoredDraft.record == record && restoredDraft.ready)
        precondition(restoredDraft.ids(.active) == [first.id!, notes[3].id!] && restoredDraft.ids(.completed) == [second.id!])
        precondition(restoredDraft.ids(.candidates) == [notes[4].id!])
        let elapsedBook = reopened.restoring([issue], at: midpoint.addingTimeInterval(181))[0]
        reopened.flush()
        let elapsed = FeatureArchive(file: journal)[issue.date]
        precondition(!elapsed.generating && elapsed.completed == [first.id!, second.id!, notes[3].id!])
        precondition(elapsedBook.insert?.proofs.compactMap(\.article.id) == elapsed.completed)
        precondition(elapsed.candidates == [notes[4].id!])
        record.complete(first.id!)
        precondition(record.completed == [first.id!, second.id!] && record.active == [notes[3].id!])
        record.stop()
        precondition(record.batchProgress(at: midpoint) == nil)
        precondition(record.candidates == [notes[3].id!, notes[4].id!] && record.completed == [first.id!, second.id!])
        let done = FeatureDraft(issue, record: record)
        precondition(done.proofs.map(\.article.id) == [first.id!, second.id!] && done.record.unread.count == 2)
        done.markRead()
        precondition(done.record.unread.isEmpty)
        done.removeCompleted(first.id!)
        precondition(done.edition()?.insert?.start(of: second.id!) == 3)
        done.removeCompleted(second.id!)
        precondition(done.edition() == nil && done.remaining == 2)

        // A pre-parallel archive may have completed, running and queued papers together.
        let legacy = """
        {"candidates":["\(notes[4].id!)"],"batches":[
          {"papers":["\(first.id!)","\(second.id!)"],"finished":1},
          {"papers":["\(notes[3].id!)"],"finished":0}],"mockInterval":{"start":1000,"duration":90}}
        """
        let migrated = try JSONDecoder().decode(FeatureRecord.self, from: Data(legacy.utf8))
        precondition(migrated.active == [second.id!, notes[3].id!] && migrated.completed == [first.id!])
        precondition(migrated.batch[0].interval == DateInterval(start: now, duration: 90))
        precondition(migrated.batch[1].interval != nil && migrated.candidates == [notes[4].id!])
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
            precondition(bar.controls().map(\.1) == menu.controls().map(\.1))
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
        let file = folder.appending(path: "progress.json")
        let progress = ReadingProgress(file: file)
        for page in [4, 6, 23, 29, 37] {
            progress.remember(ReadingPath(printed, at: page))
            progress.flush()
            let restored = ReadingProgress(file: file).restore(primary: issue, editions: [issue])
            precondition(restored.focus == printed.originalPage(page))
            let reopened = ReadingProgress(file: file).restore(primary: printed, editions: [printed])
            precondition(reopened.focus == page)
            let changed = ReadingProgress(file: file).restore(primary: replacement, editions: [replacement])
            precondition(changed.focus == replacement.remap(page, from: printed))
        }
        // Old progress files store a page relative to the original issue.
        progress.remember(ReadingPath(issue, at: 13))
        progress.flush()
        let previous = ReadingProgress(file: file).restore(primary: printed, editions: [printed])
        precondition(previous.focus == 17)
        print("Verified selection bar transitions, per-title selection, parallel generation, legacy archives, Featured pages, navigation and progress")
    }
}
