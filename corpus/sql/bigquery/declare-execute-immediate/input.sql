DECLARE run_date DATE DEFAULT DATE '2024-01-01';
SET run_date = DATE_SUB(run_date, INTERVAL 1 DAY);
EXECUTE IMMEDIATE FORMAT("""
  INSERT INTO stg.orders (order_id, amount)
  SELECT order_id, amount FROM raw.orders WHERE order_date = '%t'
""", run_date);
