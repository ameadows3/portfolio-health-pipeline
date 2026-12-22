"""Step 3 of the pipeline: data-quality checks that run after dbt build.

dbt tests check each model's rules (keys unique, foreign keys valid, no
negative costs). These checks look at the warehouse as a whole and ask
"does this batch of data look normal?", the kind of thing that catches a bad
source file even when every row is valid on its own.

Each check returns pass/fail plus the measured value, so failures are easy to
read in the terminal, in Dagster, and in CI logs.

Usage:
    uv run python -m pipeline.quality      # exits 1 if any check fails
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import duckdb

from pipeline.config import DUCKDB_PATH


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def _one(con: duckdb.DuckDBPyConnection, sql: str):
    # DuckDB 2.x wants results fully fetched, so use fetchall() rather than fetchone().
    return con.execute(sql).fetchall()[0]


def check_expected_years(con) -> CheckResult:
    years = [r[0] for r in con.execute("select distinct data_year from marts.fct_prescribing_national order by 1").fetchall()]
    ok = years == [2023, 2024]
    return CheckResult("expected_years_present", ok, f"years found: {years}")


def check_row_count_stable(con) -> CheckResult:
    """Row counts should not swing more than 20% year over year."""
    prev, curr = _one(
        con,
        """
        select count(*) filter (where data_year = 2023), count(*) filter (where data_year = 2024)
        from marts.fct_prescribing_state
        """,
    )
    change = curr / prev - 1 if prev else float("inf")
    return CheckResult("state_row_count_yoy_within_20pct", abs(change) <= 0.20, f"2023={prev:,} 2024={curr:,} change={change:+.1%}")


def check_national_cost_stable(con) -> CheckResult:
    """Total national cost should not swing more than 25% year over year."""
    prev, curr = _one(
        con,
        """
        select sum(total_drug_cost) filter (where data_year = 2023),
               sum(total_drug_cost) filter (where data_year = 2024)
        from marts.fct_prescribing_national
        """,
    )
    change = float(curr) / float(prev) - 1
    return CheckResult(
        "national_cost_yoy_within_25pct",
        abs(change) <= 0.25,
        f"2023=${float(prev) / 1e9:,.2f}B 2024=${float(curr) / 1e9:,.2f}B change={change:+.1%}",
    )


def check_all_states_present(con) -> CheckResult:
    """Every year should have data for all 50 states plus DC."""
    rows = con.execute(
        """
        select data_year, count(*) from marts.mart_state_year_summary
        where geo_type = 'state_or_dc' group by 1 order by 1
        """
    ).fetchall()
    ok = len(rows) == 2 and all(n == 51 for _, n in rows)
    return CheckResult("all_50_states_plus_dc_each_year", ok, ", ".join(f"{y}: {n}" for y, n in rows))


def check_suppression_rate(con) -> CheckResult:
    """CMS hides small beneficiary counts. If that share jumps, the source changed."""
    (rate,) = _one(con, "select avg(case when beneficiary_count is null then 1.0 else 0 end) from marts.fct_prescribing_state")
    return CheckResult("beneficiary_suppression_under_40pct", rate < 0.40, f"{rate:.1%} of state rows have a suppressed beneficiary count")


def check_cost_per_claim_range(con) -> CheckResult:
    """Average cost per claim per state should be in a plausible dollar range.

    Full data is about $120-$290. The band is wide because the CI sample only
    keeps expensive drugs, which pushes its average to about $430-$1,060.
    """
    lo, hi = _one(con, "select min(cost_per_claim), max(cost_per_claim) from marts.mart_state_year_summary where geo_type = 'state_or_dc'")
    ok = 20 <= lo and hi <= 2000
    return CheckResult("state_cost_per_claim_between_20_and_2000", ok, f"min=${lo:,.2f} max=${hi:,.2f}")


CHECKS = [
    check_expected_years,
    check_row_count_stable,
    check_national_cost_stable,
    check_all_states_present,
    check_suppression_rate,
    check_cost_per_claim_range,
]


def run_checks() -> list[CheckResult]:
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as con:
        return [check(con) for check in CHECKS]


def main() -> None:
    results = run_checks()
    for r in results:
        print(f"[{'PASS' if r.passed else 'FAIL'}] {r.name}: {r.detail}")
    failed = [r for r in results if not r.passed]
    print(f"\n{len(results) - len(failed)}/{len(results)} data-quality checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
