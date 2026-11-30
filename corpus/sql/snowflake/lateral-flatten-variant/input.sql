INSERT INTO stg.event_items (event_id, sku, qty)
SELECT e.v:event_id::int, f.value:sku::string, f.value:qty::int
FROM raw.events_json AS e,
     LATERAL FLATTEN(input => e.v:items) AS f;
