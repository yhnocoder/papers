INSERT INTO paper_terms(paper, revision, term_id, context)
SELECT paper, revision, :target, context FROM paper_terms WHERE term_id = :source
ON CONFLICT(paper, revision, term_id) DO UPDATE SET context = COALESCE(paper_terms.context, excluded.context);

DELETE FROM paper_terms WHERE term_id = :source;

INSERT INTO context_edits(paper, revision, term_id, context)
SELECT paper, revision, :target, context FROM context_edits WHERE term_id = :source
ON CONFLICT(paper, revision, term_id) DO NOTHING;

DELETE FROM context_edits WHERE term_id = :source;

UPDATE terms SET redirect_to = :target, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE redirect_to = :source;
