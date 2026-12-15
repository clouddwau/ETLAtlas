INSERT INTO dw.org_paths (emp_id, mgr_id, lvl, path, root_id)
WITH tree (emp_id, mgr_id, lvl, path, root_id) AS (
  SELECT emp_id, mgr_id, 1, '/' || emp_name, emp_id
  FROM org.employees
  WHERE mgr_id IS NULL
  UNION ALL
  SELECT e.emp_id, e.mgr_id, t.lvl + 1, t.path || '/' || e.emp_name, t.root_id
  FROM org.employees e
  JOIN tree t ON e.mgr_id = t.emp_id
)
SELECT emp_id, mgr_id, lvl, path, root_id FROM tree;
