CREATE TABLE mart.latest_orders AS
SELECT order_id, customer_id, order_date, amount,
       row_number() OVER (PARTITION BY customer_id ORDER BY order_date DESC, order_id DESC) AS recency_rank,
       sum(amount) OVER (PARTITION BY customer_id) AS customer_total
FROM public.orders;

INSERT INTO mart.customer_summary (customer_id, lifetime_amount, last_order_date)
SELECT customer_id, customer_total, order_date
FROM mart.latest_orders
WHERE recency_rank = 1;
