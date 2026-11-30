CREATE OR REPLACE TABLE `contoso-dw.dw.daily_sales` AS
SELECT o.order_date, c.region, SUM(o.amount) AS total_amount, COUNT(*) AS order_count
FROM `contoso-dw.stg.orders` AS o
JOIN `contoso-dw`.stg.customers AS c USING (customer_id)
GROUP BY o.order_date, c.region;
