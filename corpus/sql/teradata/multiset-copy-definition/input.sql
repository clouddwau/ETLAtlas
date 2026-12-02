CREATE MULTISET TABLE stg.orders_hist, NO FALLBACK AS stg.orders WITH NO DATA
PRIMARY INDEX (order_id);
INSERT INTO stg.orders_hist SELECT * FROM stg.orders;
