INSERT INTO mart.event_tags (event_id, tag)
SELECT e.event_id, t.tag
FROM sales.events e
CROSS JOIN UNNEST(e.tags) AS t (tag);

INSERT INTO mart.event_items (event_id, sku, qty)
SELECT e.event_id, i.sku, i.qty
FROM sales.events e
CROSS JOIN UNNEST(e.items) AS i (sku, qty);

INSERT INTO mart.event_tags (event_id, tag)
SELECT e.event_id, t.tag
FROM sales.events e
CROSS JOIN UNNEST(e.tags) WITH ORDINALITY AS t (tag, position)
WHERE t.position <= 3;
