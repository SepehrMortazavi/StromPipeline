{{
    config(
        materialized='incremental',
        unique_key=['hour_utc', 'production_type'],
        on_schema_change='fail',
        indexes=[{'columns': ['hour_utc', 'production_type'], 'unique': true}]
    )
}}

-- The load time of a reading changes only when its value changes. This filter therefore picks up
-- new hours, late corrections and backfills of old periods in the same way.
select
    hour_utc,
    production_type,
    mean_value as generation_mwh,
    loaded_at as source_loaded_at
from {{ ref('int_power_hourly') }}
where
    series_kind = 'generation'
    {% if is_incremental() %}
        and loaded_at > (
            select coalesce(max(source_loaded_at), '-infinity') from {{ this }}
        )
    {% endif %}
