"""Unit tests for the SQL guard and the eval scorer. No API key or warehouse needed."""

import pytest

from ask.scoring import results_match
from ask.sql_guard import UnsafeSQLError, validate

TABLES = {"dim_drug", "fct_prescribing_national", "mart_state_year_summary"}


def test_allows_simple_select_and_adds_limit():
    out = validate("select brand_name from marts.dim_drug", TABLES)
    assert "LIMIT 1000" in out


def test_keeps_existing_limit():
    out = validate("select brand_name from marts.dim_drug limit 5", TABLES)
    assert out.endswith("LIMIT 5")


@pytest.mark.parametrize(
    "limit", ["limit 100000", "limit 2000 offset 5", "limit 50%", "limit (select 5000)", "fetch first 5000 rows only"]
)
def test_caps_limits_that_are_too_big_or_not_a_plain_number(limit):
    out = validate(f"select brand_name from marts.dim_drug {limit}", TABLES)
    assert out.endswith("LIMIT 1000")


def test_allows_ctes_and_joins():
    sql = """
        with t as (select drug_key, sum(total_drug_cost) c from marts.fct_prescribing_national group by 1)
        select d.brand_name, t.c from t join marts.dim_drug d using (drug_key)
    """
    validate(sql, TABLES)


@pytest.mark.parametrize(
    "sql",
    [
        "drop table marts.dim_drug",
        "delete from marts.dim_drug",
        "insert into marts.dim_drug values (1)",
        "select * from raw.part_d_geo_drug",                      # wrong schema
        "select * from staging.stg_cms__part_d_geo_drug",         # wrong schema
        "select * from dim_drug",                                  # must be schema-qualified
        "select * from marts.not_a_table",
        "select * from read_csv('/etc/passwd')",                   # table function
        "select 1; drop table marts.dim_drug",                     # two statements
        "attach 'other.db' as o",
        "copy marts.dim_drug to 'out.csv'",
        "pragma show_tables",
    ],
)
def test_rejects_unsafe_sql(sql):
    with pytest.raises(UnsafeSQLError):
        validate(sql, TABLES)


def test_scoring_ignores_column_names_order_and_extra_columns():
    expected = (["state", "cost"], [("New York", 100.0), ("Texas", 200.0)])
    predicted = (["geo_name", "total", "rank"], [("Texas", 200.0001, 1), ("New York", 100.0, 2)])
    assert results_match(*expected, *predicted)


def test_scoring_accepts_percent_for_fraction():
    assert results_match(["share"], [(0.0532,)], ["pct"], [(5.32,)])


def test_scoring_detects_wrong_value_and_wrong_row_count():
    assert not results_match(["c"], [(100.0,)], ["c"], [(150.0,)])
    assert not results_match(["c"], [(1,), (2,)], ["c"], [(1,)])
