MERGE dw.dim_customer AS tgt
USING (SELECT customer_id, name, region FROM dbo.customers) AS src
    ON tgt.customer_id = src.customer_id
WHEN MATCHED AND (tgt.name <> src.name OR tgt.region <> src.region) THEN
    UPDATE SET tgt.name = src.name, tgt.region = src.region
WHEN NOT MATCHED BY TARGET THEN
    INSERT (customer_id, name, region, valid_from, is_current)
    VALUES (src.customer_id, src.name, src.region, CAST(GETDATE() AS date), 1);
