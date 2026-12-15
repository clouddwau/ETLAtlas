MERGE dw.dim_customer AS tgt
USING (SELECT customer_id, name, region FROM dbo.customers) AS src
    ON tgt.customer_id = src.customer_id
WHEN MATCHED THEN
    UPDATE SET tgt.name = src.name, tgt.region = src.region
WHEN NOT MATCHED BY TARGET THEN
    INSERT (customer_id, name, region, is_current)
    VALUES (src.customer_id, src.name, src.region, 1)
OUTPUT inserted.customer_id, inserted.name, $action
    INTO dw.customer_audit (customer_id, name, change_action);
