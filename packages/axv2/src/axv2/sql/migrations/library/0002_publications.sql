CREATE TABLE IF NOT EXISTS editions (
    day TEXT PRIMARY KEY, revision TEXT, generated_at TEXT, updated_at TEXT, links_hash TEXT, interested TEXT, skim TEXT
);
CREATE TABLE IF NOT EXISTS edition_history (
    day TEXT, revision TEXT, generated_at TEXT, updated_at TEXT
);

CREATE TABLE day_versions (
    day TEXT NOT NULL,
    revision TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    links_hash TEXT,
    interested TEXT,
    skim TEXT,
    PRIMARY KEY(day, revision)
);
INSERT INTO day_versions(day,revision,generated_at,published_at,links_hash,interested,skim)
SELECT day,revision,generated_at,updated_at,links_hash,interested,skim FROM editions;
INSERT INTO day_versions(day,revision,generated_at,published_at)
SELECT day,revision,generated_at,updated_at FROM edition_history WHERE true
ON CONFLICT(day,revision) DO NOTHING;

CREATE TABLE publications (
    day TEXT PRIMARY KEY NOT NULL,
    day_revision TEXT,
    magazine_revision TEXT NOT NULL,
    web_source TEXT,
    web_revision TEXT,
    web_counts TEXT,
    FOREIGN KEY(day, day_revision) REFERENCES day_versions(day, revision)
);
INSERT INTO publications(day,day_revision,magazine_revision,web_source,web_revision,web_counts)
SELECT m.day,e.revision,m.revision,m.web_source,m.web_revision,m.web_counts
FROM magazines m LEFT JOIN editions e USING(day);

CREATE TABLE IF NOT EXISTS note_versions (
    paper TEXT NOT NULL,
    revision TEXT NOT NULL,
    object_key TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (paper, revision)
);

CREATE TABLE IF NOT EXISTS papers (
    paper TEXT, day TEXT, submitted_at TEXT, tier TEXT, title TEXT, original_title TEXT,
    summary TEXT, revision TEXT, refs_hash TEXT
);
ALTER TABLE papers RENAME TO previous_papers;
DROP INDEX IF EXISTS papers_by_day;

CREATE TABLE IF NOT EXISTS papers (
    paper TEXT NOT NULL,
    day TEXT NOT NULL REFERENCES publications(day),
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

INSERT INTO papers(paper,day,submitted_at,tier,title,original_title,summary,revision,refs_hash)
SELECT paper,day,submitted_at,tier,title,original_title,summary,revision,refs_hash FROM previous_papers;
DROP TABLE previous_papers;
DROP TABLE edition_history;
DROP TABLE editions;
DROP TABLE magazines;
