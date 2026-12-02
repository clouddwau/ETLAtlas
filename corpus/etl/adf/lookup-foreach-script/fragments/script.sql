TRUNCATE TABLE stg.orders;
INSERT INTO stg.orders SELECT * FROM dbo.orders;
