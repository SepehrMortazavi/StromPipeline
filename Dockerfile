FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm
RUN useradd --create-home --uid 1000 strom
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY sql ./sql
COPY transform ./transform
RUN install -d -o strom /data
# dbt writes its working files to a temporary folder, so the project folder can stay read only.
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    STROM_PROJECT_DIR=/app \
    STROM_LANDING_URI=/data/landing \
    DBT_TARGET_PATH=/tmp/dbt/target \
    DBT_LOG_PATH=/tmp/dbt/logs
USER strom
ENTRYPOINT ["strom"]
CMD ["run"]
