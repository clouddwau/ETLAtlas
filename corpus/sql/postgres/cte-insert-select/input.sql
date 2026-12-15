WITH live AS (
    SELECT order_id, customer_id, order_date, amount
    FROM public.orders
    WHERE status <> 'cancelled'
), by_day AS (
    SELECT l.order_date, c.region, sum(l.amount) AS total_amount, count(*) AS order_count
    FROM live l
    JOIN public.customers c ON c.customer_id = l.customer_id
    GROUP BY l.order_date, c.region
)
INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
SELECT order_date, region, total_amount, order_count
FROM by_day;
