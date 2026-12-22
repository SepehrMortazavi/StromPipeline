{# Convert a timestamp to German local time. Daylight saving time is handled by PostgreSQL. #}
{% macro local_time(column) -%}
    ({{ column }} at time zone 'Europe/Berlin')
{%- endmacro %}

{# Truncate to the full hour in UTC, so that the repeated hour in October stays two hours. #}
{% macro utc_hour(column) -%}
    date_trunc('hour', {{ column }}, 'UTC')
{%- endmacro %}
