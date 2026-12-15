DELIMITER //

CREATE PROCEDURE mart.refresh_customer_summary()
BEGIN
    DELETE FROM mart.customer_summary;
    INSERT INTO mart.customer_summary (customer_id, name, region, lifetime_amount, order_count, last_order_date)
    SELECT c.customer_id, c.name, c.region, SUM(o.amount), COUNT(o.order_id), MAX(o.order_date)
    FROM sales.customers c
    LEFT JOIN sales.orders o ON o.customer_id = c.customer_id
    GROUP BY c.customer_id, c.name, c.region;
END

//

DELIMITER ;

CALL mart.refresh_customer_summary();
