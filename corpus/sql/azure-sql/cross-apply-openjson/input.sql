INSERT INTO stg.event_items (event_id, sku, qty)
SELECT e.event_id, j.sku, j.qty
FROM dbo.events AS e
CROSS APPLY OPENJSON(e.payload, '$.items')
    WITH (sku varchar(20) '$.sku', qty int '$.qty') AS j;
