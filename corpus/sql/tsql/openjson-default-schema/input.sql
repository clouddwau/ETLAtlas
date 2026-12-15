INSERT INTO stg.event_items (event_id, sku, qty)
SELECT e.event_id,
       JSON_VALUE(i.value, '$.sku'),
       CAST(JSON_VALUE(i.value, '$.qty') AS int)
FROM dbo.events AS e
CROSS APPLY OPENJSON(e.payload, '$.items') AS i
