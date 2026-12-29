DELETE FROM term_locks WHERE term_id=?1;
UPDATE terms SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?1;
