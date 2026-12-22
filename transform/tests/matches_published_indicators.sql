-- Our own residual load and renewable share must agree with the values that Energy-Charts
-- publishes. This checks the classification of the technologies against an independent result.
{{ config(warn_if='>0', error_if='>24') }}

with published as (
    select
        hour_utc,
        max(mean_value) filter (where series_name = 'Residual load') as residual_load_mwh,
        max(mean_value) filter (where series_name = 'Renewable share of load') / 100
            as renewable_share
    from {{ ref('int_power_hourly') }}
    where series_kind = 'indicator'
    group by 1
)

select
    market.hour_utc,
    market.residual_load_mwh,
    published.residual_load_mwh as published_residual_load_mwh,
    market.renewable_share_of_load,
    published.renewable_share as published_renewable_share
from {{ ref('fct_market_hourly') }} as market
inner join published on market.hour_utc = published.hour_utc
where
    abs(market.residual_load_mwh - published.residual_load_mwh) > 50
    or abs(market.renewable_share_of_load - published.renewable_share) > 0.01
