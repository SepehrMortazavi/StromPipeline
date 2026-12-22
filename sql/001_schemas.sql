create schema if not exists raw;
create schema if not exists ops;

create table raw.power_readings (
    series_name text not null,
    measured_at timestamptz not null,
    value double precision not null,
    run_id uuid not null,
    loaded_at timestamptz not null default clock_timestamp(),
    primary key (series_name, measured_at)
);
comment on table raw.power_readings is
    'Net public electricity production, load and published indicators for Germany, one row per series and quarter hour.';

create table raw.price_readings (
    bidding_zone text not null,
    measured_at timestamptz not null,
    price_eur_mwh double precision not null,
    run_id uuid not null,
    loaded_at timestamptz not null default clock_timestamp(),
    primary key (bidding_zone, measured_at)
);
comment on table raw.price_readings is
    'Day ahead auction prices per bidding zone. The interval is one hour or a quarter hour, depending on the delivery date.';

create table raw.weather_readings (
    location_id text not null,
    measured_at timestamptz not null,
    temperature_c double precision,
    wind_speed_ms double precision,
    radiation_wm2 double precision,
    run_id uuid not null,
    loaded_at timestamptz not null default clock_timestamp(),
    primary key (location_id, measured_at)
);
comment on table raw.weather_readings is
    'Hourly weather model output for the reference locations listed in the weather_locations seed.';

create table ops.pipeline_runs (
    run_id uuid primary key,
    command text not null,
    window_start date,
    window_end date,
    status text not null check (status in ('running', 'success', 'failed')),
    started_at timestamptz not null default clock_timestamp(),
    finished_at timestamptz,
    error text
);
comment on table ops.pipeline_runs is 'One row per pipeline run, including failed runs.';

create table ops.load_audit (
    run_id uuid not null references ops.pipeline_runs (run_id),
    source text not null,
    landing_uri text not null,
    rows_received integer not null,
    rows_missing integer not null,
    rows_inserted integer not null,
    rows_updated integer not null,
    loaded_at timestamptz not null default clock_timestamp(),
    primary key (run_id, landing_uri)
);
comment on table ops.load_audit is
    'Row counts of every loaded file. Rows that are already stored with the same value are neither inserted nor updated.';

create index power_readings_loaded_at on raw.power_readings (loaded_at);
