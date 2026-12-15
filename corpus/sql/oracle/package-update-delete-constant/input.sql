CREATE OR REPLACE PACKAGE dw.customer_pkg AS
  c_closed CONSTANT VARCHAR2(10) := 'CLOSED';
  PROCEDURE close_inactive;
END customer_pkg;
/
CREATE OR REPLACE PACKAGE BODY dw.customer_pkg AS
  PROCEDURE close_inactive IS
  BEGIN
    UPDATE dw.dim_customer d
       SET d.valid_to = TRUNC(SYSDATE), d.is_current = 0
     WHERE EXISTS (SELECT 1 FROM stg.customers c
                    WHERE c.customer_id = d.customer_id AND c.region = c_closed);
    DELETE FROM etl.control WHERE table_name = 'dim_customer';
    COMMIT;
  END close_inactive;
END customer_pkg;
/
BEGIN
  dw.customer_pkg.close_inactive;
END;
/
