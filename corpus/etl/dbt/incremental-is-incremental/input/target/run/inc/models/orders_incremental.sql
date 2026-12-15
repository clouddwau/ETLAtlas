
      
        
        
        delete from "etlatlas_chk"."analytics"."orders_incremental" as DBT_INTERNAL_DEST
        where (order_id) in (
            select distinct order_id
            from "orders_incremental__dbt_tmp134911782947" as DBT_INTERNAL_SOURCE
        );

    

    insert into "etlatlas_chk"."analytics"."orders_incremental" ("order_id", "customer_id", "order_date", "amount", "updated_at")
    (
        select "order_id", "customer_id", "order_date", "amount", "updated_at"
        from "orders_incremental__dbt_tmp134911782947"
    )
  