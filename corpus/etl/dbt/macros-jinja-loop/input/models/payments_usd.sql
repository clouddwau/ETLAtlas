select
    payment_id,
    order_id,
    method,
    {{ cents_to_dollars('amount_cents') }} as amount_usd
from {{ source('shop', 'payments') }}
