INSERT INTO dw.fact_sales (order_id, customer_key, order_date, amount)
SELECT lo.order_id, d.customer_key, lo.order_date, lo.amount
FROM dw.dim_customer AS d
cross apply (
    SELECT TOP (1) o.order_id, o.order_date, o.amount
    FROM stg.orders AS o
    WHERE o.customer_id = d.customer_id
    ORDER BY o.order_date DESC
) AS lo
WHERE d.is_current = 1
UPDATE d
SET d.valid_from = fo.first_order_date
FROM dw.dim_customer AS d
outer apply (SELECT MIN(o.order_date) AS first_order_date FROM stg.orders AS o WHERE o.customer_id = d.customer_id) AS fo
WHERE fo.first_order_date IS NOT NULL
