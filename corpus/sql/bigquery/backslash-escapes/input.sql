CREATE OR REPLACE TABLE `dw.daily_sales` AS
SELECT o.order_date, REPLACE(c.region, '\\', '/') AS region, SUM(o.amount) AS total_amount
FROM `stg.orders` AS o JOIN `stg.customers` AS c USING (customer_id)
WHERE o.status NOT IN ("void", 'can\'t ship')
GROUP BY o.order_date, region;
