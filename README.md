# StromPipeline

[![CI](https://github.com/SepehrMortazavi/StromPipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/SepehrMortazavi/StromPipeline/actions/workflows/ci.yml)
[![Daily report](https://github.com/SepehrMortazavi/StromPipeline/actions/workflows/daily.yml/badge.svg)](https://github.com/SepehrMortazavi/StromPipeline/actions/workflows/daily.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A scheduled data pipeline for the German electricity market. It loads generation, prices and weather from public APIs, stores them in PostgreSQL, models them with dbt and checks their quality on every run.

**[Open the live report](https://sepehrmortazavi.github.io/StromPipeline/)** · [Model documentation](https://sepehrmortazavi.github.io/StromPipeline/models.html)

![Daily price and generation, drawn from sample data](docs/images/overview.svg)

*The image shows synthetic sample data. The live report shows real data.*

## Questions it answers

* How much of the German electricity demand is covered by renewable sources, per hour, day and month?
* When does the price fall below zero, and how often?
* What does a solar or wind park really earn? The **capture rate** compares the price at the hours of its own production with the average price.

## How it works

```mermaid
flowchart LR
    A[Energy-Charts API<br>generation and prices] --> C
    B[Open-Meteo API<br>weather] --> C
    L[CSV files<br>locations and technologies] --> C
    C[Python<br>fetch and check contract] --> D[(Landing zone<br>folder or S3)]
    D --> E[(PostgreSQL<br>raw tables)]
    E --> F[dbt<br>staging, intermediate, marts]
    F --> G[Data tests]
    G --> H[HTML report]
```

1. **Fetch.** The client waits as long as the API asks for and repeats failed requests.
2. **Land.** Every response is stored unchanged, so the database can be rebuilt without calling the API again.
3. **Check.** The structure, the units and the timeline of each response must match a strict contract. Otherwise nothing is loaded.
4. **Load.** New and corrected values are written in one transaction. Loading the same period twice changes nothing.
5. **Model.** dbt builds a small star schema and two summary tables.
6. **Test.** If a data test fails, the run fails, and the tables that depend on it are not updated.

More detail: [Architecture](docs/Architecture.md) · [Data model](docs/DataModel.md) · [Decisions](docs/Decisions.md) · [Deployment](docs/Deployment.md)

## Try it

You need Docker. No account and no API key is required.

```bash
git clone https://github.com/SepehrMortazavi/StromPipeline.git
cd StromPipeline

# with synthetic data, works offline
docker compose run --rm pipeline run --sample --days 60

# or with real data, in a database of its own
docker compose down --volumes
docker compose run --rm pipeline run --days 30

# write the report to site/index.html
docker compose run --rm --user root pipeline report --out /site
```

Load any period:

```bash
docker compose run --rm pipeline run --start 2026-01-01 --end 2026-06-30
```

Then look at the result with any SQL client on `localhost:5432`, for example:

```sql
select month_local, round(capture_rate::numeric, 2) as capture_rate
from marts.mart_capture_monthly
where production_type = 'solar'
order by month_local;
```

## Data quality

| Level | What is checked | What happens on failure |
| :-- | :-- | :-- |
| Contract | Structure, units, order of timestamps, number of locations | Nothing is loaded, the run fails |
| Freshness | Age of the newest value per source | Warning after 36 hours, failure after 72 |
| Tables | Keys, relations, allowed values and ranges | The run fails, dependent tables stay as they were |
| Completeness | 23, 24 or 25 hours per local day, four readings per hour | Warning, failure when more than three days are affected |
| Reconciliation | Totals of the fact table against the raw data | The run fails |
| External check | Own renewable share and residual load against the values published by Energy-Charts | Warning, failure when more than 24 hours are affected |

The external check matters because the published share cannot be reproduced with the obvious classification. If waste counts as not renewable, the result is about one percentage point too low. Only with half of the electricity from waste does it match. This rule is part of the classification table and is tested with real values.

## Development

```bash
make setup    # needs uv, see https://docs.astral.sh/uv
docker compose up -d db
export STROM_DB_PASSWORD=local
make check test
```

The tests run the whole pipeline against a real PostgreSQL server. They cover a repeated run, a late correction, a clock change, a failed quality check and a full rebuild from the landing zone.

| Folder | Content |
| :-- | :-- |
| `src/strompipeline` | Python package: clients, contracts, loader, report, command line |
| `sql` | Definition of the raw tables |
| `transform` | dbt project: models, reference data, tests |
| `infra` | Terraform for AWS |
| `tests` | Unit tests and integration tests |

## Operation

Two schedules are included:

* **GitHub Actions** loads the last five weeks every morning, runs all checks and publishes the live report. This needs no cloud account.
* **AWS** is prepared as Terraform code: a daily container task on ECS Fargate, PostgreSQL on RDS, the landing zone on S3 and an email if a run fails. The code is checked in CI. It is not running permanently, because that would cost money. See [Deployment](docs/Deployment.md).

## Data sources

| Source | Data | License |
| :-- | :-- | :-- |
| [Energy-Charts](https://energy-charts.info), Fraunhofer ISE | Generation and load | CC BY 4.0 |
| Bundesnetzagentur, [SMARD.de](https://www.smard.de), through Energy-Charts | Day ahead prices | CC BY 4.0 |
| [Open-Meteo](https://open-meteo.com) | Weather | CC BY 4.0, free API for non commercial use |

The data is not part of this repository, except for a few values in `tests/fixtures`.

## License

The code is available under the [MIT License](LICENSE). The licenses of the data sources apply to the data.
