-- The capture price is the average price that a technology earns, weighted by its own generation.
-- The capture rate compares it with the plain average price of the same hours.
with hours as (
    select
        dates.month_local,
        facts.production_type,
        facts.generation_mwh,
        market.price_eur_mwh
    from {{ ref('fct_generation_hourly') }} as facts
    inner join {{ ref('fct_market_hourly') }} as market on facts.hour_utc = market.hour_utc
    inner join {{ ref('dim_date') }} as dates on market.date_local = dates.date_local
    where market.price_eur_mwh is not null
),

monthly as (
    select
        month_local,
        production_type,
        count(*) as hours_with_data,
        sum(generation_mwh) as generation_mwh,
        avg(price_eur_mwh) as baseload_price_eur_mwh,
        sum(generation_mwh * price_eur_mwh) / nullif(sum(generation_mwh), 0)
            as capture_price_eur_mwh,
        coalesce(sum(generation_mwh) filter (where price_eur_mwh < 0), 0)
            / nullif(sum(generation_mwh), 0) as share_at_negative_prices
    from hours
    group by 1, 2
)

select
    month_local,
    production_type,
    hours_with_data,
    generation_mwh,
    baseload_price_eur_mwh,
    capture_price_eur_mwh,
    -- A ratio to an average price of zero or below has no useful meaning.
    case
        when baseload_price_eur_mwh > 0 then capture_price_eur_mwh / baseload_price_eur_mwh
    end as capture_rate,
    share_at_negative_prices
from monthly
