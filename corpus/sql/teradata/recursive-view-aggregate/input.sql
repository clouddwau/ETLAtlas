CREATE VIEW dw.reports_v AS
WITH RECURSIVE reports (mgr_id, emp_id, salary, depth) AS (
  SELECT mgr_id, emp_id, salary, 1 FROM org.employees WHERE mgr_id IS NOT NULL
  UNION ALL
  SELECT r.mgr_id, e.emp_id, e.salary, r.depth + 1
  FROM reports r, org.employees e
  WHERE e.mgr_id = r.emp_id AND r.depth < 5
)
SELECT mgr_id, emp_id, salary, depth FROM reports;
INSERT INTO dw.dept_payroll (dept_id, headcount, total_salary)
SELECT mgr_id, COUNT(*), SUM(salary)
FROM dw.reports_v
GROUP BY mgr_id;
