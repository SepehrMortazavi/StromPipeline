select
    readings.series_name,
    types.series_kind,
    types.production_type,
    readings.measured_at,
    readings.value,
    readings.loaded_at
from {{ source('raw', 'power_readings') }} as readings
inner join {{ ref('production_types') }} as types
    on readings.series_name = types.series_name
