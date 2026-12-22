{{ config(indexes=[{'columns': ['hour_utc'], 'unique': true}, {'columns': ['date_local']}]) }}

with generation as (
    select
        facts.hour_utc,
        sum(facts.generation_mwh) as generation_mwh,
        sum(facts.generation_mwh * types.renewable_fraction) as renewable_mwh,
        sum(facts.generation_mwh) filter (where types.category = 'wind') as wind_mwh,
        sum(facts.generation_mwh) filter (where types.category = 'solar') as solar_mwh,
        sum(facts.generation_mwh) filter (where types.category = 'fossil') as fossil_mwh
    from {{ ref('fct_generation_hourly') }} as facts
    inner join {{ ref('dim_production_type') }} as types
        on facts.production_type = types.production_type
    group by 1
),

demand as (
    select
        hour_utc,
        mean_value as load_mwh
    from {{ ref('int_power_hourly') }}
    where series_kind = 'load'
)

select
    demand.hour_utc,
    {{ local_time('demand.hour_utc') }}::date as date_local,
    extract(hour from {{ local_time('demand.hour_utc') }})::int as hour_local,
    prices.price_eur_mwh,
    demand.load_mwh,
    demand.load_mwh - generation.wind_mwh - generation.solar_mwh as residual_load_mwh,
    generation.generation_mwh,
    generation.renewable_mwh,
    generation.wind_mwh,
    generation.solar_mwh,
    generation.fossil_mwh,
    generation.renewable_mwh / nullif(demand.load_mwh, 0) as renewable_share_of_load,
    weather.temperature_c,
    weather.wind_speed_onshore_ms,
    weather.wind_speed_offshore_ms,
    weather.radiation_wm2
from demand
inner join generation on demand.hour_utc = generation.hour_utc
left join {{ ref('int_prices_hourly') }} as prices on demand.hour_utc = prices.hour_utc
left join {{ ref('int_weather_hourly') }} as weather on demand.hour_utc = weather.hour_utc
