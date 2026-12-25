import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

struct Term: Decodable, Sendable {
  let term: String
  let en: String
  let def: String
}

struct Article: Sendable {
  let id: String
  let title: String
  let english: String
  let authors: String
  let body: String
  let figures: [String]
  let topics: [String]
  let date: String
  let number: Int

  var index: String { String(format: "%02d", number) }
  var url: URL { URL(string: "https://arxiv.org/abs/\(id)")! }
}

struct Edition: Decodable {
  struct Paper: Decodable {
    struct Basic: Decodable {
      let id: String
      let version: Int
      let title: String
      let authors: String
      let directions: [String]
    }
    struct Featured: Decodable {
      struct Note: Decodable {
        let title: String
        let body: String
        let figures: [String: Figure]
        struct Figure: Decodable {
          let width: Int
          let height: Int
        }
      }
      let note: Note
    }
    let basic: Basic
    let featured: Featured?
  }

  let papers: [Paper]
  let date: String
  let terms: [String: Term]

  var articles: [Article] {
    let labels = [
      "model": "模型", "efficiency": "效率", "behavior": "行为与评测", "agent": "Agent",
      "retrieval": "检索与推荐", "safety": "安全", "other": "其他",
    ]
    return papers.reversed().filter { $0.featured != nil }.enumerated().map { i, paper in
      let note = paper.featured!.note
      let basic = paper.basic
      return Article(
        id: "\(basic.id)v\(basic.version)", title: note.title, english: basic.title,
        authors: basic.authors, body: note.body, figures: Array(note.figures.keys),
        topics: basic.directions.compactMap { labels[$0] }, date: date, number: i + 1)
    }
  }
}

struct JournalResources: MarkdownResources {
  let terms: [String: Term]
  let dimensions: [String: CGSize]
  let engine: JSEngines
  var math: MathTypesetter? { engine }
  var mathPreamble: String { "" }

  func imageSize(_ src: String) -> CGSize? { dimensions[src] }

  func reference(_ label: String) -> (term: Term, title: String)? {
    let parts = label.components(separatedBy: "|")
    guard let term = terms[parts[0]] else { return nil }
    return (term, parts.count > 1 ? parts[1] : term.term)
  }

  func ref(label: String, target: String?) -> MarkdownRefHit? {
    reference(label).map { .found(title: $0.title, seal: nil) }
  }

  func highlight(lines: [String], language: String) -> [[CodeRun]]? { nil }
}

enum LibraryError: LocalizedError {
  case missing(String)
  var errorDescription: String? {
    switch self {
    case .missing(let name): "找不到阅读资源 \(name)，请使用 build.sh 重新打包。"
    }
  }
}

func resource(_ name: String) throws -> URL {
  guard let url = Bundle.main.url(forResource: name, withExtension: nil) else {
    throw LibraryError.missing(name)
  }
  return url
}

func picture(_ name: String) throws -> CGImage {
  let url = try resource(name)
  guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
    let image = CGImageSourceCreateImageAtIndex(source, 0, [kCGImageSourceShouldCacheImmediately: true] as CFDictionary)
  else { throw LibraryError.missing(name) }
  return image
}

struct Library {
  let articles: [Article]
  let resources: JournalResources
  let images: [String: CGImage]
  let paper: CGImage
  let crease: CGImage
  let oil: CGImage

  init() throws {
    let edition = try JSONDecoder().decode(Edition.self, from: Data(contentsOf: resource("edition.json")))
    articles = edition.articles
    var images: [String: CGImage] = [:]
    for file in articles.flatMap(\.figures) { images[file] = try picture(file) }
    self.images = images
    resources = JournalResources(
      terms: edition.terms,
      dimensions: images.mapValues { CGSize(width: $0.width, height: $0.height) },
      engine: try MarkdownAssets.engines())
    paper = try picture("paper.webp")
    crease = try picture("crease.webp")
    oil = try picture("oil.webp")
  }
}

enum NoteText {
  static let redrawn = [
    "2612.16829-patch_heuristics.png": "SWE-bench Verified 上含临时文件的补丁占比。通用标准将这一比例从 29.5% 降到 9.1%。（据笔记数据重绘）",
    "2612.16829-process_heuristics.png": "SWE-bench Verified 上，检查调用了改动函数的比例。通用和成对比较过程标准都让这个比例回到约 70%。（据笔记数据重绘）",
  ]

  static func prepare(_ body: String) -> String {
    var index = 0
    return body.replacing(/!\[([^\]]*)\]\(([^)\s]+)\)/) { match in
      index += 1
      let path = String(match.2)
      let caption = (redrawn[path] ?? String(match.1)).replacingOccurrences(of: "\"", with: "\\\"")
      return "![](\(path) \"图 \(index)　\(caption)\")"
    }
  }
}
