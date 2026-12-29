CREATE TABLE IF NOT EXISTS feature_selections (
    day TEXT PRIMARY KEY,
    record TEXT NOT NULL CHECK(json_valid(record))
);
CREATE TABLE IF NOT EXISTS reading_progress (
    day TEXT PRIMARY KEY,
    mark TEXT NOT NULL CHECK(json_valid(mark)),
    position INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS personal_notes(
    target TEXT PRIMARY KEY, body TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS annotations(
    id TEXT PRIMARY KEY, paper TEXT NOT NULL, revision TEXT NOT NULL,
    anchor TEXT NOT NULL, quote TEXT NOT NULL, color TEXT, comment TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK(color IS NOT NULL OR comment IS NOT NULL));
CREATE INDEX IF NOT EXISTS annotation_source ON annotations(paper, revision);
