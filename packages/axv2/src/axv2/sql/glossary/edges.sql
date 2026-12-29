WITH pairs AS (
    SELECT COALESCE(a.redirect_to, a.id) AS a, COALESCE(b.redirect_to, b.id) AS b
    FROM json_each(?) r JOIN terms a ON a.id=r.value->>0 JOIN terms b ON b.id=r.value->>1
), allowed AS (
    SELECT a,b FROM pairs WHERE a<>b
        AND a NOT IN (SELECT term_id FROM term_locks)
        AND b NOT IN (SELECT term_id FROM term_locks)
), edges AS (
    SELECT a,b FROM allowed UNION SELECT b,a FROM allowed
)
UPDATE terms SET related_to=(
    SELECT json_group_array(value) FROM (
        SELECT value FROM json_each(terms.related_to)
        UNION SELECT b FROM edges JOIN terms dst ON dst.id=b WHERE a=terms.id AND dst.archived_at IS NULL
    )
), updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE archived_at IS NULL AND EXISTS (SELECT 1 FROM edges
    WHERE a=terms.id AND b NOT IN (SELECT value FROM json_each(terms.related_to)))
