-- Radiation is published as the mean of the preceding hour. The value for 11:00 therefore belongs
-- to the hour that starts at 10:00. Temperature and wind are momentary values and stay in place.
with readings as (
    select
        location_id,
        measured_at,
        temperature_c,
        wind_speed_ms,
        lead(measured_at) over by_location as next_measured_at,
        lead(radiation_wm2) over by_location as next_radiation_wm2
    from {{ source('raw', 'weather_readings') }}
    window by_location as (partition by location_id order by measured_at)
)

select
    location_id,
    measured_at as hour_utc,
    temperature_c,
    wind_speed_ms,
    case
        when next_measured_at = measured_at + interval '1 hour' then next_radiation_wm2
    end as radiation_wm2
from readings
