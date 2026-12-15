CREATE VIEW mart.v_live_orders AS
SELECT o.order_id, o.customer_id, o.order_date, o.amount
FROM public.orders o
WHERE o.status <> 'cancelled';

CREATE MATERIALIZED VIEW mart.mv_region_sales AS
SELECT c.region, sum(v.amount) AS total_amount, count(*) AS order_count
FROM mart.v_live_orders v
JOIN public.customers c ON c.customer_id = v.customer_id
GROUP BY c.region;

REFRESH MATERIALIZED VIEW mart.mv_region_sales;

INSERT INTO mart.daily_sales (region, total_amount, order_count)
SELECT region, total_amount, order_count
FROM mart.mv_region_sales;
