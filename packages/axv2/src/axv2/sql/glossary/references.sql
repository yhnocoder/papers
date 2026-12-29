WITH refs AS (
    SELECT r.value->>0 AS paper, COALESCE(t.redirect_to, t.id) AS term_id,
           r.value->>2 AS revision, r.value->>3 AS context, t.redirect_to IS NOT NULL AS redirected
    FROM json_each(?) r JOIN terms t ON t.id = r.value->>1
)
INSERT INTO paper_terms(paper, revision, term_id, context)
SELECT r.paper, r.revision, r.term_id, CASE WHEN e.revision IS NULL THEN r.context ELSE e.context END
FROM refs r LEFT JOIN context_edits e USING (paper, revision, term_id)
WHERE true ORDER BY r.redirected
ON CONFLICT(paper, revision, term_id) DO UPDATE SET context=COALESCE(paper_terms.context, excluded.context)
