COPY INTO stg.orders
FROM 'https://contoso.dfs.core.windows.net/lake/raw/orders.csv'
WITH (FILE_TYPE = 'CSV', FIRSTROW = 2, FIELDTERMINATOR = ',');
