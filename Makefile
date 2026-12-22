# Shortcuts. Every target is a plain command you can also run by hand.
export DAGSTER_HOME := $(CURDIR)/.dagster_home

# Load ANTHROPIC_API_KEY etc. from .env if present (.env is git-ignored).
ifneq (,$(wildcard .env))
include .env
export
endif

.PHONY: setup pipeline sample-pipeline dbt-build quality docs dagster-ui ask eval charts test clean

setup:            ## install Python 3.12 + all dependencies into .venv
	uv sync

pipeline: setup   ## full run: download CMS data -> dbt build -> quality checks (via Dagster)
	@mkdir -p $(DAGSTER_HOME)
	uv run dagster job execute -m orchestration.definitions -j full_pipeline

sample-pipeline: setup  ## same steps on the small committed sample (what CI runs), no Dagster
	DUCKDB_PATH=warehouse/ci.duckdb uv run python -m pipeline.ingest --sample
	DUCKDB_PATH=warehouse/ci.duckdb uv run dbt build --project-dir transform --profiles-dir transform --target ci
	DUCKDB_PATH=warehouse/ci.duckdb uv run python -m pipeline.quality

dbt-build:        ## run dbt build only (after ingest)
	uv run dbt build --project-dir transform --profiles-dir transform

quality:          ## run the warehouse data-quality checks only
	uv run python -m pipeline.quality

docs:             ## generate and open dbt docs (lineage graph + column docs)
	uv run dbt docs generate --project-dir transform --profiles-dir transform
	uv run dbt docs serve --project-dir transform --profiles-dir transform

dagster-ui:       ## open the Dagster UI at http://localhost:3000
	@mkdir -p $(DAGSTER_HOME)
	uv run dagster dev -m orchestration.definitions

ask:              ## ask a question, e.g. make ask Q="Top 5 states by drug cost in 2024?"
	uv run python -m ask.ask_warehouse "$(Q)"

eval:             ## score the AI tool on the 20-question eval set (needs ANTHROPIC_API_KEY)
	uv run python -m ask.run_eval

charts:           ## regenerate the README charts from the marts
	uv run python -m analysis.make_charts

test:             ## Python unit tests (SQL guard + eval scorer)
	uv run pytest -q

clean:            ## delete the warehouse and dbt build output (downloaded CSVs are kept)
	rm -rf warehouse transform/target transform/logs logs
