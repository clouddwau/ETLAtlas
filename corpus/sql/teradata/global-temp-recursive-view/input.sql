CREATE GLOBAL TEMPORARY TABLE gt_org_paths (
  emp_id INTEGER,
  mgr_id INTEGER,
  lvl INTEGER
) PRIMARY INDEX (emp_id)
ON COMMIT PRESERVE ROWS;
CREATE VIEW dw.org_tree_v AS
WITH RECURSIVE tree (emp_id, mgr_id, lvl) AS (
  SELECT emp_id, mgr_id, 0 FROM org.employees WHERE mgr_id IS NULL
  UNION ALL
  SELECT e.emp_id, e.mgr_id, t.lvl + 1
  FROM tree t, org.employees e
  WHERE e.mgr_id = t.emp_id AND t.lvl < 10
)
SELECT emp_id, mgr_id, lvl FROM tree;
INSERT INTO gt_org_paths (emp_id, mgr_id, lvl)
SELECT emp_id, mgr_id, lvl FROM dw.org_tree_v;
