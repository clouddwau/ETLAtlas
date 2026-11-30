CREATE EXTERNAL SCHEMA IF NOT EXISTS spectrum
FROM DATA CATALOG DATABASE 'lake'
IAM_ROLE 'arn:aws:iam::123456789012:role/etl-redshift';
INSERT INTO stg.event_items (event_id, sku, qty)
SELECT e.event_id, i.sku::varchar, i.qty::int
FROM spectrum.events AS e, e.items AS i;
