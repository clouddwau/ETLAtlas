TRUNCATE TABLE stg.orders;
INSERT INTO stg.orders (order_id, customer_id, order_date, amount, status)
SELECT order_id, customer_id, order_date, amount, status
FROM raw.orders;
GRANT SELECT ON TABLE stg.orders TO ROLE reporting;
REVOKE INSERT, DELETE ON TABLE stg.orders FROM ROLE loader;
