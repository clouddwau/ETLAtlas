INSERT INTO mart.event_tags
SELECT e.event_id, t.tag
FROM sales.events e
LATERAL VIEW EXPLODE(e.tags) t AS tag;

INSERT INTO mart.event_items
SELECT e.event_id, i.sku, i.qty
FROM sales.events e
LATERAL VIEW OUTER INLINE(e.items) i AS sku, qty;
