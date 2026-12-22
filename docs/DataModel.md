# Data model

```mermaid
erDiagram
    dim_date ||--o{ fct_market_hourly : "local day"
    dim_production_type ||--o{ fct_generation_hourly : "technology"
    fct_market_hourly ||--o{ fct_generation_hourly : "hour"
    fct_market_hourly }o--|| mart_market_daily : "summed up"
    fct_generation_hourly }o--|| mart_capture_monthly : "summed up"
```

## Layers

| Schema | Purpose | Stored as |
| :-- | :-- | :-- |
| `raw` | Values as published, one row per measurement | Tables, written by Python |
| `reference` | Meaning of the series, weather locations | Tables, loaded from CSV |
| `staging` | Selection and naming, joined with the meaning | Views |
| `intermediate` | Everything on an hourly grid | Views |
| `marts` | Tables for analysis | Tables |

## Tables for analysis

| Table | One row per | Use it for |
| :-- | :-- | :-- |
| `dim_date` | Local day | Weekdays, months, length of the day |
| `dim_production_type` | Technology | Category and renewable fraction |
| `fct_generation_hourly` | Hour and technology | Generation in detail |
| `fct_market_hourly` | Hour | Price, load, residual load, weather |
| `mart_market_daily` | Local day | Trends and reports |
| `mart_capture_monthly` | Month and technology | Market value of a technology |

All columns are described in the dbt files next to the models, and in the [published documentation](https://sepehrmortazavi.github.io/StromPipeline/models.html).

## Definitions

**Energy of an hour.** The sources publish power in MW. The mean power of an hour in MW equals the energy of that hour in MWh.

**Residual load.** Load minus wind and solar. It must be covered by other power plants, storage and imports, and it has a strong influence on the price.

**Renewable share.** Renewable generation divided by load. It can be higher than 100 percent when Germany exports electricity. Half of the generation from waste counts as renewable, as in the publications of Energy-Charts.

**Capture price.** The average price weighted by the generation of a technology:

```text
capture price = sum(generation × price) / sum(generation)
```

**Capture rate.** Capture price divided by the plain average price of the same hours. A solar capture rate of 60 percent means that solar parks earn 60 percent of the average price per MWh, because they all produce at the same time.

**Weather indicators.** Plain averages over a few reference locations, for example three wind regions at sea. They explain the direction of the market. They are not a forecast model.

## Example

Which hours had a negative price, and what did the system look like?

```sql
select
    hour_utc at time zone 'Europe/Berlin' as hour_local,
    round(price_eur_mwh::numeric, 1) as price,
    round((residual_load_mwh / 1000)::numeric, 1) as residual_load_gw,
    round((100 * renewable_share_of_load)::numeric) as renewable_percent
from marts.fct_market_hourly
where price_eur_mwh < 0
order by price_eur_mwh
limit 20;
```
