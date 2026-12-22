-- The mean power of an hour in MW equals the energy of that hour in MWh.
select
    {{ utc_hour('measured_at') }} as hour_utc,
    series_name,
    series_kind,
    production_type,
    avg(value) as mean_value,
    count(*) as readings,
    max(loaded_at) as loaded_at
from {{ ref('stg_power') }}
group by 1, 2, 3, 4
