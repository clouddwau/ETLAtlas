UNLOAD ('SELECT order_date, SUM(amount) AS total_amount FROM dw.fact_sales GROUP BY order_date')
TO 's3://contoso-lake/exports/daily_sales_'
IAM_ROLE 'arn:aws:iam::123456789012:role/etl-redshift'
FORMAT AS PARQUET;
