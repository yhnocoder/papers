import AppKit

@main
enum NavigationChecks {
    @MainActor static func main() async throws {
        let data = try Data(contentsOf: URL(filePath: CommandLine.arguments[1]))
        let issue = try JSONDecoder().decode(Magazine.self, from: data)
        precondition(issue.date == "2026-12-10" && issue.pages == 34)
        checkNumbers(issue)
        checkHistory(issue)
        let changed = String(decoding: data, as: UTF8.self).replacingOccurrences(of: issue.date, with: "2026-12-11")
        let next = try JSONDecoder().decode(Magazine.self, from: Data(changed.utf8))
        checkSwitching(issue, next)
        try checkProgress(issue, next, data)
        try checkFeatures(issue, next)
        try await checkParallelJobs(issue)
        for (width, height) in [(760,520), (890,630), (990,750), (1280,800), (1512,982), (1728,1117), (2560,1440)] {
            let size = CGSize(width: width, height: height)
            checkFooter(issue, size)
            for mode in [Presentation.window(buttonBottom: 28), .immersive(safeTop: 37), .reference] {
                let geometry = SpreadGeometry(size, presentation: mode)
                if mode != .reference {
                    let bottom = geometry.rect(SpreadGeometry.page, side: 1).maxY + geometry.zoom * SpreadGeometry.stackDepth
                    precondition(bottom <= size.height - SpreadGeometry.footerHeight + 0.01)
                }
                checkOverview(issue, geometry)
            }
        }
        print("Verified page entry, history, issue switching, reading progress, footer and overview for \(issue.date)")
    }

    @MainActor static func checkProgress(_ issue: Magazine, _ next: Magazine, _ data: Data) throws {
        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let progress = try ReadingProgress(LibraryDatabase(folder))
        let editions = [next, issue]
        var path = progress.restore(primary: issue, editions: editions)
        precondition(path.issue.date == issue.date && path.focus == 3 && path.positions[next.date] == nil)
        path.move(.jump(19))
        progress.remember(path)
        path.move(.jump(20))
        progress.remember(path)
        path.move(.open(next, 11))
        progress.remember(path)
        progress.flush()
        let saved = try ReadingProgress(LibraryDatabase(folder))
        let restored = saved.restore(primary: issue, editions: editions)
        precondition(restored.issue.date == next.date && restored.focus == 11 && restored.previous == nil)
        precondition(restored.positions[issue.date] == 20)
        precondition(saved.restore(primary: issue, editions: [issue]).focus == 20)

        var metadata = try JSONSerialization.jsonObject(with: data) as! [String: Any]
        metadata["date"] = next.date
        func edition() throws -> Magazine {
            try JSONDecoder().decode(Magazine.self, from: JSONSerialization.data(withJSONObject: metadata))
        }
        var starts = metadata.removeValue(forKey: "paperPages") as! [String: Int]
        let legacy = try edition()
        precondition(saved.restore(primary: issue, editions: [issue, legacy]).focus == 11)

        var articles = metadata["articles"] as! [[String: Any]]
        precondition(starts["2612.17319"] == 9 && articles[1]["page"] as? Int == 9)
        starts["2612.17319"] = 10
        articles[1]["page"] = 10
        metadata["paperPages"] = starts
        metadata["articles"] = articles
        let reflow = try edition()
        precondition(saved.restore(primary: issue, editions: [issue, reflow]).focus == 12)
        for page in [13, 14, 34] {
            path.move(.jump(page))
            progress.remember(path)
            progress.flush()
            let reopened = try ReadingProgress(LibraryDatabase(folder)).restore(primary: issue, editions: [issue, reflow])
            precondition(reopened.focus == page)
        }
        try LibraryDatabase(folder).execute("DELETE FROM reading_progress")
        let recovered = try ReadingProgress(LibraryDatabase(folder)).restore(primary: issue, editions: editions)
        precondition(recovered.issue.date == issue.date && recovered.focus == 3)
    }

    static func checkSwitching(_ issue: Magazine, _ next: Magazine) {
        var path = ReadingPath(issue, at: 20)
        path.move(.open(next, 20))
        precondition(path.previousDate == issue.date && path.previous == 19)
        path.move(.turn(25))
        path.move(.back)
        precondition(path.issue.date == issue.date && path.focus == 20 && path.previous == nil)
        precondition(path.positions[issue.date] == 20 && path.positions[next.date] == 25)
        path.move(.open(next, next.pages + 1))
        precondition(path.issue.date == issue.date && path.previous == nil)
    }

