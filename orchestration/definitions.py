"""Dagster orchestration: ingest -> dbt build -> data-quality checks.

How it fits together:
  1. `cms_part_d_raw` is a Python asset that runs pipeline/ingest.py. Its asset
     key matches the dbt source (cms_raw / part_d_geo_drug), so Dagster knows
     every dbt model downstream of that source depends on it.
  2. `health_dbt_models` turns each dbt model, seed and test into Dagster assets
     and checks (via dagster-dbt) and runs them with `dbt build`.
  3. `warehouse_quality_checks` runs pipeline/quality.py against the finished
     marts. A failed check fails the run.

Run the whole thing once from the terminal:
    uv run dagster job execute -m orchestration.definitions -j full_pipeline
Or open the UI (lineage graph, run history):
    uv run dagster dev -m orchestration.definitions
"""


import os

from dagster import (
    AssetCheckResult,
    AssetCheckSpec,
    AssetExecutionContext,
    AssetKey,
    AssetSelection,
    Config,
    Definitions,
    MaterializeResult,
    asset,
    define_asset_job,
    multi_asset_check,
)
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets, get_asset_key_for_model

from pipeline import ingest, quality
from pipeline.config import DBT_PROJECT_DIR, DUCKDB_PATH

# dagster-dbt runs dbt from inside transform/, so hand dbt an absolute path to the
# same warehouse file the Python steps use (profiles.yml reads DUCKDB_PATH).
os.environ["DUCKDB_PATH"] = str(DUCKDB_PATH)

DBT_TARGET = os.environ.get("DBT_TARGET", "dev")

dbt_project = DbtProject(project_dir=DBT_PROJECT_DIR, profiles_dir=DBT_PROJECT_DIR, target=DBT_TARGET)

# dagster-dbt reads dbt's manifest.json to learn the models and their lineage.
# On a fresh clone it does not exist yet, so build it with `dbt parse` once.
if not dbt_project.manifest_path.exists():
    DbtCliResource(project_dir=dbt_project).cli(["parse"], target_path=dbt_project.target_path).wait()


# ---------------------------------------------------------------- 1. ingest
class IngestConfig(Config):
    sample: bool = False  # True = load the small committed sample instead of downloading


@asset(
    key=AssetKey(["cms_raw", "part_d_geo_drug"]),
    group_name="ingest",
    description="Raw CMS Part D Prescribers by Geography and Drug (2023-2024), loaded as text into DuckDB.",
)
def cms_part_d_raw(context: AssetExecutionContext, config: IngestConfig) -> MaterializeResult:
    sample = config.sample or os.environ.get("PIPELINE_SAMPLE") == "1"
    counts = ingest.run(sample=sample)
    context.log.info(f"Loaded rows by year: {counts}")
    return MaterializeResult(
        metadata={"rows_total": sum(counts.values()), **{f"rows_{y}": n for y, n in counts.items()}, "sample": sample}
    )


# ---------------------------------------------------------------- 2. dbt build
@dbt_assets(manifest=dbt_project.manifest_path)
def health_dbt_models(context: AssetExecutionContext, dbt: DbtCliResource):
    # `dbt build` runs seeds, models and tests in dependency order.
    yield from dbt.cli(["build"], context=context).stream()


# ---------------------------------------------------------------- 3. quality checks
_STATE_SUMMARY = get_asset_key_for_model([health_dbt_models], "mart_state_year_summary")


@multi_asset_check(
    specs=[
        AssetCheckSpec(name=check.__name__.removeprefix("check_"), asset=_STATE_SUMMARY, blocking=True)
        for check in quality.CHECKS
    ],
    description="Whole-warehouse checks from pipeline/quality.py, run after dbt build.",
)
def warehouse_quality_checks():
    results = quality.run_checks()
    for check, result in zip(quality.CHECKS, results):
        yield AssetCheckResult(
            check_name=check.__name__.removeprefix("check_"),
            asset_key=_STATE_SUMMARY,
            passed=result.passed,
            metadata={"detail": result.detail},
        )
    # Every result is recorded above; then fail the step so the run shows as failed.
    failed = [r.name for r in results if not r.passed]
    if failed:
        raise Exception(f"Data-quality checks failed: {failed}")


full_pipeline = define_asset_job(
    "full_pipeline",
    selection=AssetSelection.all(),
    description="Ingest CMS data, run dbt build, then run the warehouse quality checks.",
)

defs = Definitions(
    assets=[cms_part_d_raw, health_dbt_models],
    asset_checks=[warehouse_quality_checks],
    jobs=[full_pipeline],
    resources={"dbt": DbtCliResource(project_dir=dbt_project)},
)
