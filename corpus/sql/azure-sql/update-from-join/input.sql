UPDATE d
SET d.region = c.region
FROM dw.dim_customer AS d
INNER JOIN dbo.customers AS c ON c.customer_id = d.customer_id
WHERE d.is_current = 1;
