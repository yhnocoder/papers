CREATE TABLE IF NOT EXISTS editions (
    day TEXT PRIMARY KEY NOT NULL,
    interested TEXT,
    skim TEXT,
    generated_at TEXT NOT NULL,
    links_hash TEXT NOT NULL,
    revision TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS note_versions (
    paper TEXT NOT NULL,
    revision TEXT NOT NULL,
    object_key TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (paper, revision)
);

CREATE TABLE IF NOT EXISTS papers (
    paper TEXT NOT NULL,
    day TEXT NOT NULL REFERENCES editions(day),
    submitted_at TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('featured','interested','skim','related')),
    title TEXT NOT NULL,
    original_title TEXT NOT NULL,
    summary TEXT,
    revision TEXT,
    refs_hash TEXT NOT NULL,
    PRIMARY KEY (day, paper),
    FOREIGN KEY (paper, revision) REFERENCES note_versions(paper, revision),
    CHECK ((tier='related') = (revision IS NULL)),
    CHECK ((tier='related') = (summary IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS papers_by_day ON papers(day,tier,submitted_at,paper);
