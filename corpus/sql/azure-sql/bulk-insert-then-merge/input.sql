CREATE EXTERNAL DATA SOURCE landing_blob
WITH (TYPE = BLOB_STORAGE, LOCATION = 'https://contosolanding.blob.core.windows.net/landing');
BULK INSERT stg.customers
FROM 'customers/customers.csv'
WITH (DATA_SOURCE = 'landing_blob', FORMAT = 'CSV', FIRSTROW = 2);
MERGE dw.dim_customer AS tgt
USING stg.customers AS src ON tgt.customer_id = src.customer_id
WHEN MATCHED THEN UPDATE SET tgt.name = src.name, tgt.region = src.region
WHEN NOT MATCHED THEN INSERT (customer_id, name, region) VALUES (src.customer_id, src.name, src.region);
