"""Step 1 of the pipeline: get CMS files and load them into DuckDB, untouched.

Two modes:
  * full   - download the 2023 and 2024 CSVs from data.cms.gov (about 14 MB
             each, cached in data/raw/) and load every row.
  * sample - load the small CSV committed in data/sample/. CI uses this so the
             build never depends on the CMS website being up.

The raw table keeps every column as text, exactly as CMS published it. Type
casting and cleaning happen in dbt staging models, so a bad value never stops
the load and the raw layer can always be compared back to the source file.

Usage:
    uv run python -m pipeline.ingest            # full
    uv run python -m pipeline.ingest --sample   # small committed sample
"""

from __future__ import annotations

import argparse
import shutil
import urllib.request
from pathlib import Path

import duckdb

from pipeline.config import DUCKDB_PATH, RAW_DIR, RAW_SCHEMA, RAW_TABLE, SAMPLE_CSV, SOURCE_FILES

EXPECTED_COLUMNS = [
    "Prscrbr_Geo_Lvl", "Prscrbr_Geo_Cd", "Prscrbr_Geo_Desc", "Brnd_Name", "Gnrc_Name",
    "Tot_Prscrbrs", "Tot_Clms", "Tot_30day_Fills", "Tot_Drug_Cst", "Tot_Benes",
    "GE65_Sprsn_Flag", "GE65_Tot_Clms", "GE65_Tot_30day_Fills", "GE65_Tot_Drug_Cst",
    "GE65_Bene_Sprsn_Flag", "GE65_Tot_Benes", "LIS_Bene_Cst_Shr", "NonLIS_Bene_Cst_Shr",
    "Opioid_Drug_Flag", "Opioid_LA_Drug_Flag", "Antbtc_Drug_Flag", "Antpsyct_Drug_Flag",
]


def download(year: int, url: str, force: bool = False) -> Path:
    """Download one year's CSV into data/raw/ unless it is already there."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    target = RAW_DIR / f"part_d_geo_drug_{year}.csv"
    if target.exists() and not force:
        print(f"  {year}: using cached {target.relative_to(RAW_DIR.parent.parent)}")
        return target
    print(f"  {year}: downloading {url}")
    tmp = target.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "portfolio-health-pipeline"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out)
    tmp.rename(target)
    print(f"  {year}: saved {target.stat().st_size / 1e6:.1f} MB")
    return target


def check_header(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Fail early if CMS changes the file layout, instead of loading garbage."""
    cols = [
        r[0]
        for r in con.execute(
            "select column_name from (describe select * from read_csv(?, all_varchar=true, header=true))",
            [str(path)],
        ).fetchall()
    ]
    missing = [c for c in EXPECTED_COLUMNS if c not in cols]
    if missing:
        raise ValueError(f"{path.name} is missing expected columns: {missing}")


def load_full(con: duckdb.DuckDBPyConnection, force_download: bool = False) -> None:
    selects = []
    for year, url in sorted(SOURCE_FILES.items()):
        path = download(year, url, force=force_download)
        check_header(con, path)
        selects.append(
            f"""
            select {', '.join(EXPECTED_COLUMNS)},
                   '{year}' as data_year,
                   '{path.name}' as source_file
            from read_csv('{path.as_posix()}', all_varchar=true, header=true)
            """
        )
    _create_raw_table(con, " union all ".join(selects))


def load_sample(con: duckdb.DuckDBPyConnection) -> None:
    print(f"  loading committed sample {SAMPLE_CSV.name}")
    check_header(con, SAMPLE_CSV)
    _create_raw_table(
        con,
        f"""
        select {', '.join(EXPECTED_COLUMNS)}, data_year, source_file
        from read_csv('{SAMPLE_CSV.as_posix()}', all_varchar=true, header=true)
        """,
    )


def _create_raw_table(con: duckdb.DuckDBPyConnection, select_sql: str) -> None:
    con.execute(f"create schema if not exists {RAW_SCHEMA}")
    con.execute(
        f"""
        create or replace table {RAW_SCHEMA}.{RAW_TABLE} as
        select *, current_timestamp as loaded_at
        from ({select_sql})
        """
    )


def run(sample: bool = False, force_download: bool = False) -> dict[str, int]:
    """Load raw data and return row counts by year (used by Dagster metadata)."""
    DUCKDB_PATH.parent.mkdir(parents=True, exist_ok=True)
    print(f"Loading raw data into {DUCKDB_PATH}")
    with duckdb.connect(str(DUCKDB_PATH)) as con:
        if sample:
            load_sample(con)
        else:
            load_full(con, force_download=force_download)
        counts = dict(
            con.execute(
                f"select data_year, count(*) from {RAW_SCHEMA}.{RAW_TABLE} group by 1 order by 1"
            ).fetchall()
        )
    for year, n in counts.items():
        print(f"  raw.{RAW_TABLE} {year}: {n:,} rows")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", action="store_true", help="load the small committed sample instead of downloading")
    parser.add_argument("--force-download", action="store_true", help="re-download even if cached")
    args = parser.parse_args()
    run(sample=args.sample, force_download=args.force_download)


if __name__ == "__main__":
    main()
