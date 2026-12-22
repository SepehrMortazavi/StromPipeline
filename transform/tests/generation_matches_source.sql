-- The incremental fact table must contain the same energy as the raw readings.
-- A difference means that the incremental filter missed a change.
with fact as (
    select hour_utc, sum(generation_mwh) as total_mwh
    from {{ ref('fct_generation_hourly') }}
    group by 1
),

source as (
    select hour_utc, sum(mean_value) as total_mwh
    from {{ ref('int_power_hourly') }}
    where series_kind = 'generation'
    group by 1
)

select
    coalesce(fact.hour_utc, source.hour_utc) as hour_utc,
    fact.total_mwh as fact_mwh,
    source.total_mwh as source_mwh
from fact
full outer join source on fact.hour_utc = source.hour_utc
where abs(coalesce(fact.total_mwh, 0) - coalesce(source.total_mwh, 0)) > 0.01
