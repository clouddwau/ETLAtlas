CREATE EXTERNAL TABLE spectrum.orders_curated (
  order_id INT,
  order_date DATE,
  amount DECIMAL(18,2),
  region VARCHAR(20)
)
STORED AS PARQUET
LOCATION 's3://contoso-lake/curated/orders/';
INSERT INTO spectrum.orders_curated
SELECT o.order_id, o.order_date, o.amount, c.region
FROM stg.orders AS o
JOIN stg.customers AS c ON c.customer_id = o.customer_id;
UNLOAD ('SELECT order_date, region, total_amount FROM dw.daily_sales WHERE order_date >= ''2024-01-01''')
TO 's3://contoso-lake/export/daily_sales_'
IAM_ROLE 'arn:aws:iam::123456789012:role/etl-redshift'
PARQUET PARTITION BY (region);
CREATE MATERIALIZED VIEW dw.mv_events_daily AS
SELECT event_id, user_id, CAST(event_ts AT TIME ZONE 'UTC' AS DATE) AS event_date
FROM raw.events;
REFRESH MATERIALIZED VIEW dw.mv_events_daily;
GRANT SELECT ON dw.mv_events_daily TO GROUP analysts;
