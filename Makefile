.PHONY: help setup check test demo report clean

help:
	@echo "setup   install the project and its development tools"
	@echo "check   run the linter, the formatter check and the type checker"
	@echo "test    run all tests, needs a running database (docker compose up -d db)"
	@echo "demo    run the pipeline with sample data and write the report to site/"
	@echo "clean   stop the containers and delete their data"

setup:
	uv sync --all-extras

check:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test:
	uv run pytest --cov=strompipeline

demo:
	docker compose run --rm pipeline run --sample --days 60
	docker compose run --rm --user root pipeline report --out /site

clean:
	docker compose down --volumes
