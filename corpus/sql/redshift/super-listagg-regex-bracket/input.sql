INSERT INTO dw.order_summary (order_id, products, total_quantity)
SELECT e.payload.order_id::INT,
       LISTAGG(i.sku::VARCHAR, ',') WITHIN GROUP (ORDER BY i.sku::VARCHAR),
       SUM(i.qty::INT)
FROM raw.events_super AS e, e.payload.items AS i
WHERE e.payload.email::VARCHAR ~ '@contoso[.]com$'
GROUP BY e.payload.order_id::INT;
INSERT INTO stg.event_items (event_id, sku, qty)
SELECT event_id, payload.items[0].sku::VARCHAR, payload.items[0].qty::INT
FROM raw.events_super;