    static func checkNumbers(_ issue: Magazine) {
        for n in 1...34 { precondition(issue.pageNumber(String(n)) == n) }
        precondition(issue.pageNumber("  ３２\n") == 32)
        for input in ["", "0", "35", "３５", "-1", "+1", "2.5", "3–4", "12a", String(repeating: "9", count: 40)] {
            precondition(issue.pageNumber(input) == nil)
        }
    }

    static func checkHistory(_ issue: Magazine) {
        var path = ReadingPath(issue, at: 3)
        path.move(.jump(20))
        precondition(path.spread == 19 && path.previous == 3)
        path.move(.jump(32))
        path.move(.turn(33))
        precondition(path.previous == 19)
        path.move(.back)
        precondition(path.focus == 20 && path.previous == 3)
        path.move(.jump(19))
        precondition(path.focus == 19 && path.previous == 3)
        path.move(.back)
        precondition(path.focus == 3 && path.previous == nil)
        path.move(.turn(5))
        precondition(path.previous == nil)
        for n in 1...34 { path.move(.jump(n.isMultiple(of: 2) ? 1 : 14)) }
        for _ in 0..<30 {
            precondition(path.previous != nil)
            path.move(.back)
        }
        precondition(path.previous == nil)
    }

    @MainActor static func checkFooter(_ issue: Magazine, _ size: CGSize) {
        let first = Navigation(issue: issue, page: 3, size: size)
        let last = Navigation(issue: issue, page: 33, size: size, previous: 19)
        precondition(first.jumpRect == last.jumpRect)
        let controls = last.controls()
        precondition(controls.last?.1 == .back)
        for (index, control) in controls.enumerated() {
            precondition(CGRect(origin: .zero, size: size).contains(control.0))
            precondition(!controls.prefix(index).contains { control.0.intersects($0.0) })
        }
        let browsing = Navigation(issue: issue, page: 19, size: size, showingContents: true)
        precondition(browsing.controls().map(\.1) == [.contents] && browsing.jumpRect.isEmpty)
        let selecting = Navigation(issue: issue, page: 19, size: size, selecting: true)
        let footer = CGRect(x: 0, y: size.height - SpreadGeometry.footerHeight, width: size.width,
                            height: SpreadGeometry.footerHeight)
        for mode in [first, last, browsing, selecting] {
            precondition(mode.controls().allSatisfy { footer.contains($0.0) })
        }
    }

    @MainActor static func checkOverview(_ issue: Magazine, _ geometry: SpreadGeometry) {
        let frame = OverviewLayout.frame(for: geometry)
        precondition(frame.minY >= 0 && frame.maxY <= geometry.size.height - 32)
        let sheet = OverviewLayout(issue: issue, size: frame.size, resume: 20)
        precondition(sheet.indexWidth > 0)
        precondition(sheet.header.first?.destination == .resume)
        precondition(sheet.current.map { sheet.items[$0].destination } == .page(20))
        precondition(sheet.items.first?.destination == .page(3))
        precondition(sheet.scrollFrame.minX > sheet.indexWidth && sheet.scrollFrame.maxX <= frame.width)
        if frame.width > 1200 {
            precondition(sheet.columns == 2)
            let section = sheet.sections.first { $0.rows.count >= 2 }!
            let first = sheet.items[section.rows.lowerBound].frame
            let second = sheet.items[section.rows.lowerBound+1].frame
            precondition(first.minY == second.minY && first.maxX < second.minX && first.height == second.height)
        }
        for (i, button) in sheet.header.enumerated() {
            precondition(button.frame.minX >= sheet.indexWidth && button.frame.maxX <= frame.width)
            precondition(button.frame.minY >= 0 && button.frame.maxY <= sheet.scrollFrame.minY)
            precondition(!sheet.header.prefix(i).contains { button.frame.intersects($0.frame) })
        }
        let entries = sheet.items.compactMap { item -> Int? in
            if case .page(let page) = item.destination { return page }
            return nil
        }
        precondition(entries == [3, 9, 17, 19, 20, 22, 25, 27, 29, 31])
        precondition(sheet.sections.flatMap(\.rows) == Array(sheet.items.indices))
        for (index, item) in sheet.items.enumerated() {
            precondition(item.frame.minX >= 0 && item.frame.maxX <= sheet.scrollFrame.width + 0.01 && item.frame.maxY <= sheet.height)
            precondition(!sheet.items.prefix(index).contains { $0.frame.intersects(item.frame) })
            for text in item.texts {
                precondition(text.rect.maxY <= item.frame.height && text.rect.maxX <= item.frame.width + 0.01)
            }
        }
    }
}
