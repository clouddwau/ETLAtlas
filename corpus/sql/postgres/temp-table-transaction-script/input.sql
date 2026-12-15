BEGIN;

CREATE TEMP TABLE tmp_region_totals ON COMMIT DROP AS
SELECT c.region, sum(o.amount) AS total_amount, count(*) AS order_count
FROM public.orders o
JOIN public.customers c ON c.customer_id = o.customer_id
GROUP BY c.region;

INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
SELECT current_date, region, total_amount, order_count
FROM tmp_region_totals;

COMMIT;
