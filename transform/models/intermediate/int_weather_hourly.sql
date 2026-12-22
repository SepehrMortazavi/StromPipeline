select
    weather.hour_utc,
    avg(weather.temperature_c) filter (where locations.represents = 'demand') as temperature_c,
    avg(weather.wind_speed_ms) filter (
        where locations.represents = 'wind_onshore'
    ) as wind_speed_onshore_ms,
    avg(weather.wind_speed_ms) filter (
        where locations.represents = 'wind_offshore'
    ) as wind_speed_offshore_ms,
    avg(weather.radiation_wm2) filter (where locations.represents = 'solar') as radiation_wm2
from {{ ref('stg_weather') }} as weather
inner join {{ ref('weather_locations') }} as locations
    on weather.location_id = locations.location_id
group by 1
