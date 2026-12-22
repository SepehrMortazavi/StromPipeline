-- Prices are published per hour or per quarter hour, depending on the delivery date.
-- The mean brings both to one row per hour.
select
    {{ utc_hour('measured_at') }} as hour_utc,
    avg(price_eur_mwh) as price_eur_mwh
from {{ ref('stg_prices') }}
group by 1
