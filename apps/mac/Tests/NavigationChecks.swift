import AppKit

@main
enum NavigationChecks {
    @MainActor static func main() throws {
        let data = try Data(contentsOf: URL(filePath: CommandLine.arguments[1]))
        let issue = try JSONDecoder().decode(Magazine.self, from: data)
        precondition(issue.date == "2026-12-10" && issue.pages == 34)
        checkNumbers(issue)
        checkHistory(issue)
        for (width, height) in [(760,520), (990,750), (1280,800), (1512,982), (1728,1117), (2560,1440)] {
            let size = CGSize(width: width, height: height)
            checkFooter(issue, size)
            for mode in [Presentation.window(buttonBottom: 28), .immersive(safeTop: 37), .reference] {
                checkOverview(issue, SpreadGeometry(size, presentation: mode))
            }
        }
        print("Verified page entry, jump history, footer and overview for \(issue.date)")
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
    }

    @MainActor static func checkOverview(_ issue: Magazine, _ geometry: SpreadGeometry) {
        let frame = OverviewLayout.frame(for: geometry)
        precondition(frame.minY >= 0 && frame.maxY <= geometry.size.height - 32)
        let sheet = OverviewLayout(issue: issue, size: frame.size)
        let entries = sheet.items.compactMap { item -> Int? in
            if case .page(let page) = item.destination { return page }
            return nil
        }
        precondition(entries == [3, 9, 17, 19, 20, 22, 25, 27, 29, 31])
        for (index, item) in sheet.items.enumerated() {
            precondition(item.frame.minX >= 0 && item.frame.maxX <= frame.width && item.frame.maxY <= sheet.height)
            precondition(!sheet.items.prefix(index).contains { item.frame.intersects($0.frame) })
            for text in item.texts {
                precondition(text.rect.maxY <= item.frame.height && text.rect.maxX <= item.frame.width + 0.01)
                if let bed = item.bed { precondition(!bed.intersects(text.rect)) }
            }
        }
    }
}
