CREATE TABLE dw.org_tree AS
SELECT emp_id, mgr_id, LEVEL AS lvl,
       SYS_CONNECT_BY_PATH(emp_name, '/') AS path,
       CONNECT_BY_ROOT emp_id AS root_id
FROM org.employees
START WITH mgr_id IS NULL
CONNECT BY PRIOR emp_id = mgr_id;
