REPLACE INTO mart.customer_summary (customer_id, name, region)
SELECT customer_id, name, region
FROM staging.customers;

INSERT IGNORE INTO mart.customer_summary (customer_id, name, region)
SELECT c.customer_id, c.name, c.region
FROM sales.customers c
WHERE c.region <> 'EU';
