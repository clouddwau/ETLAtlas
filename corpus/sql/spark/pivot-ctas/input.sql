CREATE TABLE mart.region_status_amounts AS
SELECT * FROM (
    SELECT c.region, o.status, o.amount
    FROM sales.orders o
    JOIN sales.customers c ON c.customer_id = o.customer_id
) PIVOT (
    SUM(amount) FOR status IN ('shipped' AS shipped, 'pending' AS pending, 'cancelled' AS cancelled)
);
