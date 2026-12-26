CREATE TABLE feedback (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT NOT NULL UNIQUE,
  date TEXT NOT NULL,
  paper TEXT NOT NULL,
  title TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('tier', 'note_error')),
  tier TEXT CHECK (tier IN ('featured', 'interested', 'related', 'out', 'unsure')),
  comment TEXT,
  created_at TEXT NOT NULL,
  received_at TEXT NOT NULL,
  CHECK ((kind = 'tier') = (tier IS NOT NULL)),
  CHECK (kind = 'tier' OR comment IS NOT NULL)
);
CREATE INDEX feedback_by_date ON feedback (date, seq);
CREATE INDEX feedback_by_paper ON feedback (paper, seq);
