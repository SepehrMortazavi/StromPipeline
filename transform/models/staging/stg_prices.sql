select
    measured_at,
    price_eur_mwh
from {{ source('raw', 'price_readings') }}
where bidding_zone = 'DE-LU'
