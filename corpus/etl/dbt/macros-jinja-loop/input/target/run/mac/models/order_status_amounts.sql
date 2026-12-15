
  
    

  create  table "etlatlas_chk"."analytics"."order_status_amounts__dbt_tmp"
  
  
    as
  
  (
    

select
    customer_id,
    
    sum(case when status = 'placed' then amount else 0 end) as placed_amount,
    sum(case when status = 'shipped' then amount else 0 end) as shipped_amount

from "etlatlas_chk"."raw"."orders"
group by customer_id
  );
  