COPY stg.orders (order_id, customer_id, order_date, amount, status)
FROM 's3://contoso-lake/raw/orders/'
IAM_ROLE 'arn:aws:iam::123456789012:role/etl-redshift'
FORMAT AS PARQUET;
