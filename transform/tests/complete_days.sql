-- A day with data must have all of its hours: 23, 24 or 25. The most recent day may be incomplete.
{{ config(warn_if='>0', error_if='>3') }}

select
    dates.date_local,
    dates.hours_in_day,
    count(*) as hours_with_data
from {{ ref('dim_date') }} as dates
inner join {{ ref('fct_market_hourly') }} as hours on dates.date_local = hours.date_local
where dates.date_local < (select max(date_local) from {{ ref('dim_date') }})
group by 1, 2
having count(*) <> dates.hours_in_day
