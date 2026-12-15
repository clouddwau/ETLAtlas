UPDATE mart.customer_summary AS cs
JOIN (
    SELECT customer_id, SUM(amount) AS total, COUNT(*) AS n, MAX(order_date) AS last_day
    FROM sales.orders
    GROUP BY customer_id
) AS o ON o.customer_id = cs.customer_id
SET cs.lifetime_amount = o.total, cs.order_count = o.n, cs.last_order_date = o.last_day;

DELETE st
FROM staging.orders AS st
INNER JOIN sales.orders AS s ON s.order_id = st.order_id;
