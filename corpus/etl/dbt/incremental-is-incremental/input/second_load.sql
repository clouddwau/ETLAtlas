-- Applied between the first and the second `dbt build`, so the second run takes the is_incremental() branch.
INSERT INTO raw.orders VALUES (14, 3, '2024-01-06', 55.00, 'placed', '2024-01-08 08:00');
UPDATE raw.orders SET amount = 95.00, updated_at = '2024-01-08 09:00' WHERE order_id = 11;
