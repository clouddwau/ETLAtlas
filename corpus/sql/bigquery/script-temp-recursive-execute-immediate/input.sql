DECLARE max_depth INT64 DEFAULT 3;
SET max_depth = max_depth + 1;
CREATE TEMP TABLE org_tree AS
WITH RECURSIVE tree AS (
  SELECT unit_id, name AS path, 0 AS depth FROM ref.org_units WHERE parent_id IS NULL
  UNION ALL
  SELECT u.unit_id, CONCAT(t.path, '/', u.name), t.depth + 1
  FROM ref.org_units AS u JOIN tree AS t ON u.parent_id = t.unit_id
)
SELECT unit_id, path, depth FROM tree;
EXECUTE IMMEDIATE """
  INSERT INTO dw.org_paths (unit_id, path, depth)
  SELECT unit_id, path, depth FROM org_tree WHERE depth <= @max_depth
""" USING max_depth AS max_depth;
