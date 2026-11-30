INSERT OVERWRITE TABLE stg.orders
SELECT * FROM raw.orders VERSION AS OF 12
WHERE status <> 'void';
