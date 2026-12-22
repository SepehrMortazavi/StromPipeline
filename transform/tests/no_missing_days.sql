-- Days without any data between the first and the last loaded day. This is only a warning,
-- because two separate backfills can leave a gap on purpose.
{{ config(severity='warn') }}

select dates.date_local
from {{ ref('dim_date') }} as dates
left join {{ ref('fct_market_hourly') }} as hours on dates.date_local = hours.date_local
where hours.date_local is null
