"""Safety checks for SQL written by the model, applied before anything runs.

The model is told to query only the `marts` schema, but instructions are not
a security control, so the code enforces it in three layers:

  1. This parser check (sqlglot): exactly one read-only SELECT statement, and
     every table it reads must be a table in the `marts` schema (or a CTE it
     defines itself). Table functions such as read_csv() are rejected.
  2. The DuckDB connection is opened read_only, so writes fail even if a
     statement slipped past the parser.
  3. The connection also sets enable_external_access = false, so DuckDB cannot
     read local files or URLs.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_SCHEMA = "marts"
MAX_ROWS = 1000


class UnsafeSQLError(ValueError):
    """Raised when generated SQL breaks one of the rules above."""


def validate(sql: str, allowed_tables: set[str]) -> str:
    """Return a safe version of `sql` (with a row LIMIT added), or raise UnsafeSQLError.

    allowed_tables: table names that exist in the marts schema, e.g. {"dim_drug", ...}
    """
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQLError(f"could not parse SQL: {e}") from e

    if len(statements) != 1:
        raise UnsafeSQLError(f"expected exactly one statement, got {len(statements)}")
    tree = statements[0]

    if not isinstance(tree, exp.Query):  # Select, Union, Intersect, Except
        raise UnsafeSQLError(f"only SELECT queries are allowed, got {type(tree).__name__}")

    # Anything that writes or changes state anywhere in the tree is rejected.
    forbidden = (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter,
                 exp.Command, exp.Copy, exp.Set, exp.Pragma, exp.Merge, exp.Attach)
    for node in tree.walk():
        if isinstance(node, forbidden):
            raise UnsafeSQLError(f"statement type {type(node).__name__} is not allowed")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}

    for table in tree.find_all(exp.Table):
        # A table function like read_csv('x') parses as a Table whose `this` is a function.
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSQLError(f"table functions are not allowed: {table.sql(dialect='duckdb')}")
        name = table.name.lower()
        schema = (table.db or "").lower()
        if table.catalog:
            raise UnsafeSQLError(f"catalog-qualified names are not allowed: {table.sql(dialect='duckdb')}")
        if not schema and name in cte_names:
            continue
        if schema != ALLOWED_SCHEMA or name not in allowed_tables:
            raise UnsafeSQLError(
                f"table {table.sql(dialect='duckdb')} is not allowed; use one of "
                + ", ".join(f"{ALLOWED_SCHEMA}.{t}" for t in sorted(allowed_tables))
            )

    # Cap result size. Keep the model's own LIMIT only if it is a plain number within the cap.
    limit = tree.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    within_cap = (
        isinstance(value, exp.Literal)
        and value.is_int
        and int(value.this) <= MAX_ROWS
        and not limit.args.get("limit_options")  # e.g. LIMIT 50 PERCENT
    )
    if not within_cap:
        # Wrap rather than overwrite, so the query's own LIMIT/OFFSET keeps its meaning.
        tree = tree.subquery("capped") if limit is not None else tree
        tree = exp.select("*").from_(tree).limit(MAX_ROWS) if limit is not None else tree.limit(MAX_ROWS)
    return tree.sql(dialect="duckdb")
