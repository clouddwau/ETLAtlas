CREATE OR REPLACE VIEW mart.v_live_orders SECURITY DEFINER AS
SELECT o.order_id, o.customer_id, o.order_date, o.amount
FROM sales.orders o
WHERE o.status <> 'cancelled';

INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
SELECT v.order_date, c.region, sum(v.amount), CAST(count(*) AS integer)
FROM mart.v_live_orders v
JOIN sales.customers c ON c.customer_id = v.customer_id
GROUP BY v.order_date, c.region;
