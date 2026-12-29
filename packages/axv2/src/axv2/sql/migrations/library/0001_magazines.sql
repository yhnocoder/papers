CREATE TABLE IF NOT EXISTS magazines (
    day TEXT PRIMARY KEY NOT NULL,
    revision TEXT NOT NULL,
    web_source TEXT,
    web_revision TEXT,
    web_counts TEXT
);
