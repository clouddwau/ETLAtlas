CREATE TABLE mart.customer_totals (
    customer_id integer PRIMARY KEY,
    total_amount numeric(18,2) NOT NULL,
    order_count integer NOT NULL,
    last_order_date date
);

INSERT INTO mart.customer_totals AS t (customer_id, total_amount, order_count, last_order_date)
SELECT customer_id, sum(amount), count(*), max(order_date)
FROM public.orders
GROUP BY customer_id
ON CONFLICT (customer_id) DO UPDATE
SET total_amount = t.total_amount + EXCLUDED.total_amount,
    order_count = t.order_count + EXCLUDED.order_count,
    last_order_date = greatest(t.last_order_date, EXCLUDED.last_order_date);
