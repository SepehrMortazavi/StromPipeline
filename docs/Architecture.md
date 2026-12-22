# Architecture

## Overview

The pipeline is one container with one command. A run has a date window and always performs the same steps:

```mermaid
sequenceDiagram
    participant S as Schedule
    participant P as Python
    participant A as Public APIs
    participant L as Landing zone
    participant D as PostgreSQL
    participant T as dbt
    S->>P: strom run
    P->>D: apply missing migrations, record the run
    loop every source and every 31 days
        P->>A: request
        A->>P: response
        P->>L: store unchanged
        P->>P: check the contract
        P->>D: write new and changed rows, record the counts
    end
    P->>T: check freshness, build and test
    T->>D: update models
    P->>D: record success or failure
```

## Landing zone

Each response is stored as a compressed file before it is read:

```text
power/fetched=20261222T053012123456Z/2026-12-19.2026-12-21.json.gz
```

The name starts with the time of the request. `strom replay` loads all files in this order, so later corrections replace earlier values, exactly as in the original runs. This makes it possible to change the raw tables or fix an error in the parser without asking the API for years of data again.

The landing zone is a local folder or an S3 location. The rest of the code does not know which one is in use.

## Loading

Rows are copied into a temporary table and then merged into the raw table. Three properties matter:

* **Repeatable.** The primary key is the natural key of the measurement. A second load of the same file inserts nothing.
* **Corrections are visible.** An existing row is only touched if its value changed. The column `loaded_at` therefore says when a value last changed, not when it was last seen.
* **All or nothing.** The rows of a file and its entry in the audit table are written in one transaction.

The daily run loads the last three days again, because the publishers correct their values for some time.

## Incremental model

The largest table, `fct_generation_hourly`, is built incrementally. A common filter for this is "newer than the newest hour in the table". That filter silently misses backfills and late corrections. Here the filter uses `loaded_at`. It finds every hour with a changed reading, no matter how old the hour is, and calculates the whole hour again. The test `generation_matches_source` compares the result with the raw data on every run.

## Time

* All timestamps are stored in UTC. Local time is only used for days and months.
* A day in Germany has 23 or 25 hours when the clock changes. The table `dim_date` holds the expected number, and the completeness test uses it.
* The hour from 2:00 to 3:00 exists twice in October. Grouping happens in UTC, so both hours stay separate.
* Prices have been published per quarter hour since October 2025 and per hour before. Both become one row per hour.
* Open-Meteo reports radiation as the mean of the preceding hour. The staging model moves the value to the hour in which the radiation was received.

## Observability

| Table | Content |
| :-- | :-- |
| `ops.pipeline_runs` | Every run with its window, duration, status and error message |
| `ops.load_audit` | Rows received, missing, inserted and updated for each file |
| schema `failures` | The rows that failed the latest data tests |

Logs are written for people by default and as JSON lines if `STROM_JSON_LOGS` is set.
