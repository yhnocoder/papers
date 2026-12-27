INSERT INTO term_locks(term_id) VALUES(?1) ON CONFLICT DO NOTHING;
UPDATE terms SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?1;
