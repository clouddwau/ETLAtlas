INSERT INTO dw.dept_payroll (dept_id, headcount, total_salary)
SELECT dept_id, COUNT(*), SUM(salary)
FROM org.employees
WHERE LEVEL <= 3
START WITH emp_id = 1
CONNECT BY NOCYCLE PRIOR emp_id = mgr_id
GROUP BY dept_id;
