"""Shared paths and source definitions for the pipeline.

Everything is relative to the repo root so the project runs the same way on a
laptop and in GitHub Actions.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

RAW_DIR = REPO_ROOT / "data" / "raw"
SAMPLE_CSV = REPO_ROOT / "data" / "sample" / "part_d_geo_drug_sample.csv"
DBT_PROJECT_DIR = REPO_ROOT / "transform"

# DuckDB is a single file. dbt, Dagster, the quality checks and the AI tool all
# point at the same file through this one setting.
DUCKDB_PATH = Path(os.environ.get("DUCKDB_PATH", REPO_ROOT / "warehouse" / "health.duckdb"))
if not DUCKDB_PATH.is_absolute():
    DUCKDB_PATH = REPO_ROOT / DUCKDB_PATH

# CMS "Medicare Part D Prescribers - by Geography and Drug".
# One CSV per data year; each has a National row and one row per state for
# every drug. Links come from the catalog at https://data.cms.gov/data.json.
SOURCE_FILES: dict[int, str] = {
    2023: (
        "https://data.cms.gov/sites/default/files/2025-04/"
        "9fe6b8a6-0cb9-4b7c-9760-87800da010a8/MUP_DPR_RY25_P04_V10_DY23_Geo.csv"
    ),
    2024: (
        "https://data.cms.gov/sites/default/files/2026-05/"
        "3e80b44e-5a87-4414-959a-b6a7c8c18720/MUP_DPR_RY26_P04_V10_DY24_Geo.csv"
    ),
}

RAW_SCHEMA = "raw"
RAW_TABLE = "part_d_geo_drug"
