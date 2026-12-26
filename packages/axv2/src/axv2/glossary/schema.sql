CREATE TABLE IF NOT EXISTS terms (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    english TEXT NOT NULL,
    definition TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]' CHECK (json_type(aliases) = 'array'),
    related_to TEXT NOT NULL DEFAULT '[]' CHECK (json_type(related_to) = 'array'),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    archived_at TEXT,
    redirect_to TEXT REFERENCES terms(id),
    CHECK (redirect_to IS NULL OR (archived_at IS NOT NULL AND redirect_to <> id))
);

CREATE TABLE IF NOT EXISTS paper_terms (
    paper TEXT NOT NULL,
    term_id TEXT NOT NULL REFERENCES terms(id),
    context TEXT,
    PRIMARY KEY (paper, term_id)
);

CREATE INDEX IF NOT EXISTS terms_by_paper ON paper_terms(term_id, paper);
