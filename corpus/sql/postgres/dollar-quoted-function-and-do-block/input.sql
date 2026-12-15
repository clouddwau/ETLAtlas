CREATE OR REPLACE FUNCTION mart.refresh_daily_sales(p_day date) RETURNS integer
LANGUAGE plpgsql AS $fn$
DECLARE
    n integer;
BEGIN
    DELETE FROM mart.daily_sales WHERE order_date = p_day;
    INSERT INTO mart.daily_sales (order_date, region, total_amount, order_count)
    SELECT o.order_date, c.region, sum(o.amount), count(*)
    FROM public.orders o
    JOIN public.customers c USING (customer_id)
    WHERE o.order_date = p_day
    GROUP BY o.order_date, c.region;
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END;
$fn$;

DO $$
BEGIN
    INSERT INTO mart.audit_log (logged_at, message)
    SELECT now(), 'orders: ' || count(*)
    FROM public.orders;
END
$$;

SELECT mart.refresh_daily_sales(DATE '2024-01-15');
