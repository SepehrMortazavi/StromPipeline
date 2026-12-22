# Decisions

Short notes on the choices that shaped the project, including what speaks against them.

## One container and a schedule, no orchestrator

The pipeline has one linear flow and runs once a day. Airflow or Dagster would add a server, a database and their own maintenance for a problem that a schedule solves. The price is that there is no user interface for runs. The tables in the schema `ops` and the alert email replace it. With several dependent pipelines the answer would be different.

## PostgreSQL as the warehouse

One year of data is almost 900,000 raw rows. PostgreSQL handles this easily, runs the same way on a laptop and in the cloud, and can be tested in CI without imitations. A column store such as BigQuery or Snowflake becomes interesting at a size that this data will not reach.

## Load first, transform later

Python only checks and stores. All business rules live in dbt, where they are versioned, documented and tested together. A new definition of a metric does not require a new download.

## Own generic tests instead of a package

Two small macros replace the dbt utils package. This avoids a dependency that has to be downloaded on every build.

## Synthetic sample data

The tests need complete days, clock changes and errors on demand. A generator with fixed seeds provides them without a network connection and without load on the public APIs. The risk is that the generator and the real API drift apart. The fixtures with real responses and the daily run with real data cover this risk.

## A public subnet for the task

The task needs the internet for the APIs. A private subnet would need a NAT gateway, which costs more than the rest of the stack together. The task has a public address instead, and its security group allows no inbound connection. The database is in a private subnet.

## A moving image tag

The scheduled task always uses the image tag `release`. A deployment is therefore only a push to the registry, and the role for GitHub needs no other permission. Every image also has the commit as a tag, so an older version can be restored by moving the tag back.
