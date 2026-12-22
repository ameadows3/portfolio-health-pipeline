"""Build the small sample CSV that CI uses (data/sample/part_d_geo_drug_sample.csv).

The sample keeps EVERY geography row (National + all states) for a chosen set
of drugs, so state-vs-national reconciliation still holds on the sample.
Drugs chosen:
  * the 40 highest-cost drugs nationally in 2024
  * the 10 opioids and 10 antibiotics with the most 2024 claims
  * a few drugs that appear in only one of the two years (tests the YoY join)
  * Trazodone Hcl, which has the known CMS row with a blank state code

Needs the full raw files first:  uv run python -m pipeline.ingest
Then:                            uv run python -m pipeline.make_sample
"""

from __future__ import annotations

import duckdb

from pipeline.config import DUCKDB_PATH, RAW_SCHEMA, RAW_TABLE, SAMPLE_CSV

DRUG_PICK_SQL = f"""
with nat as (
    select data_year, Brnd_Name, Gnrc_Name,
           Tot_Drug_Cst::double as cost, Tot_Clms::bigint as claims,
           Opioid_Drug_Flag, Antbtc_Drug_Flag
    from {RAW_SCHEMA}.{RAW_TABLE}
    where Prscrbr_Geo_Lvl = 'National'
),
top_cost   as (select Brnd_Name, Gnrc_Name from nat where data_year = '2024' order by cost desc limit 40),
opioids    as (select Brnd_Name, Gnrc_Name from nat where data_year = '2024' and Opioid_Drug_Flag = 'Y' order by claims desc limit 10),
antibiotic as (select Brnd_Name, Gnrc_Name from nat where data_year = '2024' and Antbtc_Drug_Flag = 'Y' order by claims desc limit 10),
one_year as (
    select Brnd_Name, Gnrc_Name
    from nat
    group by Brnd_Name, Gnrc_Name
    having count(distinct data_year) = 1
    order by max(cost) desc
    limit 6
),
trazodone as (select 'Trazodone Hcl' as Brnd_Name, 'Trazodone Hcl' as Gnrc_Name)
select * from top_cost
union select * from opioids
union select * from antibiotic
union select * from one_year
union select * from trazodone
"""


def main() -> None:
    SAMPLE_CSV.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as con:
        con.execute(
            f"""
            copy (
                select r.* exclude (loaded_at)
                from {RAW_SCHEMA}.{RAW_TABLE} r
                join ({DRUG_PICK_SQL}) d using (Brnd_Name, Gnrc_Name)
                order by data_year, Prscrbr_Geo_Lvl, Prscrbr_Geo_Cd, Brnd_Name, Gnrc_Name
            ) to '{SAMPLE_CSV.as_posix()}' (header, delimiter ',')
            """
        ).fetchall()
        n = con.execute(f"select count(*) from read_csv('{SAMPLE_CSV.as_posix()}')").fetchall()[0][0]
    print(f"Wrote {SAMPLE_CSV} ({n:,} rows, {SAMPLE_CSV.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
