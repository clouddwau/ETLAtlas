-- Applied between the first and the second `dbt snapshot`, so the snapshot closes one row and opens another.
UPDATE raw.customers SET region = 'apac', updated_at = '2024-02-01 09:00' WHERE customer_id = 1;
