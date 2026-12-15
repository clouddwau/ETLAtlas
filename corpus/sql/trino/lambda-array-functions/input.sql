INSERT INTO mart.event_items (event_id, sku, qty)
SELECT e.event_id, 'ALL', reduce(e.items, 0, (s, x) -> s + x.qty, s -> s)
FROM sales.events e;

INSERT INTO mart.event_tags (event_id, tag)
SELECT e.event_id, array_join(transform(e.tags, t -> upper(t)), ',')
FROM sales.events e;
