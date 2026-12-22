-- One row for every local day between the first and the last day with data.
with bounds as (
    select
        min({{ local_time('hour_utc') }})::date as first_day,
        max({{ local_time('hour_utc') }})::date as last_day
    from {{ ref('int_power_hourly') }}
),

days as (
    select generate_series(first_day, last_day, interval '1 day')::date as date_local
    from bounds
)

select
    date_local,
    date_trunc('month', date_local)::date as month_local,
    extract(isodow from date_local)::int as iso_weekday,
    extract(isodow from date_local) >= 6 as is_weekend,
    (
        extract(epoch from (
            ((date_local + 1)::timestamp at time zone 'Europe/Berlin')
            - (date_local::timestamp at time zone 'Europe/Berlin')
        )) / 3600
    )::int as hours_in_day
from days
