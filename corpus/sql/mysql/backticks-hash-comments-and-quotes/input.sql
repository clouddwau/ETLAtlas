# feed the daily mart; a hash comment runs to the end of the line
INSERT INTO `mart`.`daily_sales` (`order_date`, `region`, `total_amount`, `order_count`) /* column list done */
SELECT o.`order_date`, c.`region`, SUM(o.`amount`--1), COUNT(*)  -- amount--1 is amount + 1 in MySQL
FROM `sales`.`orders` AS o
JOIN `sales`.`customers` AS c ON c.`customer_id` = o.`customer_id`
WHERE c.`name` <> 'O''Brien' AND c.`email` <> "a\"b@example.com" AND c.`email` <> 'x\'y'
GROUP BY o.`order_date`, c.`region`;
