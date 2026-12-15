EXECUTE IMMEDIATE $$
DECLARE
  cutoff DATE DEFAULT '2024-06-30';
BEGIN
  TRUNCATE TABLE dw.daily_sales;
  INSERT INTO dw.daily_sales (order_date, region, total_amount, order_count)
  SELECT o.order_date, c.region, SUM(o.amount), COUNT(*)
  FROM stg.orders o JOIN stg.customers c ON c.customer_id = o.customer_id
  WHERE o.order_date <= :cutoff
  GROUP BY o.order_date, c.region;
  RETURN 'loaded';
END;
$$;
CREATE OR REPLACE VIEW dw.v_org_paths AS
WITH RECURSIVE tree (unit_id, path, depth) AS (
  SELECT unit_id, name, 0 FROM ref.org_units WHERE parent_id IS NULL
  UNION ALL
  SELECT u.unit_id, t.path || '/' || u.name, t.depth + 1
  FROM ref.org_units u JOIN tree t ON u.parent_id = t.unit_id
)
SELECT unit_id, path, depth FROM tree;
