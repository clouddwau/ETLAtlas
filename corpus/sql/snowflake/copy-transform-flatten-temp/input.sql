COPY INTO stg.orders (order_id, customer_id, amount)
FROM (SELECT t.$1, t.$2, t.$4 FROM @raw.orders_stage/orders/ t)
FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1);
COPY INTO raw.events_json
FROM @raw.orders_stage/events/
FILE_FORMAT = (TYPE = JSON);
CREATE TEMPORARY TABLE tmp_event_items AS
SELECT e.v:event_id::int AS event_id, f.value:sku::string AS sku, f.value:qty::int AS qty
FROM raw.events_json e, LATERAL FLATTEN(input => e.v:items) f;
INSERT INTO stg.event_items (event_id, sku, qty)
SELECT event_id, sku, qty FROM tmp_event_items WHERE qty > 0;
