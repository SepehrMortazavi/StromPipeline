select
    hours.date_local,
    dates.month_local,
    dates.is_weekend,
    count(*) as hours_with_data,
    avg(hours.price_eur_mwh) as price_mean_eur_mwh,
    min(hours.price_eur_mwh) as price_min_eur_mwh,
    max(hours.price_eur_mwh) as price_max_eur_mwh,
    count(*) filter (where hours.price_eur_mwh < 0) as negative_price_hours,
    sum(hours.load_mwh) / 1000 as load_gwh,
    sum(hours.generation_mwh) / 1000 as generation_gwh,
    sum(hours.wind_mwh) / 1000 as wind_gwh,
    sum(hours.solar_mwh) / 1000 as solar_gwh,
    sum(hours.fossil_mwh) / 1000 as fossil_gwh,
    sum(hours.renewable_mwh) / nullif(sum(hours.load_mwh), 0) as renewable_share_of_load,
    avg(hours.temperature_c) as temperature_mean_c
from {{ ref('fct_market_hourly') }} as hours
inner join {{ ref('dim_date') }} as dates on hours.date_local = dates.date_local
group by 1, 2, 3
