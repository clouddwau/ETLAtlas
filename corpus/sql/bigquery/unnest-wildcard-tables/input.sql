INSERT INTO stg.event_items (event_id, sku, qty)
SELECT e.event_id, i.sku, i.qty
FROM `contoso-dw.raw.events_2024*` AS e, UNNEST(e.items) AS i
WHERE _TABLE_SUFFIX BETWEEN '0101' AND '0131';
