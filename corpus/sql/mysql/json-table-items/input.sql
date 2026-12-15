INSERT INTO mart.event_items (event_id, sku, qty)
SELECT e.event_id, jt.sku, jt.qty
FROM sales.events AS e,
     JSON_TABLE(e.payload, '$.items[*]' COLUMNS (
         sku VARCHAR(20) PATH '$.sku',
         qty INT PATH '$.qty'
     )) AS jt;
