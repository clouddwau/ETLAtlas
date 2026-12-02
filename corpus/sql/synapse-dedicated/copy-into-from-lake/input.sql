COPY INTO stg.orders (order_id, customer_id, order_date, amount, status)
FROM 'https://contoso.blob.core.windows.net/lake/raw/orders/*.parquet'
WITH (FILE_TYPE = 'PARQUET', CREDENTIAL = (IDENTITY = 'Managed Identity'));
