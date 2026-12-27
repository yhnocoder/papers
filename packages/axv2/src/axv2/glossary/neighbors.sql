UPDATE terms
SET related_to = CASE
    WHEN id=?1 THEN json(?2)
    WHEN id IN (SELECT value FROM json_each(?2)) THEN json_insert(related_to, '$[#]', ?1)
    ELSE (SELECT json_group_array(value) FROM json_each(terms.related_to) WHERE value<>?1)
END, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE id=?1 OR (id IN (SELECT value FROM json_each(?2))) <> (?1 IN (SELECT value FROM json_each(terms.related_to)))
