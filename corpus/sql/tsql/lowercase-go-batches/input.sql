create table #recent (order_id int, customer_id int, amount decimal(18,2))
go
insert into #recent (order_id, customer_id, amount)
select order_id, customer_id, amount
from stg.orders
where order_date >= dateadd(day, -7, cast(getdate() as date))
Go
update f
set f.amount = r.amount
from dw.fact_sales as f
join #recent as r on r.order_id = f.order_id
go
