select
    production_type,
    series_name as source_name,
    category,
    renewable_fraction
from {{ ref('production_types') }}
where series_kind = 'generation'
