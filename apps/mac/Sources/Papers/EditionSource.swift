struct EditionSource: Decodable {
    struct Paper: Decodable {
        struct Basic: Decodable {
            let id, title, authors: String
            let version: Int
            let directions: [String]
            var categories: [String] {
                let names = ["model": "模型", "efficiency": "效率", "behavior": "行为与评测",
                             "agent": "Agent", "retrieval": "检索与推荐", "safety": "安全", "other": "其他"]
                return directions.map { names[$0] ?? $0 }
            }
        }
        struct Section: Decodable {
            struct Note: Decodable {
                let title, body: String
            }
            let note: Note
        }
        struct Digest: Decodable { let summary: String }
        let tier: String
        let out: Digest
        let related: Digest?
        let basic: Basic
        let interested, featured: Section?
    }
    struct Term: Decodable, Sendable, Equatable {
        let term: String
        let en: String?
        let def: String
    }
    let date: String
    let terms: [String: Term]
    let guides: [String: String?]
    let papers: [Paper]
}
