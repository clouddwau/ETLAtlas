INSERT INTO etl.load_log (table_name, message, logged_at)
VALUES ('dw.fact_sales', 'Loaded from stg.orders; \
deduplicated by order_id', SYSDATETIME())
