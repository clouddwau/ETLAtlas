LOGON tdpid/etl_user,etl_password;
DATABASE stg;
BEGIN LOADING stg.orders_load
  ERRORFILES stg.orders_load_err1, stg.orders_load_err2;
DEFINE order_id (INTEGER),
       customer_id (INTEGER),
       status (CHAR(10))
  FILE = /data/in/orders.dat;
INSERT INTO stg.orders_load (order_id, customer_id, status)
VALUES (:order_id, :customer_id, :status);
END LOADING;
LOGOFF;
