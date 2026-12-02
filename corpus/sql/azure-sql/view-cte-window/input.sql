CREATE VIEW dw.v_latest_order AS
WITH ranked AS (
    SELECT o.customer_id, o.order_id, o.amount,
           ROW_NUMBER() OVER (PARTITION BY o.customer_id ORDER BY o.order_date DESC) AS rn
    FROM dbo.orders AS o
)
SELECT r.customer_id, r.order_id, r.amount
FROM ranked AS r
WHERE r.rn = 1;
