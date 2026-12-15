CREATE EXTERNAL DATA SOURCE landing_blob
WITH (TYPE = BLOB_STORAGE, LOCATION = 'https://contosolanding.blob.core.windows.net/landing');
BULK INSERT stg.orders
FROM 'orders/2024/orders.csv'
WITH (DATA_SOURCE = 'landing_blob', FORMAT = 'CSV', FIRSTROW = 2, FIELDTERMINATOR = ',', ROWTERMINATOR = '0x0a');
