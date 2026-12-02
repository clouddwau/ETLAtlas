MERGE INTO dw.dim_customer AS t
USING (
    SELECT customer_id, name, region
    FROM stg.customers
    QUALIFY ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY updated_at DESC) = 1
) AS s
ON t.customer_id = s.customer_id
WHEN MATCHED THEN UPDATE SET t.name = s.name, t.region = s.region
WHEN NOT MATCHED THEN INSERT (customer_id, name, region, is_current)
    VALUES (s.customer_id, s.name, s.region, TRUE);
