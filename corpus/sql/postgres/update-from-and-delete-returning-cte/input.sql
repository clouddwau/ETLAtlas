UPDATE mart.customer_summary AS cs
SET lifetime_amount = o.total, order_count = o.n, last_order_date = o.last_day
FROM (
    SELECT customer_id, sum(amount) AS total, count(*) AS n, max(order_date) AS last_day
    FROM public.orders
    GROUP BY customer_id
) AS o
WHERE o.customer_id = cs.customer_id;

WITH moved AS (
    DELETE FROM staging.orders
    WHERE status = 'shipped'
    RETURNING order_id, customer_id, order_date, amount, status
)
INSERT INTO public.orders (order_id, customer_id, order_date, amount, status)
SELECT order_id, customer_id, order_date, amount, status
FROM moved;
