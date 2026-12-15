INSERT INTO dw.session_pages (session_id, url, ms, first_tag)
SELECT s.session_id, p.url, p.ms, s.tags[SAFE_OFFSET(0)]
FROM `contoso-dw.raw.sessions_*` AS s, UNNEST(s.pages) AS p
WHERE _TABLE_SUFFIX BETWEEN '20240101' AND '20240131';
INSERT INTO dw.user_page_rollup (user_id, pages)
SELECT s.user_id, ARRAY_AGG(STRUCT(p.url AS url, p.ms AS ms) ORDER BY p.ms DESC LIMIT 10)
FROM `contoso-dw.raw.sessions_*` AS s, UNNEST(s.pages) AS p
WHERE _TABLE_SUFFIX = '20240115'
GROUP BY s.user_id;
