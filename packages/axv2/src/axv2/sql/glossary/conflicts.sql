SELECT a.paper FROM paper_terms a JOIN paper_terms b USING(paper,revision)
WHERE a.term_id=?1 AND b.term_id=?2 AND a.context <> b.context
UNION ALL
SELECT a.paper FROM context_edits a JOIN context_edits b USING(paper,revision)
WHERE a.term_id=?1 AND b.term_id=?2 AND a.context IS NOT b.context
LIMIT 1
